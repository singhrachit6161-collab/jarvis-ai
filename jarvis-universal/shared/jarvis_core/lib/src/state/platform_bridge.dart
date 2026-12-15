import '../api/models.dart';

/// Result of running a remote command on this device.
class CommandResult {
  final String status; // done | failed | rejected
  final String message;
  const CommandResult(this.status, this.message);
  static CommandResult done(String m) => CommandResult('done', m);
  static CommandResult failed(String m) => CommandResult('failed', m);
  static CommandResult rejected(String m) => CommandResult('rejected', m);
}

/// Native features differ per platform. Each app (mobile, desktop) provides its own implementation,
/// keeping platform-specific code out of the shared core.
abstract class PlatformBridge {
  /// 'windows' | 'android' | 'ios' | 'linux' | 'macos'
  String get platform;

  String get defaultDeviceName;

  /// Actions other devices may send to this one (also shown to the AI).
  List<String> get capabilities;

  /// Run a command another device sent. Implementations must validate arguments, ask the user
  /// for confirmation where the action is sensitive, and never run arbitrary shell commands.
  Future<CommandResult> runCommand(JarvisTask task, Future<bool> Function(String question) confirm);

  /// Show a notification that came from another device (or a finished task).
  Future<void> notify(String title, String body) async {}

  /// Optional system status to share with the user's other devices (battery, cpu, ...).
  Future<Map<String, dynamic>> status() async => {};

  /// Voice: record one utterance and return the transcript, or null if unavailable.
  Future<String?> listenOnce({String language = 'auto'}) async => null;

  /// Voice: speak text aloud. Return false if TTS is unavailable.
  Future<bool> speak(String text, {String language = 'en'}) async => false;
  Future<void> stopSpeaking() async {}

  /// Emergency stop requested from any device: abort automation immediately.
  Future<void> emergencyStop() async {}

  /// Quick mode: open a link the AI chose (a website, or a YouTube video to play) on this device.
  /// Return false if not supported. Implementations must only open http(s) links.
  Future<bool> openExternal(String url) async => false;

  /// Local AI brain (desktop agent with Ollama), if this platform has one.
  LocalBrain? get localBrain => null;
}

/// Desktop only: chat answered by the local Python agent (Ollama) instead of the cloud backend.
abstract class LocalBrain {
  Future<bool> available();
  Stream<ChatEvent> chat(String text, {String? conversationId});
}
