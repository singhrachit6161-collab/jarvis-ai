import 'dart:async';
import 'dart:convert';

import 'package:http/http.dart' as http;

import 'models.dart';

/// HTTP client for the JARVIS backend. Handles token refresh transparently.
class JarvisApi {
  String baseUrl;
  Session? session;
  String? deviceId;
  final http.Client _http;
  final void Function(Session?)? onSessionChanged;
  Future<void>? _refreshing;

  JarvisApi({required this.baseUrl, this.session, this.deviceId, http.Client? client, this.onSessionChanged})
      : _http = client ?? http.Client();

  Uri _u(String path, [Map<String, dynamic>? q]) {
    final base = baseUrl.endsWith('/') ? baseUrl.substring(0, baseUrl.length - 1) : baseUrl;
    return Uri.parse('$base$path').replace(queryParameters: q?.map((k, v) => MapEntry(k, '$v')));
  }

  Map<String, String> _headers({bool auth = true}) => {
        'Content-Type': 'application/json',
        if (auth && session != null) 'Authorization': 'Bearer ${session!.accessToken}',
        if (auth && deviceId != null) 'X-Device-Id': deviceId!,
      };

  static String _error(http.Response r) {
    try {
      final d = jsonDecode(utf8.decode(r.bodyBytes));
      final detail = d is Map ? d['detail'] : null;
      if (detail is String) return detail;
      if (detail is List && detail.isNotEmpty) return (detail.first as Map)['msg']?.toString() ?? 'Invalid request.';
    } catch (_) {}
    return 'Server error (${r.statusCode}).';
  }

  Future<dynamic> _decode(http.Response r) async {
    if (r.statusCode >= 400) throw ApiException(r.statusCode, _error(r));
    if (r.bodyBytes.isEmpty) return null;
    return jsonDecode(utf8.decode(r.bodyBytes));
  }

  // ---------------- auth ----------------
  Future<Session> _sessionCall(String path, Map<String, dynamic> body) async {
    final r = await _http.post(_u(path), headers: _headers(auth: false), body: jsonEncode(body)).timeout(const Duration(seconds: 30));
    final d = await _decode(r) as Map<String, dynamic>;
    if (d['confirmation_required'] == true) throw ApiException(202, d['message'] as String);
    session = Session.fromJson(d);
    onSessionChanged?.call(session);
    return session!;
  }

  Future<Session> signUp(String email, String password, {String? displayName}) =>
      _sessionCall('/v1/auth/signup', {'email': email, 'password': password, if (displayName != null) 'display_name': displayName});

  Future<Session> signIn(String email, String password) => _sessionCall('/v1/auth/login', {'email': email, 'password': password});

  Future<void> refresh() {
    return _refreshing ??= () async {
      try {
        final s = session;
        if (s == null) throw ApiException(401, 'Not signed in.');
        await _sessionCall('/v1/auth/refresh', {'refresh_token': s.refreshToken});
      } on ApiException catch (e) {
        if (e.status == 401) {
          session = null;
          onSessionChanged?.call(null);
        }
        rethrow;
      } finally {
        _refreshing = null;
      }
    }();
  }

  Future<String> freshAccessToken() async {
    if (session == null) throw ApiException(401, 'Not signed in.');
    if (session!.nearExpiry) await refresh();
    return session!.accessToken;
  }

  Future<dynamic> _send(String method, String path, {Object? body, Map<String, dynamic>? query}) async {
    if (session?.nearExpiry ?? false) await refresh();
    Future<http.Response> go() {
      final req = http.Request(method, _u(path, query))..headers.addAll(_headers());
      if (body != null) req.body = jsonEncode(body);
      return _http.send(req).then(http.Response.fromStream).timeout(const Duration(seconds: 60));
    }

    var r = await go();
    if (r.statusCode == 401 && session != null) {
      await refresh();
      r = await go();
    }
    return _decode(r);
  }

  Future<dynamic> get(String path, [Map<String, dynamic>? q]) => _send('GET', path, query: q);
  Future<dynamic> post(String path, [Object? body]) => _send('POST', path, body: body ?? {});
  Future<dynamic> put(String path, Object body) => _send('PUT', path, body: body);
  Future<dynamic> patch(String path, Object body) => _send('PATCH', path, body: body);
  Future<dynamic> delete(String path) => _send('DELETE', path);

  // ---------------- profile & health ----------------
  Future<Map<String, dynamic>> health() async =>
      await _decode(await _http.get(_u('/health')).timeout(const Duration(seconds: 8))) as Map<String, dynamic>;
  Future<Map<String, dynamic>> me() async => await get('/v1/auth/me') as Map<String, dynamic>;
  Future<void> updateProfile({String? displayName, String? language}) =>
      patch('/v1/auth/me', {if (displayName != null) 'display_name': displayName, if (language != null) 'language': language});

  // ---------------- devices ----------------
  Future<({Device device, String token})> registerDevice(String name, String platform, List<String> capabilities,
      {String kind = 'app'}) async {
    final d = await post('/v1/devices', {'name': name, 'platform': platform, 'kind': kind, 'capabilities': capabilities}) as Map;
    return (device: Device.fromJson((d['device'] as Map).cast()), token: d['device_token'] as String);
  }

  Future<List<Device>> devices() async =>
      ((await get('/v1/devices')) as List).map((e) => Device.fromJson((e as Map).cast())).toList();
  Future<void> updateDevice(String id, {String? name, List<String>? capabilities, String? pushToken}) =>
      patch('/v1/devices/$id', {
        if (name != null) 'name': name,
        if (capabilities != null) 'capabilities': capabilities,
        if (pushToken != null) 'push_token': pushToken,
      });
  Future<void> revokeDevice(String id) => delete('/v1/devices/$id');

  // ---------------- conversations ----------------
  Future<List<Conversation>> conversations() async =>
      ((await get('/v1/conversations')) as List).map((e) => Conversation.fromJson((e as Map).cast())).toList();
  Future<List<ChatMessage>> messages(String conversationId, {int afterId = 0}) async =>
      ((await get('/v1/conversations/$conversationId/messages', {'after_id': afterId})) as List)
          .map((e) => ChatMessage.fromJson((e as Map).cast()))
          .toList();
  Future<void> deleteConversation(String id) => delete('/v1/conversations/$id');
  Future<void> clearHistory() => delete('/v1/conversations');

  /// Streams the AI reply (Server-Sent Events over POST).
  Stream<ChatEvent> chat(String text, {String? conversationId, String? timezone, String? language}) async* {
    await freshAccessToken();
    final req = http.Request('POST', _u('/v1/chat'))
      ..headers.addAll({..._headers(), 'Accept': 'text/event-stream'})
      ..body = jsonEncode({
        'text': text,
        'conversation_id': ?conversationId,
        'timezone': ?timezone,
        'language': ?language,
      });
    final resp = await _http.send(req).timeout(const Duration(seconds: 30));
    if (resp.statusCode >= 400) {
      throw ApiException(resp.statusCode, _error(await http.Response.fromStream(resp)));
    }
    final lines = resp.stream.transform(utf8.decoder).transform(const LineSplitter());
    await for (final line in lines) {
      if (!line.startsWith('data:')) continue;
      final d = jsonDecode(line.substring(5).trim()) as Map<String, dynamic>;
      yield ChatEvent(d['type'] as String, d);
    }
  }

  Future<List<Map<String, dynamic>>> providerStatus() async =>
      ((await get('/v1/ai/providers')) as List).map((e) => (e as Map).cast<String, dynamic>()).toList();

  // ---------------- memory ----------------
  Future<List<Memory>> memories({String query = ''}) async =>
      ((await get('/v1/memories', {'q': query})) as List).map((e) => Memory.fromJson((e as Map).cast())).toList();
  Future<Memory> addMemory(String content, {String kind = 'fact'}) async =>
      Memory.fromJson(((await post('/v1/memories', {'content': content, 'kind': kind})) as Map).cast());
  Future<void> deleteMemory(String id) => delete('/v1/memories/$id');
  Future<void> clearMemories() => delete('/v1/memories');

  // ---------------- preferences & keys ----------------
  Future<Map<String, dynamic>> preferences() async => ((await get('/v1/preferences')) as Map).cast();
  Future<void> setPreference(String key, Object? value) => put('/v1/preferences/$key', {'value': value});
  Future<List<String>> storedKeys() async => ((await get('/v1/secrets')) as List).cast<String>();
  Future<void> storeKey(String name, String value) => put('/v1/secrets/$name', {'value': value});
  Future<void> deleteKey(String name) => delete('/v1/secrets/$name');

  // ---------------- tasks ----------------
  Future<List<JarvisTask>> tasks({bool mine = false, String? status}) async =>
      ((await get('/v1/tasks', {if (mine) 'mine': 'true', 'status': ?status})) as List)
          .map((e) => JarvisTask.fromJson((e as Map).cast()))
          .toList();
  Future<JarvisTask> sendCommand(String targetDevice, String action, Map<String, dynamic> args, {String? title}) async =>
      JarvisTask.fromJson(((await post('/v1/tasks', {
        'kind': 'command',
        'title': title ?? action,
        'target_device': targetDevice,
        'action': action,
        'args': args,
      })) as Map).cast());
  Future<JarvisTask> addTask(String title, {String kind = 'todo', String? targetDevice, String? body, DateTime? due}) async =>
      JarvisTask.fromJson(((await post('/v1/tasks', {
        'kind': kind,
        'title': title,
        'target_device': ?targetDevice,
        'body': ?body,
        'due_at': ?due?.toUtc().toIso8601String(),
      })) as Map).cast());
  Future<JarvisTask> updateTask(String id, String status, {String? result}) async =>
      JarvisTask.fromJson(((await patch('/v1/tasks/$id', {'status': status, 'result': ?result})) as Map).cast());

  // ---------------- activity, export, stop ----------------
  Future<List<Map<String, dynamic>>> activity() async =>
      ((await get('/v1/activity')) as List).map((e) => (e as Map).cast<String, dynamic>()).toList();
  Future<Map<String, dynamic>> exportData() async => ((await get('/v1/export')) as Map).cast();
  Future<Map<String, dynamic>> emergencyStop() async => ((await post('/v1/emergency-stop')) as Map).cast();

  void close() => _http.close();
}
