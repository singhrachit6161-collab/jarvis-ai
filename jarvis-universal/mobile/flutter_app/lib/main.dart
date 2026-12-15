import 'dart:async';
import 'dart:io';

import 'package:flutter/material.dart';
import 'package:jarvis_core/jarvis_core.dart';

import 'android_native.dart';
import 'mobile_bridge.dart';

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
  bool _service = false, _bubble = false, _overlayAllowed = false;

  JarvisController get c => widget.c;

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
    _actions = AndroidNative.actions.listen(_onAction);
    _refreshNative();
    if (c.prefs.get<bool>('android_service') == true) AndroidNative.startService();
  }

  @override
  void dispose() {
    WidgetsBinding.instance.removeObserver(this);
    _actions?.cancel();
    super.dispose();
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState s) {
    // Permissions are granted in system settings; re-check when the user comes back.
    if (s == AppLifecycleState.resumed) _refreshNative();
  }

  Future<void> _refreshNative() async {
    if (!AndroidNative.supported) return;
    final changed = await widget.bridge.refreshPermissions();
    final service = await AndroidNative.serviceRunning();
    final bubble = await AndroidNative.bubbleShowing();
    final overlay = await AndroidNative.canDrawOverlays();
    if (mounted) {
      setState(() {
        _service = service;
        _bubble = bubble;
        _overlayAllowed = overlay;
      });
    }
    if (changed) await c.syncCapabilities();
    // the user just granted "display over other apps" after asking for the bubble
    if (overlay && !bubble && c.prefs.get<bool>('android_bubble') == true) {
      final ok = await AndroidNative.showBubble();
      if (mounted) setState(() => _bubble = ok);
    }
  }

  Future<void> _onAction(Map<String, String> a) async {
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
    on ? await AndroidNative.startService() : await AndroidNative.stopService();
    await Future.delayed(const Duration(milliseconds: 300));
    await _refreshNative();
  }

  Future<void> _toggleBubble(bool on) async {
    await c.prefs.set('android_bubble', on);
    if (!on) {
      await AndroidNative.hideBubble();
    } else if (!await AndroidNative.canDrawOverlays()) {
      _snack('Allow "Display over other apps" for JARVIS, then come back.');
      await AndroidNative.openOverlaySettings();
    } else {
      await AndroidNative.showBubble();
    }
    await _refreshNative();
  }

  Future<void> _accessibility(BuildContext ctx) async {
    if (widget.bridge.accessibilityOn) {
      _snack('Turn it off in Settings > Accessibility > JARVIS actions.');
      await AndroidNative.openAccessibilitySettings();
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
    if (ok) await AndroidNative.openAccessibilitySettings();
  }

  @override
  Widget build(BuildContext context) => JarvisApp(
        c: c,
        navigatorKey: _nav,
        extraSettings: (ctx) => [
          if (AndroidNative.supported) ...[
            const SizedBox(height: 10),
            const JLabel('This phone'),
            SwitchListTile(
              value: _service,
              onChanged: _toggleService,
              secondary: const Icon(Icons.wifi_tethering_rounded, color: JColors.cyan),
              title: const Text('Stay connected in the background'),
              subtitle: const Text(
                  'Shows a permanent notification with Ask and Emergency stop buttons, so commands from your other devices '
                  'arrive when the app is closed. It never listens in the background. Uses some battery.',
                  style: TextStyle(color: JColors.dim, fontSize: 12.5)),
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
