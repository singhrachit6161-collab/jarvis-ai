import 'dart:async';
import 'dart:io';

import 'package:flutter/services.dart';

/// Android-only native features (see android/app/src/main/kotlin/.../MainActivity.kt).
/// Every method is a no-op returning false/null on other platforms.
class AndroidNative {
  static const _m = MethodChannel('jarvis/native');
  static const _events = EventChannel('jarvis/actions');

  /// Tests can force the Android code paths on other hosts.
  static bool? debugSupported;
  static bool get supported => debugSupported ?? Platform.isAndroid;

  /// Actions from the Quick Settings tile, floating bubble, notification buttons and share sheet:
  /// {'action': 'listen' | 'open' | 'stop' | 'share', 'text': '...'(share only)}
  static Stream<Map<String, String>> get actions => supported
      ? _events.receiveBroadcastStream().map((e) => Map<String, String>.from(e as Map))
      : const Stream.empty();

  static Future<T?> _call<T>(String method, [Map<String, dynamic>? args]) async {
    if (!supported) return null;
    try {
      return await _m.invokeMethod<T>(method, args);
    } on PlatformException {
      return null;
    }
  }

  // background connection (foreground service)
  static Future<void> startService() => _call('startService');
  static Future<void> stopService() => _call('stopService');
  static Future<bool> serviceRunning() async => await _call<bool>('serviceRunning') ?? false;

  // floating bubble
  static Future<bool> canDrawOverlays() async => await _call<bool>('canDrawOverlays') ?? false;
  static Future<void> openOverlaySettings() => _call('openOverlaySettings');
  static Future<bool> showBubble() async => await _call<bool>('showBubble') ?? false;
  static Future<void> hideBubble() => _call('hideBubble');
  static Future<bool> bubbleShowing() async => await _call<bool>('bubbleShowing') ?? false;

  // optional accessibility service (global actions only)
  static Future<bool> accessibilityEnabled() async => await _call<bool>('accessibilityEnabled') ?? false;
  static Future<void> openAccessibilitySettings() => _call('openAccessibilitySettings');
  static Future<List<String>> globalActions() async =>
      (await _call<List<dynamic>>('globalActions'))?.cast<String>() ?? const [];

  /// Returns null on success, otherwise the reason it failed.
  static Future<String?> globalAction(String name) async {
    if (!supported) return 'Not available on this platform.';
    try {
      return await _m.invokeMethod<String?>('globalAction', {'name': name});
    } on PlatformException catch (e) {
      return e.message ?? 'Failed';
    }
  }
}
