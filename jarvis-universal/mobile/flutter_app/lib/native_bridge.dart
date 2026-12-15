import 'dart:async';
import 'dart:io';

import 'package:flutter/services.dart';

/// Native phone features over two channels with the same names on both platforms:
///   Android: android/app/src/main/kotlin/ai/jarvis/jarvis_mobile/MainActivity.kt
///   iOS:     ios/Runner/JarvisNative.swift
/// Android-only methods are no-ops returning false/null elsewhere.
class NativeBridge {
  static const _m = MethodChannel('jarvis/native');
  static const _events = EventChannel('jarvis/actions');

  /// Tests can force the Android code paths on other hosts.
  static bool? debugSupported;
  static bool get supported => debugSupported ?? Platform.isAndroid;
  static bool get isIOS => Platform.isIOS;

  /// Actions from outside the app. Android: Quick Settings tile, floating bubble, notification buttons,
  /// share sheet. iOS: Siri / Shortcuts, widgets, share extension, jarvis:// links, and the APNs token.
  /// {'action': 'listen' | 'open' | 'stop' | 'share' | 'push_token', 'text': ..., 'token': ...}
  static Stream<Map<String, String>> get actions => (supported || isIOS)
      ? _events.receiveBroadcastStream().map((e) => Map<String, String>.from(e as Map))
      : const Stream.empty();

  static Future<T?> _call<T>(String method, [Map<String, dynamic>? args]) async {
    if (!supported) return null;
    try {
      return await _m.invokeMethod<T>(method, args);
    } on PlatformException {
      return null;
    } on MissingPluginException {
      return null;
    }
  }

  // background connection (foreground service)
  static Future<void> startService() => _call('startService');
  static Future<void> stopService() => _call('stopService');
  static Future<bool> serviceRunning() async => await _call<bool>('serviceRunning') ?? false;

  // "Hey JARVIS" wake word (always-listening foreground service with a permanent notification)
  static Future<bool> startWakeWord() async => await _call<bool>('startWakeWord') ?? false;
  static Future<void> stopWakeWord() => _call('stopWakeWord');
  static Future<bool> wakeWordRunning() async => await _call<bool>('wakeWordRunning') ?? false;
  static Future<String?> wakeWordError() => _call<String>('wakeWordError');
  /// Free the microphone while the app itself listens, then hand it back.
  static Future<void> pauseWakeWord() => _call('pauseWakeWord');
  static Future<void> resumeWakeWord() => _call('resumeWakeWord');
  /// Live numbers for the test screen: running, listening, level, score, threshold, detections, error.
  static Future<Map<String, dynamic>> wakeWordStats() async =>
      Map<String, dynamic>.from(await _call<Map>('wakeWordStats') ?? const {});
  static Future<void> wakeWordTest(bool on) => _call('wakeWordTest', {'on': on});
  static Future<void> setWakeSensitivity(double threshold) => _call('setWakeSensitivity', {'threshold': threshold});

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

  // ---------------- iOS ----------------
  /// Show JARVIS's latest reply on the Home / Lock Screen widget.
  static Future<void> updateWidget(String text) async {
    if (!isIOS) return;
    try {
      await _m.invokeMethod('updateWidget', {'text': text});
    } on PlatformException {
      // widget extension not installed
    }
  }

  /// Ask for notification permission and register with APNs; the token arrives as a 'push_token' action.
  static Future<bool> registerPush() async {
    if (!isIOS) return false;
    try {
      return await _m.invokeMethod<bool>('registerPush') ?? false;
    } on PlatformException {
      return false;
    }
  }
}
