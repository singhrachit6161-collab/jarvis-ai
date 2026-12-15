import 'dart:io';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:hotkey_manager/hotkey_manager.dart';
import 'package:jarvis_core/jarvis_core.dart';
import 'package:local_notifier/local_notifier.dart';
import 'package:tray_manager/tray_manager.dart';
import 'package:window_manager/window_manager.dart';

import 'agent_client.dart';
import 'desktop_bridge.dart';

const defaultServer = String.fromEnvironment('JARVIS_SERVER', defaultValue: 'http://127.0.0.1:8000');
const _normalSize = Size(1360, 860);
const _orbSize = Size(190, 210);

Future<void> main() async {
  WidgetsFlutterBinding.ensureInitialized();
  await windowManager.ensureInitialized();
  await hotKeyManager.unregisterAll();
  try {
    await localNotifier.setup(appName: 'JARVIS', shortcutPolicy: ShortcutPolicy.requireCreate);
  } catch (_) {}

  await windowManager.waitUntilReadyToShow(
    const WindowOptions(size: _normalSize, minimumSize: Size(420, 560), center: true, title: 'JARVIS', backgroundColor: JColors.bg),
    () async {
      await windowManager.show();
      await windowManager.focus();
    },
  );

  final agent = AgentClient();
  final controller = JarvisController(bridge: DesktopBridge(agent), defaultServerUrl: defaultServer);
  await controller.init();
  runApp(DesktopRoot(c: controller, agent: agent));
}

class DesktopRoot extends StatefulWidget {
  final JarvisController c;
  final AgentClient agent;
  const DesktopRoot({super.key, required this.c, required this.agent});
  @override
  State<DesktopRoot> createState() => _DesktopRootState();
}

class _DesktopRootState extends State<DesktopRoot> with TrayListener, WindowListener {
  bool _orbMode = false;
  Map<String, dynamic>? _agentHealth;
  final _hotkey = HotKey(key: PhysicalKeyboardKey.keyJ, modifiers: [HotKeyModifier.control, HotKeyModifier.alt], scope: HotKeyScope.system);

  @override
  void initState() {
    super.initState();
    trayManager.addListener(this);
    windowManager.addListener(this);
    _setupTray();
    // Global shortcut Ctrl+Alt+J: show JARVIS and start listening.
    hotKeyManager.register(_hotkey, keyDownHandler: (_) async {
      await windowManager.show();
      await windowManager.focus();
      if (widget.c.signedIn && !widget.c.busy) widget.c.listen();
    });
    widget.c.addListener(_pairAgentIfNeeded);
    _pairAgentIfNeeded();
  }

  Future<void> _setupTray() async {
    try {
      await trayManager.setIcon(Platform.isWindows ? 'assets/tray.ico' : 'assets/tray.png');
      await trayManager.setToolTip('JARVIS');
      await trayManager.setContextMenu(Menu(items: [
        MenuItem(key: 'show', label: 'Open JARVIS'),
        MenuItem(key: 'orb', label: 'Floating orb'),
        MenuItem(key: 'listen', label: 'Listen  (Ctrl+Alt+J)'),
        MenuItem.separator(),
        MenuItem(key: 'stop', label: 'Emergency stop'),
        MenuItem(key: 'quit', label: 'Quit'),
      ]));
    } catch (_) {}
  }

  /// The agent registers itself as a device using the user's session, so the user signs in only once.
  bool _pairing = false;
  Future<void> _pairAgentIfNeeded() async {
    if (_pairing || !widget.c.signedIn) return;
    _pairing = true;
    try {
      final h = await widget.agent.health();
      setState(() => _agentHealth = h);
      if (h != null && h['paired_user'] != widget.c.api.session?.userId) {
        await widget.agent.post('/pair', {
          'server_url': widget.c.serverUrl,
          'access_token': await widget.c.api.freshAccessToken(),
          'device_name': Platform.localHostname,
        });
        setState(() {});
        await widget.c.loadDevices();
      }
    } catch (_) {
    } finally {
      _pairing = false;
    }
  }

  Future<void> _setOrbMode(bool on) async {
    setState(() => _orbMode = on);
    if (on) {
      await windowManager.setTitleBarStyle(TitleBarStyle.hidden, windowButtonVisibility: false);
      await windowManager.setMinimumSize(_orbSize);
      await windowManager.setSize(_orbSize);
      await windowManager.setAlwaysOnTop(true);
      await windowManager.setSkipTaskbar(true);
      await windowManager.setBackgroundColor(Colors.transparent);
    } else {
      await windowManager.setTitleBarStyle(TitleBarStyle.normal);
      await windowManager.setAlwaysOnTop(false);
      await windowManager.setSkipTaskbar(false);
      await windowManager.setMinimumSize(const Size(420, 560));
      await windowManager.setSize(_normalSize);
      await windowManager.center();
    }
  }

  @override
  void onTrayIconMouseDown() => windowManager.show();

  @override
  void onTrayIconRightMouseDown() => trayManager.popUpContextMenu();

  @override
  void onTrayMenuItemClick(MenuItem item) async {
    switch (item.key) {
      case 'show':
        await _setOrbMode(false);
        await windowManager.show();
      case 'orb':
        await windowManager.show();
        await _setOrbMode(true);
      case 'listen':
        await windowManager.show();
        widget.c.listen();
      case 'stop':
        await widget.c.emergencyStop();
      case 'quit':
        await hotKeyManager.unregisterAll();
        await trayManager.destroy();
        exit(0);
    }
  }

  @override
  void dispose() {
    trayManager.removeListener(this);
    windowManager.removeListener(this);
    widget.c.removeListener(_pairAgentIfNeeded);
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    if (_orbMode) {
      return MaterialApp(
        debugShowCheckedModeBanner: false,
        theme: jarvisTheme(),
        home: Scaffold(backgroundColor: Colors.transparent, body: _FloatingOrb(c: widget.c, onExpand: () => _setOrbMode(false))),
      );
    }
    return Stack(textDirection: TextDirection.ltr, children: [
      JarvisApp(
        c: widget.c,
        extraSettings: (ctx) => [
          const SizedBox(height: 10),
          const JLabel('This PC'),
          ListTile(
            leading: Icon(_agentHealth != null ? Icons.memory_rounded : Icons.warning_amber_rounded,
                color: _agentHealth != null ? JColors.ok : JColors.amber),
            title: Text(_agentHealth != null ? 'Desktop agent running' : 'Desktop agent not running'),
            subtitle: Text(
              _agentHealth != null
                  ? 'Automation: ${_agentHealth!['automation'] == true ? 'on' : 'off'} · Local model: ${_agentHealth!['model'] ?? '-'}'
                      ' · ${_agentHealth!['brain_ready'] == true ? 'ready' : 'not installed'}'
                  : 'Start run_desktop.bat to enable voice, automation and the local brain.',
              style: const TextStyle(color: JColors.dim, fontSize: 12.5),
            ),
            trailing: IconButton(
                onPressed: () async {
                  final h = await widget.agent.health();
                  setState(() => _agentHealth = h);
                  _pairAgentIfNeeded();
                },
                icon: const Icon(Icons.refresh, color: JColors.cyan)),
          ),
          ListTile(
            leading: const Icon(Icons.blur_circular_rounded, color: JColors.cyan),
            title: const Text('Floating orb (always on top)'),
            subtitle: const Text('Global shortcut: Ctrl+Alt+J to listen', style: TextStyle(color: JColors.dim, fontSize: 12.5)),
            onTap: () => _setOrbMode(true),
          ),
        ],
      ),
    ]);
  }
}

/// Compact, draggable, always-on-top orb. Tap to talk, double-tap to expand.
class _FloatingOrb extends StatelessWidget {
  final JarvisController c;
  final VoidCallback onExpand;
  const _FloatingOrb({required this.c, required this.onExpand});

  @override
  Widget build(BuildContext context) => ListenableBuilder(
        listenable: c,
        builder: (_, _) => GestureDetector(
          onPanStart: (_) => windowManager.startDragging(),
          onDoubleTap: onExpand,
          child: Column(mainAxisSize: MainAxisSize.min, children: [
            CoreOrb(
              state: c.state,
              size: 170,
              onTap: () => c.state == AssistantState.speaking ? c.stopSpeaking() : (c.busy ? null : c.listen()),
            ),
            Text(c.statusText,
                maxLines: 1,
                overflow: TextOverflow.ellipsis,
                style: TextStyle(color: JColors.forState(c.state), fontSize: 12, shadows: const [Shadow(blurRadius: 6)])),
          ]),
        ),
      );
}
