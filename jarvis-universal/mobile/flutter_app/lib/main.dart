import 'dart:async';
import 'dart:io';

import 'package:flutter/material.dart';
import 'package:jarvis_core/jarvis_core.dart';

import 'native_bridge.dart';
import 'mobile_bridge.dart';
import 'wake_test.dart';

/// Server address can be baked in at build time:  flutter build apk --dart-define=JARVIS_SERVER=https://jarvis.example.com
const defaultServer = String.fromEnvironment('JARVIS_SERVER', defaultValue: 'http://10.0.2.2:8000');

Future<void> main() async {
  WidgetsFlutterBinding.ensureInitialized();
  final bridge = MobileBridge();
  await bridge.init();
  final controller = JarvisController(bridge: bridge, defaultServerUrl: defaultServer);
  await controller.init();
  runApp(MobileApp(c: controller, bridge: bridge));
}

class MobileApp extends StatefulWidget {
  final JarvisController c;
  final MobileBridge bridge;
  const MobileApp({super.key, required this.c, required this.bridge});
  @override
  State<MobileApp> createState() => _MobileAppState();
}

class _MobileAppState extends State<MobileApp> with WidgetsBindingObserver {
  final _nav = GlobalKey<NavigatorState>();
  StreamSubscription? _actions;
  bool _service = false, _bubble = false, _overlayAllowed = false, _wake = false;

  JarvisController get c => widget.c;

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
    _actions = NativeBridge.actions.listen(_onAction);
    _refreshNative();
    if (c.prefs.get<bool>('android_service') == true) NativeBridge.startService();
    // "Hey JARVIS" can only (re)start while the app is on screen, so turn it back on at launch.
    if (c.prefs.get<bool>('android_wake') == true) {
      NativeBridge.startWakeWord().then((ok) async {
        if (!ok) {
          // e.g. it crashed last time: leave it off and say why
          await c.prefs.set('android_wake', false);
          final why = await NativeBridge.wakeWordError();
          if (why != null) _snack(why);
        }
        await _refreshNative();
      });
    }
    c.addListener(_onController);
    _onController();
  }

  @override
  void dispose() {
    WidgetsBinding.instance.removeObserver(this);
    _actions?.cancel();
    c.removeListener(_onController);
    super.dispose();
  }

  String? _widgetText, _pushSentFor;
  bool _pushAsked = false;

  /// iOS: keep the widget's "last reply" current, and register for push once signed in.
  void _onController() {
    if (!NativeBridge.isIOS || !c.signedIn) return;
    if (!c.busy && c.messages.isNotEmpty && c.messages.last.role == 'assistant') {
      final text = c.messages.last.content.trim();
      if (text.isNotEmpty && text != _widgetText) {
        _widgetText = text;
        NativeBridge.updateWidget(text);
      }
    }
    if (!_pushAsked) {
      _pushAsked = true;
      NativeBridge.registerPush();
    }
    final token = c.prefs.get<String>('push_token');
    if (token != null && c.api.deviceId != null && _pushSentFor != '${c.api.deviceId}:$token') {
      _pushSentFor = '${c.api.deviceId}:$token';
      c.setPushToken(token);
    }
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState s) {
    // Permissions are granted in system settings; re-check when the user comes back.
    if (s == AppLifecycleState.resumed) _refreshNative();
  }

  Future<void> _refreshNative() async {
    if (!NativeBridge.supported) return;
    final changed = await widget.bridge.refreshPermissions();
    final service = await NativeBridge.serviceRunning();
    final bubble = await NativeBridge.bubbleShowing();
    final overlay = await NativeBridge.canDrawOverlays();
    final wake = await NativeBridge.wakeWordRunning();
    if (mounted) {
      setState(() {
        _wake = wake;
        _service = service;
        _bubble = bubble;
        _overlayAllowed = overlay;
      });
    }
    if (changed) await c.syncCapabilities();
    // the user just granted "display over other apps" after asking for the bubble
    if (overlay && !bubble && c.prefs.get<bool>('android_bubble') == true) {
      final ok = await NativeBridge.showBubble();
      if (mounted) setState(() => _bubble = ok);
    }
  }

  Future<void> _onAction(Map<String, String> a) async {
    if (a['action'] == 'push_token') {
      await c.prefs.set('push_token', a['token'] ?? '');
      _onController();
      return;
    }
    if (!c.signedIn) return; // the login screen is showing; nothing to do yet
    switch (a['action']) {
      case 'listen':
        if (!c.busy) await c.listen();
      case 'stop':
        await c.emergencyStop();
        _snack('Emergency stop sent to all your devices.');
      case 'share':
        final text = a['text']?.trim() ?? '';
        if (text.isNotEmpty) await c.send(text);
    }
  }

  void _snack(String m) {
    final ctx = _nav.currentContext;
    if (ctx != null) ScaffoldMessenger.of(ctx).showSnackBar(SnackBar(content: Text(m)));
  }

  Future<void> _toggleService(bool on) async {
    await c.prefs.set('android_service', on);
    on ? await NativeBridge.startService() : await NativeBridge.stopService();
    await Future.delayed(const Duration(milliseconds: 300));
    await _refreshNative();
  }

  Future<void> _toggleWake(BuildContext ctx, bool on) async {
    if (!on) {
      await c.prefs.set('android_wake', false);
      await NativeBridge.stopWakeWord();
      await Future.delayed(const Duration(milliseconds: 300));
      return _refreshNative();
    }
    final ok = await confirmDialog(
      ctx,
      'Hey JARVIS (always listening)',
      'JARVIS will keep the microphone on and listen for "Hey JARVIS", also when the app is closed and the '
          'phone is locked, like Alexa.\n\n'
          '• The sound is checked on this phone only and thrown away. Nothing is recorded or sent until you say '
          '"Hey JARVIS".\n'
          '• Android shows a permanent "Listening for Hey JARVIS" notification. Pause or turn it off there at any time.\n'
          '• It uses extra battery (a few percent a day).\n'
          '• To open over the lock screen without a tap, also allow "Display over other apps" (the floating bubble '
          'permission).',
      ok: 'Turn on',
    );
    if (!ok) return;
    if (!await widget.bridge.ensureMicrophone()) {
      _snack('JARVIS needs the microphone permission for Hey JARVIS.');
      return;
    }
    await c.prefs.set('android_wake', true);
    final started = await NativeBridge.startWakeWord();
    await Future.delayed(const Duration(milliseconds: 600));
    await _refreshNative();
    if (!started || !_wake) {
      _snack('Could not start Hey JARVIS: ${await NativeBridge.wakeWordError() ?? 'unknown error'}');
    } else if (ctx.mounted) {
      await showWakeTest(ctx, onSensitivity: NativeBridge.setWakeSensitivity);
    }
  }

  Future<void> _toggleBubble(bool on) async {
    await c.prefs.set('android_bubble', on);
    if (!on) {
      await NativeBridge.hideBubble();
    } else if (!await NativeBridge.canDrawOverlays()) {
      _snack('Allow "Display over other apps" for JARVIS, then come back.');
      await NativeBridge.openOverlaySettings();
    } else {
      await NativeBridge.showBubble();
    }
    await _refreshNative();
  }

  Future<void> _accessibility(BuildContext ctx) async {
    if (widget.bridge.accessibilityOn) {
      _snack('Turn it off in Settings > Accessibility > JARVIS actions.');
      await NativeBridge.openAccessibilitySettings();
      return;
    }
    final ok = await confirmDialog(
      ctx,
      'Phone actions (optional)',
      'If you turn on the JARVIS accessibility service, JARVIS can press Back, Home or Recents, open '
          'notifications or quick settings, lock the screen, and take a screenshot when you ask, including '
          'from your PC. Each request from another device asks you here first.\n\n'
          'JARVIS does not read your screen, and it cannot tap or type in other apps. '
          'You can turn this off at any time in Settings > Accessibility.',
      ok: 'Open settings',
    );
    if (ok) await NativeBridge.openAccessibilitySettings();
  }

  @override
  Widget build(BuildContext context) => JarvisApp(
        c: c,
        navigatorKey: _nav,
        extraSettings: (ctx) => [
          if (NativeBridge.supported) ...[
            const SizedBox(height: 10),
            const JLabel('This phone'),
            SwitchListTile(
              value: _service,
              onChanged: _toggleService,
              secondary: const Icon(Icons.wifi_tethering_rounded, color: JColors.cyan),
              title: const Text('Stay connected in the background'),
              subtitle: const Text(
                  'Shows a permanent notification with Ask and Emergency stop buttons, so commands from your other devices '
                  'arrive when the app is closed. It does not use the microphone (see Hey JARVIS below). Uses some battery.',
                  style: TextStyle(color: JColors.dim, fontSize: 12.5)),
            ),
            SwitchListTile(
              value: _wake,
              onChanged: (on) => _toggleWake(ctx, on),
              secondary: const Icon(Icons.record_voice_over_rounded, color: JColors.cyan),
              title: const Text('Hey JARVIS (always listening)'),
              subtitle: Text(
                  'Say "Hey JARVIS" with the app closed or the phone locked. Checked on this phone only; '
                  'shows a permanent notification; uses some battery.'
                  '${_wake && !_overlayAllowed ? ' Allow "Display over other apps" (Floating bubble) so it opens without a tap.' : ''}',
                  style: const TextStyle(color: JColors.dim, fontSize: 12.5)),
            ),
            if (_wake)
              ListTile(
                leading: const Icon(Icons.graphic_eq_rounded, color: JColors.cyan),
                title: const Text('Test Hey JARVIS and sensitivity'),
                subtitle: const Text('See if the microphone hears you and how well "Hey JARVIS" is recognised.',
                    style: TextStyle(color: JColors.dim, fontSize: 12.5)),
                onTap: () => showWakeTest(ctx, onSensitivity: NativeBridge.setWakeSensitivity),
              ),
            SwitchListTile(
              value: _bubble,
              onChanged: _toggleBubble,
              secondary: const Icon(Icons.bubble_chart_rounded, color: JColors.cyan),
              title: const Text('Floating bubble'),
              subtitle: Text(
                  _overlayAllowed
                      ? 'Tap the bubble to talk, drag it to move, long-press to hide it.'
                      : 'Needs "Display over other apps" permission. You grant it in system settings.',
                  style: const TextStyle(color: JColors.dim, fontSize: 12.5)),
            ),
            ListTile(
              leading: Icon(Icons.accessibility_new_rounded,
                  color: widget.bridge.accessibilityOn ? JColors.ok : JColors.cyan),
              title: Text('Phone actions: ${widget.bridge.accessibilityOn ? 'on' : 'off'}'),
              subtitle: const Text('Optional. Back, Home, Recents, notifications and lock screen, after you consent.',
                  style: TextStyle(color: JColors.dim, fontSize: 12.5)),
              onTap: () => _accessibility(ctx),
            ),
            const ListTile(
              leading: Icon(Icons.dashboard_customize_rounded, color: JColors.cyan),
              title: Text('Quick Settings tile'),
              subtitle: Text('Pull down Quick Settings, tap the edit (pencil) button, and drag "JARVIS" in. '
                  'You can also share any text or link to JARVIS from the share menu.',
                  style: TextStyle(color: JColors.dim, fontSize: 12.5)),
            ),
          ],
          if (Platform.isIOS) ...[
            const SizedBox(height: 10),
            const JLabel('This iPhone'),
            const ListTile(
              leading: Icon(Icons.mic_rounded, color: JColors.cyan),
              title: Text('Siri and Shortcuts'),
              subtitle: Text('Say "Ask JARVIS" to Siri, or add the JARVIS widget to your Home or Lock Screen.',
                  style: TextStyle(color: JColors.dim, fontSize: 12.5)),
            ),
          ],
        ],
      );
}
