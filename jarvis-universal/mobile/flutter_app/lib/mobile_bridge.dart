import 'dart:async';
import 'dart:io';

import 'package:battery_plus/battery_plus.dart';
import 'package:flutter_local_notifications/flutter_local_notifications.dart';
import 'package:flutter_tts/flutter_tts.dart';
import 'package:jarvis_core/jarvis_core.dart';
import 'package:speech_to_text/speech_to_text.dart';
import 'package:url_launcher/url_launcher.dart';

import 'native_bridge.dart';

/// Android / iOS bridge. Phone actions use only official, permission-based mechanisms:
/// opening links via the OS, local notifications, the platform speech recognizer and TTS, and
/// (Android, optional, user-enabled) accessibility global actions. Nothing runs shell commands.
class MobileBridge extends PlatformBridge {
  final _notifications = FlutterLocalNotificationsPlugin();
  final _battery = Battery();
  final _stt = SpeechToText();
  final _tts = FlutterTts();
  bool _sttReady = false;
  bool accessibilityOn = false;
  int _nid = 0;

  Future<void> init() async {
    await _notifications.initialize(
      settings: const InitializationSettings(
        android: AndroidInitializationSettings('@mipmap/ic_launcher'),
        iOS: DarwinInitializationSettings(),
      ),
    );
    if (Platform.isAndroid) {
      await _notifications
          .resolvePlatformSpecificImplementation<AndroidFlutterLocalNotificationsPlugin>()
          ?.requestNotificationsPermission();
      accessibilityOn = await NativeBridge.accessibilityEnabled();
    }
    try {
      await _tts.awaitSpeakCompletion(true);
    } catch (_) {}
  }

  /// Re-check optional permissions (call when the app returns to the foreground).
  Future<bool> refreshPermissions() async {
    final before = accessibilityOn;
    if (NativeBridge.supported) accessibilityOn = await NativeBridge.accessibilityEnabled();
    return before != accessibilityOn;
  }

  @override
  String get platform => Platform.isIOS ? 'ios' : 'android';

  @override
  String get defaultDeviceName => Platform.isIOS ? 'iPhone' : 'Android phone';

  @override
  List<String> get capabilities => [
        'notify',
        'open_url',
        if (accessibilityOn) 'phone_action',
      ];

  @override
  Future<CommandResult> runCommand(JarvisTask task, Future<bool> Function(String question) confirm) async {
    switch (task.action) {
      case 'notify':
        await notify(task.args['title']?.toString() ?? 'JARVIS', task.args['body']?.toString() ?? '');
        return CommandResult.done('Notification shown.');
      case 'open_url':
        final uri = Uri.tryParse(task.args['url']?.toString() ?? '');
        if (uri == null || !(uri.scheme == 'https' || uri.scheme == 'http') || uri.host.isEmpty) {
          return CommandResult.rejected('Only http(s) links can be opened.');
        }
        if (!await confirm('Open ${uri.host} on this phone?')) return CommandResult.rejected('You declined on the phone.');
        final ok = await launchUrl(uri, mode: LaunchMode.externalApplication);
        return ok ? CommandResult.done('Opened ${uri.host}.') : CommandResult.failed('Could not open the link.');
      case 'phone_action':
        final name = task.args['name']?.toString() ?? '';
        final allowed = await NativeBridge.globalActions();
        if (!allowed.contains(name)) {
          return CommandResult.rejected('Unknown phone action "$name". Allowed: ${allowed.join(', ')}.');
        }
        if (!await confirm('Allow JARVIS to press "${name.replaceAll('_', ' ')}" on this phone?')) {
          return CommandResult.rejected('You declined on the phone.');
        }
        final err = await NativeBridge.globalAction(name);
        return err == null ? CommandResult.done('Done: $name.') : CommandResult.failed(err);
    }
    return CommandResult.rejected('Unsupported action ${task.action}.');
  }

  /// Quick mode: JARVIS chose a link (a website, or a YouTube video, which opens and plays in the
  /// YouTube app). Only http(s) links are opened.
  @override
  Future<bool> openExternal(String url) async {
    final uri = Uri.tryParse(url);
    if (uri == null || !(uri.scheme == 'https' || uri.scheme == 'http') || uri.host.isEmpty) return false;
    try {
      return await launchUrl(uri, mode: LaunchMode.externalApplication);
    } catch (_) {
      return false;
    }
  }

  @override
  Future<void> notify(String title, String body) => _notifications.show(
        id: _nid++,
        title: title,
        body: body,
        notificationDetails: const NotificationDetails(
          android: AndroidNotificationDetails('jarvis', 'JARVIS', channelDescription: 'Messages and task results from JARVIS',
              importance: Importance.high, priority: Priority.high),
          iOS: DarwinNotificationDetails(),
        ),
      );

  @override
  Future<Map<String, dynamic>> status() async {
    try {
      final level = await _battery.batteryLevel;
      final st = await _battery.batteryState;
      return {'battery': level, 'charging': st == BatteryState.charging || st == BatteryState.full};
    } catch (_) {
      return {};
    }
  }

  // ---------------- voice (on-device platform recognizer + TTS; asks for the mic at first use) ----------------
  /// Ask for the microphone permission now (needed before "Hey JARVIS" can start).
  Future<bool> ensureMicrophone() async {
    if (!_sttReady) _sttReady = await _stt.initialize(onError: (_) {});
    return _sttReady && await _stt.hasPermission;
  }

  @override
  Future<String?> listenOnce({String language = 'auto'}) async {
    // the "Hey JARVIS" detector lets go of the microphone while the app listens
    await NativeBridge.pauseWakeWord();
    try {
      return await _listenOnce(language);
    } finally {
      await NativeBridge.resumeWakeWord();
    }
  }

  Future<String?> _listenOnce(String language) async {
    if (!_sttReady) {
      _sttReady = await _stt.initialize(onError: (_) {});
      if (!_sttReady) throw ApiException(503, 'Speech recognition is not available or microphone permission was denied.');
    }
    final done = Completer<String?>();
    String last = '';
    // 'auto' uses the phone's language. Hinglish works best with en_IN, Hindi with hi_IN.
    final locale = switch (language) { 'hi' => 'hi_IN', 'en' => 'en_IN', _ => null };
    await _stt.listen(
      onResult: (r) {
        last = r.recognizedWords;
        if (r.finalResult && !done.isCompleted) done.complete(last);
      },
      listenOptions: SpeechListenOptions(
        localeId: locale,
        listenFor: const Duration(seconds: 30),
        pauseFor: const Duration(seconds: 3),
        partialResults: true,
        cancelOnError: true,
        listenMode: ListenMode.dictation,
      ),
    );
    // stop if the recognizer ends without a final result
    unawaited(Future.doWhile(() async {
      await Future.delayed(const Duration(milliseconds: 300));
      if (done.isCompleted) return false;
      if (!_stt.isListening) {
        done.complete(last.isEmpty ? null : last);
        return false;
      }
      return true;
    }));
    return done.future.timeout(const Duration(seconds: 35), onTimeout: () async {
      await _stt.stop();
      return last.isEmpty ? null : last;
    });
  }

  @override
  Future<bool> speak(String text, {String language = 'en'}) async {
    try {
      final lang = language == 'hi' ? 'hi-IN' : 'en-IN';
      if (await _tts.isLanguageAvailable(lang) == true) await _tts.setLanguage(lang);
      await _tts.setSpeechRate(0.5);
      await _tts.speak(text);
      return true;
    } catch (_) {
      return false;
    }
  }

  @override
  Future<void> stopSpeaking() async {
    await _tts.stop();
    if (_stt.isListening) await _stt.cancel();
  }

  @override
  Future<void> emergencyStop() => stopSpeaking();
}
