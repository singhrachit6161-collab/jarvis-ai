import 'dart:io';

import 'package:jarvis_core/jarvis_core.dart';
import 'package:local_notifier/local_notifier.dart';

import 'agent_client.dart';

/// Desktop platform bridge. Computer automation is done by the Python agent, which registers itself
/// as a separate "agent" device and executes commands even while this window is closed.
/// This app adds the UI, notifications, the floating orb and the local brain.
class DesktopBridge extends PlatformBridge {
  final AgentClient agent;
  DesktopBridge(this.agent);

  @override
  String get platform => Platform.isWindows ? 'windows' : (Platform.isMacOS ? 'macos' : 'linux');

  @override
  String get defaultDeviceName => '${Platform.localHostname} (app)';

  // The app itself only shows notes; automation capabilities belong to the agent device.
  @override
  List<String> get capabilities => const ['notify'];

  @override
  Future<CommandResult> runCommand(JarvisTask task, Future<bool> Function(String question) confirm) async {
    if (task.action == 'notify') {
      await notify(task.args['title']?.toString() ?? 'JARVIS', task.args['body']?.toString() ?? '');
      return CommandResult.done('Shown');
    }
    return CommandResult.rejected('Unsupported here.');
  }

  @override
  Future<void> notify(String title, String body) async {
    try {
      await LocalNotification(title: title, body: body).show();
    } catch (_) {}
  }

  @override
  Future<Map<String, dynamic>> status() async {
    try {
      final s = await agent.get('/status');
      return {for (final k in ['cpu', 'ram', 'battery', 'charging']) if (s[k] != null) k: s[k]};
    } catch (_) {
      return {};
    }
  }

  @override
  Future<String?> listenOnce({String language = 'auto'}) async {
    final r = await agent.post('/voice/listen', {'language': language}, const Duration(seconds: 45));
    return r['text'] as String?;
  }

  @override
  Future<bool> speak(String text, {String language = 'en'}) async {
    try {
      await agent.post('/voice/speak', {'text': text, 'language': language, 'wait': true}, const Duration(minutes: 3));
      return true;
    } catch (_) {
      return false;
    }
  }

  @override
  Future<void> stopSpeaking() async {
    try {
      await agent.post('/voice/stop');
    } catch (_) {}
  }

  @override
  Future<void> emergencyStop() async {
    try {
      await agent.post('/stop');
    } catch (_) {}
  }

  @override
  LocalBrain? get localBrain => AgentBrain(agent);
}
