import 'dart:async';
import 'dart:convert';

import 'package:flutter/foundation.dart';
import 'package:http/http.dart' as http;

import '../api/api_client.dart';
import '../api/models.dart';
import '../api/realtime.dart';
import 'platform_bridge.dart';
import 'storage.dart';

enum AssistantState { idle, listening, thinking, speaking, executing, error }

enum Brain { cloud, local }

/// App-wide state shared by the mobile and desktop apps.
class JarvisController extends ChangeNotifier {
  final PlatformBridge bridge;
  final String defaultServerUrl;
  final SecureStore _secure = SecureStore();
  final LocalPrefs prefs = LocalPrefs();
  final OfflineCache cache = OfflineCache();

  late JarvisApi api;
  Realtime? realtime;
  StreamSubscription? _evSub, _connSub;

  bool ready = false;
  bool online = false;
  AssistantState state = AssistantState.idle;
  String statusText = 'Standing by';
  String? lastError;
  String? providerLabel;

  Map<String, dynamic>? profile;
  List<Device> devices = [];
  List<Conversation> conversations = [];
  String? conversationId;
  List<ChatMessage> messages = [];
  List<Memory> memories = [];
  List<JarvisTask> tasks = [];
  final List<String> toolFeed = [];

  bool voiceReplies = true;
  Brain brain = Brain.cloud;
  bool automationEnabled = true;

  /// Set by the UI: shows a confirmation dialog and resolves to the user's answer.
  Future<bool> Function(String question)? confirmHandler;

  /// Quick mode (no account, no own server): chat and voice through the JARVIS website's API.
  /// Override at build time with --dart-define=JARVIS_QUICK_URL=https://...
  final String quickUrl;

  JarvisController({required this.bridge, required this.defaultServerUrl,
      this.quickUrl = const String.fromEnvironment('JARVIS_QUICK_URL', defaultValue: 'https://jarvis-ai-smoky-ten.vercel.app')});

  /// True when the app runs without an account, using [quickUrl].
  bool get quickMode => api.session == null && prefs.get<bool>('quick_mode') == true;

  String get serverUrl => prefs.get<String>('server_url') ?? defaultServerUrl;
  bool get signedIn => api.session != null || prefs.get<bool>('quick_mode') == true;
  String? get deviceId => api.deviceId;
  String get displayName => (profile?['profile'] as Map?)?['display_name'] as String? ?? 'Sir';

  // ---------------- lifecycle ----------------
  Future<void> init() async {
    await prefs.load();
    await cache.init();
    voiceReplies = prefs.get<bool>('voice_replies') ?? true;
    automationEnabled = prefs.get<bool>('automation_enabled') ?? true;
    brain = prefs.get<String>('brain') == 'local' ? Brain.local : Brain.cloud;
    final session = await _secure.session();
    api = JarvisApi(baseUrl: serverUrl, session: session, onSessionChanged: (s) => _secure.saveSession(s));
    if (session != null) {
      api.deviceId = prefs.get<String>('device_id:${session.userId}');
      await _loadCache();
      unawaited(_afterSignIn());
    }
    ready = true;
    notifyListeners();
  }

  Future<void> setServerUrl(String url) async {
    url = url.trim();
    if (url.endsWith('/')) url = url.substring(0, url.length - 1);
    await prefs.set('server_url', url);
    api.baseUrl = url;
    notifyListeners();
  }

  /// Start without an account: JARVIS answers through [quickUrl]. Memory, history on other devices and
  /// remote commands need your own JARVIS server and an account (sign out to switch).
  Future<void> startQuickMode() async {
    lastError = null;
    await prefs.set('quick_mode', true);
    messages = [];
    conversationId = null;
    notifyListeners();
  }

  Future<void> signIn(String email, String password, {bool create = false, String? name}) async {
    lastError = null;
    await prefs.set('quick_mode', false);
    if (create) {
      await api.signUp(email, password, displayName: name);
    } else {
      await api.signIn(email, password);
    }
    api.deviceId = prefs.get<String>('device_id:${api.session!.userId}');
    await _afterSignIn();
  }

  Future<void> _afterSignIn() async {
    try {
      profile = await api.me();
      await _ensureDevice();
      _connectRealtime();
      await refreshAll();
    } on ApiException catch (e) {
      if (e.status == 401) {
        await signOut(localOnly: true);
        lastError = e.message;
      } else {
        lastError = e.message;
      }
    } catch (e) {
      online = false;
      lastError = 'Offline: showing saved data. ($e)';
    }
    notifyListeners();
  }

  /// Call when this device's capabilities change (e.g. a permission was granted), so other devices
  /// and the AI see the new set.
  Future<void> syncCapabilities() async {
    if (!signedIn || api.deviceId == null) return;
    try {
      await api.updateDevice(api.deviceId!, capabilities: bridge.capabilities);
      await loadDevices();
    } catch (_) {}
  }

  /// iOS: register this device's APNs token so the server can notify it while the app is closed.
  Future<void> setPushToken(String token) async {
    if (!signedIn || api.deviceId == null || token.isEmpty) return;
    try {
      await api.updateDevice(api.deviceId!, pushToken: token);
    } catch (_) {}
  }

  Future<void> _ensureDevice() async {
    final uid = api.session!.userId;
    if (api.deviceId != null) {
      try {
        await api.devices(); // validates X-Device-Id; 401 if revoked
        await api.updateDevice(api.deviceId!, capabilities: bridge.capabilities);
        return;
      } on ApiException catch (e) {
        if (e.status != 401) rethrow;
        api.deviceId = null;
      }
    }
    final name = prefs.get<String>('device_name') ?? bridge.defaultDeviceName;
    final reg = await api.registerDevice(name, bridge.platform, bridge.capabilities);
    api.deviceId = reg.device.id;
    await prefs.set('device_id:$uid', reg.device.id);
    await _secure.saveDeviceToken(reg.token);
  }

  Future<void> signOut({bool localOnly = false}) async {
    await prefs.set('quick_mode', false);
    await realtime?.dispose();
    realtime = null;
    await _evSub?.cancel();
    await _connSub?.cancel();
    api.session = null;
    await _secure.saveSession(null);
    devices = [];
    conversations = [];
    messages = [];
    memories = [];
    tasks = [];
    conversationId = null;
    profile = null;
    online = false;
    await cache.clear();
    notifyListeners();
  }

  // ---------------- realtime ----------------
  void _connectRealtime() {
    realtime?.dispose();
    final rt = Realtime(baseUrl: () => api.baseUrl, token: api.freshAccessToken, deviceId: () => api.deviceId);
    realtime = rt;
    _connSub = rt.connection.listen((c) {
      online = c;
      if (c) {
        unawaited(loadDevices()); // includes this device, now online
        unawaited(_reportStatus());
        unawaited(_catchUpTasks());
      }
      notifyListeners();
    });
    _evSub = rt.events.listen(_onEvent);
    rt.connect();
  }

  Future<void> _reportStatus() async {
    try {
      realtime?.reportStatus(await bridge.status());
    } catch (_) {}
  }

  Future<void> _onEvent(Map<String, dynamic> ev) async {
    switch (ev['type']) {
      case 'message.new':
        final m = ChatMessage.fromJson((ev['message'] as Map).cast());
        if (m.conversationId == conversationId && !messages.any((x) => x.id == m.id)) {
          // Messages typed on this device are already shown; adopt the server id instead of duplicating.
          final local = messages.lastIndexWhere((x) => x.id == null && x.role == m.role && x.content == m.content);
          if (local >= 0) {
            messages[local] = m;
          } else if (!messages.any((x) => x.streaming && x.role == m.role)) {
            messages.add(m);
          }
        }
        unawaited(_refreshConversations());
      case 'conversation.updated':
        unawaited(_refreshConversations());
      case 'memory.changed':
        unawaited(loadMemories());
      case 'device.status':
        final d = devices.where((x) => x.id == ev['device_id']).firstOrNull;
        if (d != null) {
          d.online = ev['online'] as bool? ?? d.online;
          if (ev['status'] is Map) d.status = (ev['status'] as Map).cast();
        } else {
          unawaited(loadDevices());
        }
      case 'device.revoked':
        if (ev['device_id'] == api.deviceId) {
          await signOut();
          lastError = 'This device was removed from your account.';
        } else {
          unawaited(loadDevices());
        }
      case 'revoked':
        await signOut();
        lastError = 'This device was removed from your account.';
      case 'task.new':
        await _handleIncomingTask(JarvisTask.fromJson((ev['task'] as Map).cast()));
      case 'task.updated':
        final t = JarvisTask.fromJson((ev['task'] as Map).cast());
        final i = tasks.indexWhere((x) => x.id == t.id);
        if (i >= 0) {
          tasks[i] = t;
        } else {
          tasks.insert(0, t);
        }
        if (t.kind == 'command' && t.finished && t.sourceDevice == api.deviceId) {
          unawaited(bridge.notify('JARVIS', '${t.title}: ${t.status}${t.result != null ? ' — ${t.result}' : ''}'));
        }
      case 'stop':
        await bridge.emergencyStop();
        state = AssistantState.idle;
        statusText = 'Emergency stop received';
    }
    notifyListeners();
  }

  final Set<String> _handled = {};

  Future<void> _catchUpTasks() async {
    try {
      for (final t in await api.tasks(mine: true, status: 'sent')) {
        await _handleIncomingTask(t);
      }
    } catch (_) {}
  }

  Future<void> _handleIncomingTask(JarvisTask t) async {
    if (t.targetDevice != api.deviceId || !_handled.add(t.id)) return;
    if (t.kind == 'notify') {
      await bridge.notify(t.title, t.payload['body'] as String? ?? '');
      await api.updateTask(t.id, 'done', result: 'Shown');
      return;
    }
    if (t.kind != 'command') return;
    if (!automationEnabled) {
      await api.updateTask(t.id, 'rejected', result: 'Automation is turned off on this device.');
      return;
    }
    if (!bridge.capabilities.contains(t.action)) {
      await api.updateTask(t.id, 'rejected', result: 'This device does not support ${t.action}.');
      return;
    }
    state = AssistantState.executing;
    statusText = 'Running: ${t.title}';
    notifyListeners();
    CommandResult res;
    try {
      await api.updateTask(t.id, 'running');
      res = await bridge.runCommand(t, (q) async {
        await api.updateTask(t.id, 'awaiting_confirmation');
        return confirmHandler == null ? false : await confirmHandler!(q);
      });
    } catch (e) {
      res = CommandResult.failed('$e');
    }
    try {
      await api.updateTask(t.id, res.status, result: res.message);
    } catch (_) {}
    state = AssistantState.idle;
    statusText = res.message;
    notifyListeners();
  }

  // ---------------- data ----------------
  Future<void> refreshAll() async {
    await Future.wait([_refreshConversations(), loadDevices(), loadMemories(), loadTasks()]);
    final cid = conversationId;
    if (cid != null && conversations.any((c) => c.id == cid)) {
      await openConversation(cid); // refresh from the server: other devices may have added messages
    } else if (conversations.isNotEmpty) {
      await openConversation(conversations.first.id);
    }
  }

  Future<void> _refreshConversations() async {
    try {
      conversations = await api.conversations();
      await cache.put('conversations', conversations
          .map((c) => {'id': c.id, 'title': c.title, 'updated_at': c.updatedAt.toUtc().toIso8601String(), 'message_count': c.messageCount})
          .toList());
      notifyListeners();
    } catch (_) {}
  }

  Future<void> loadDevices() async {
    try {
      devices = await api.devices();
      notifyListeners();
    } catch (_) {}
  }

  Future<void> loadMemories([String query = '']) async {
    try {
      memories = await api.memories(query: query);
      if (query.isEmpty) {
        await cache.put('memories', memories
            .map((m) => {'id': m.id, 'kind': m.kind, 'content': m.content, 'created_at': m.createdAt.toUtc().toIso8601String()})
            .toList());
      }
      notifyListeners();
    } catch (_) {}
  }

  Future<void> loadTasks() async {
    try {
      tasks = await api.tasks();
      notifyListeners();
    } catch (_) {}
  }

  Future<void> _loadCache() async {
    final cs = await cache.get('conversations');
    if (cs is List) conversations = cs.map((e) => Conversation.fromJson((e as Map).cast())).toList();
    final ms = await cache.get('memories');
    if (ms is List) memories = ms.map((e) => Memory.fromJson((e as Map).cast())).toList();
    final last = prefs.get<String>('last_conversation');
    if (last != null) {
      conversationId = last;
      final msgs = await cache.get('messages_$last');
      if (msgs is List) messages = msgs.map((e) => ChatMessage.fromJson((e as Map).cast())).toList();
    }
  }

  Future<void> openConversation(String id) async {
    conversationId = id;
    await prefs.set('last_conversation', id);
    try {
      messages = await api.messages(id);
      await cache.put('messages_$id', messages
          .map((m) => {
                'id': m.id,
                'conversation_id': m.conversationId,
                'role': m.role,
                'content': m.content,
                'language': m.language,
                'created_at': m.createdAt.toUtc().toIso8601String(),
              })
          .toList());
    } catch (_) {}
    notifyListeners();
  }

  void newConversation() {
    conversationId = null;
    messages = [];
    prefs.set('last_conversation', null);
    notifyListeners();
  }

  // ---------------- chat ----------------
  bool get busy => state == AssistantState.thinking || state == AssistantState.listening;

  Future<void> send(String text) async {
    text = text.trim();
    if (text.isEmpty || state == AssistantState.thinking) return;
    lastError = null;
    toolFeed.clear();
    messages.add(ChatMessage(conversationId: conversationId ?? '', role: 'user', content: text));
    final reply = ChatMessage(conversationId: conversationId ?? '', role: 'assistant', content: '', streaming: true);
    messages.add(reply);
    _setState(AssistantState.thinking, 'Thinking…');

    if (quickMode) return _sendQuick(reply);

    final local = brain == Brain.local ? bridge.localBrain : null;
    final useLocal = local != null && await local.available();
    final stream = useLocal
        ? local.chat(text, conversationId: conversationId)
        : api.chat(text, conversationId: conversationId, timezone: prefs.get<String>('timezone'));
    String? language;
    try {
      await for (final ev in stream) {
        switch (ev.type) {
          case 'meta':
            conversationId = ev.data['conversation_id'] as String? ?? conversationId;
            language = ev.data['language'] as String?;
            providerLabel = ev.data['provider'] as String?;
          case 'token':
            reply.content += ev.text;
            if (state != AssistantState.thinking) _setState(AssistantState.thinking, 'Thinking…');
          case 'tool':
            final name = ev.data['name'] as String;
            if (ev.data['status'] == 'running') {
              _setState(AssistantState.executing, 'Using $name…');
            } else {
              toolFeed.add('${ev.data['status'] == 'done' ? '✓' : '✗'} $name');
            }
          case 'fallback':
            toolFeed.add('↷ ${ev.data['from']} unavailable, switching');
          case 'done':
            reply.content = ev.text;
            conversationId = ev.data['conversation_id'] as String? ?? conversationId;
            providerLabel = ev.data['provider'] as String? ?? providerLabel;
          case 'error':
            conversationId = ev.data['conversation_id'] as String? ?? conversationId;
            throw ApiException(500, ev.data['error'] as String? ?? 'Error');
        }
        notifyListeners();
      }
      reply.streaming = false;
      if (conversationId != null) await prefs.set('last_conversation', conversationId);
      unawaited(_refreshConversations());
      if (voiceReplies && reply.content.isNotEmpty) {
        _setState(AssistantState.speaking, 'Speaking…');
        final spoke = await bridge.speak(_speakable(reply.content), language: language ?? 'en');
        if (!spoke) _setState(AssistantState.idle, 'Standing by');
      }
      _setState(AssistantState.idle, 'Standing by');
    } catch (e) {
      reply.streaming = false;
      if (reply.content.isEmpty) messages.remove(reply);
      lastError = e is ApiException ? e.message : 'Connection problem: $e';
      _setState(AssistantState.error, lastError!);
    }
    notifyListeners();
  }

  /// Quick mode: one request to the website's /api/chat with the recent conversation.
  Future<void> _sendQuick(ChatMessage reply) async {
    try {
      final history = messages
          .where((m) => m != reply && m.content.trim().isNotEmpty && (m.role == 'user' || m.role == 'assistant'))
          .toList();
      final recent = history.length > 20 ? history.sublist(history.length - 20) : history;
      final r = await http
          .post(Uri.parse('$quickUrl/api/chat'),
              headers: {'content-type': 'application/json'},
              body: jsonEncode({'messages': recent.map((m) => {'role': m.role, 'content': m.content}).toList()}))
          .timeout(const Duration(seconds: 60));
      final data = jsonDecode(utf8.decode(r.bodyBytes));
      if (r.statusCode != 200 || data is! Map) {
        throw ApiException(r.statusCode, (data is Map ? data['error'] : null)?.toString() ?? 'JARVIS is unavailable (${r.statusCode}).');
      }
      reply.content = (data['reply'] ?? '').toString();
      reply.streaming = false;
      providerLabel = data['model']?.toString();
      notifyListeners();
      // Act on what JARVIS chose to open: a website, or a video (opens in the YouTube app and plays).
      for (final a in (data['actions'] as List? ?? const [])) {
        if (a is! Map) continue;
        final url = a['type'] == 'play_youtube' ? a['url']?.toString() : a['type'] == 'open_url' ? a['url']?.toString() : null;
        final uri = Uri.tryParse(url ?? '');
        if (uri != null && (uri.scheme == 'https' || uri.scheme == 'http') && uri.host.isNotEmpty) {
          if (!await bridge.openExternal(uri.toString())) toolFeed.add('Could not open ${uri.host}');
          break;
        }
      }
      if (voiceReplies && reply.content.isNotEmpty) {
        _setState(AssistantState.speaking, 'Speaking…');
        final hindi = RegExp(r'[\u0900-\u097F]').hasMatch(reply.content);
        await bridge.speak(_speakable(reply.content), language: hindi ? 'hi' : 'en');
      }
      _setState(AssistantState.idle, 'Standing by');
    } catch (e) {
      reply.streaming = false;
      if (reply.content.isEmpty) messages.remove(reply);
      lastError = e is ApiException ? e.message : 'No internet connection? ($e)';
      _setState(AssistantState.error, lastError!);
    }
    notifyListeners();
  }

  Future<void> listen() async {
    if (state == AssistantState.speaking) await bridge.stopSpeaking();
    _setState(AssistantState.listening, 'Listening…');
    String? text;
    try {
      text = await bridge.listenOnce(language: prefs.get<String>('voice_language') ?? 'auto');
    } catch (e) {
      lastError = 'Microphone: $e';
    }
    if (text == null || text.trim().isEmpty) {
      _setState(lastError != null ? AssistantState.error : AssistantState.idle, lastError ?? 'Didn\'t catch that');
      return;
    }
    await send(text);
  }

  Future<void> stopSpeaking() async {
    await bridge.stopSpeaking();
    _setState(AssistantState.idle, 'Standing by');
  }

  void _setState(AssistantState s, String text) {
    state = s;
    statusText = text;
    notifyListeners();
  }

  static String _speakable(String md) => md
      .replaceAll(RegExp(r'```[\s\S]*?```'), ' (code shown on screen) ')
      .replaceAll(RegExp(r'[*_#`>|]'), '')
      .replaceAll(RegExp(r'\[([^\]]+)\]\([^)]+\)'), r'$1')
      .trim();

  // ---------------- actions ----------------
  Future<void> addMemory(String content) async {
    await api.addMemory(content);
    await loadMemories();
  }

  Future<void> deleteMemory(String id) async {
    await api.deleteMemory(id);
    memories.removeWhere((m) => m.id == id);
    notifyListeners();
  }

  Future<JarvisTask> sendCommand(Device d, String action, Map<String, dynamic> args, {String? title}) =>
      api.sendCommand(d.id, action, args, title: title ?? '$action on ${d.name}');

  Future<void> revokeDevice(Device d) async {
    await api.revokeDevice(d.id);
    await loadDevices();
  }

  Future<Map<String, dynamic>> emergencyStop() async {
    await bridge.emergencyStop();
    _setState(AssistantState.idle, 'Emergency stop');
    try {
      return await api.emergencyStop();
    } catch (_) {
      return {};
    }
  }

  Future<void> setVoiceReplies(bool v) async {
    voiceReplies = v;
    await prefs.set('voice_replies', v);
    notifyListeners();
  }

  Future<void> setAutomation(bool v) async {
    automationEnabled = v;
    await prefs.set('automation_enabled', v);
    notifyListeners();
  }

  Future<void> setBrain(Brain b) async {
    brain = b;
    await prefs.set('brain', b.name);
    notifyListeners();
  }

  @override
  void dispose() {
    realtime?.dispose();
    api.close();
    super.dispose();
  }
}
