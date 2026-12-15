import 'dart:async';

import 'package:flutter/material.dart';

import '../../state/controller.dart';
import '../theme.dart';
import '../widgets/core_orb.dart';
import '../widgets/glass.dart';
import 'chat_view.dart';
import 'login_screen.dart';
import 'panels.dart';

/// Root widget shared by all apps.
class JarvisApp extends StatelessWidget {
  final JarvisController c;
  final List<Widget> Function(BuildContext)? extraSettings;
  final GlobalKey<NavigatorState>? navigatorKey;
  const JarvisApp({super.key, required this.c, this.extraSettings, this.navigatorKey});

  @override
  Widget build(BuildContext context) => MaterialApp(
        title: 'JARVIS',
        debugShowCheckedModeBanner: false,
        theme: jarvisTheme(),
        navigatorKey: navigatorKey,
        home: ListenableBuilder(
          listenable: c,
          builder: (ctx, _) {
            if (!c.ready) return const Scaffold(body: JarvisBackground(child: Center(child: CoreOrb(state: AssistantState.thinking))));
            if (!c.signedIn) return LoginScreen(c: c);
            return HomeShell(c: c, extraSettings: extraSettings);
          },
        ),
      );
}

class HomeShell extends StatefulWidget {
  final JarvisController c;
  final List<Widget> Function(BuildContext)? extraSettings;
  const HomeShell({super.key, required this.c, this.extraSettings});
  @override
  State<HomeShell> createState() => _HomeShellState();
}

class _HomeShellState extends State<HomeShell> {
  int _tab = 0; // mobile tabs, and desktop right-panel tabs
  late Timer _clock;
  DateTime _now = DateTime.now();

  @override
  void initState() {
    super.initState();
    _clock = Timer.periodic(const Duration(seconds: 15), (_) => setState(() => _now = DateTime.now()));
    // Sensitive commands from other devices are confirmed here, on the device that will run them.
    widget.c.confirmHandler = (q) => confirmDialog(context, 'Allow this action?', q, ok: 'Allow');
  }

  @override
  void dispose() {
    _clock.cancel();
    widget.c.confirmHandler = null;
    super.dispose();
  }

  Future<void> _stop() async {
    final r = await widget.c.emergencyStop();
    if (mounted) toast(context, 'Emergency stop sent to ${r['connections_notified'] ?? 0} connection(s).');
  }

  @override
  Widget build(BuildContext context) {
    return ListenableBuilder(
      listenable: widget.c,
      builder: (context, _) => LayoutBuilder(
        builder: (context, box) => box.maxWidth >= 1000 ? _desktop(context) : _mobile(context, box),
      ),
    );
  }

  // ------------------------------------------------------------ shared pieces
  Widget _statusBar({bool compact = false}) {
    final c = widget.c;
    final t = '${_now.hour.toString().padLeft(2, '0')}:${_now.minute.toString().padLeft(2, '0')}';
    return Row(children: [
      Text('J.A.R.V.I.S', style: Theme.of(context).textTheme.titleLarge?.copyWith(color: JColors.cyan, fontSize: compact ? 16 : 20)),
      const SizedBox(width: 12),
      Tooltip(
        message: c.online ? 'Connected and syncing' : 'Offline — showing saved data, reconnecting…',
        child: Icon(c.online ? Icons.cloud_done_rounded : Icons.cloud_off_rounded, size: 18, color: c.online ? JColors.ok : JColors.amber),
      ),
      const Spacer(),
      if (!compact) Text(t, style: Theme.of(context).textTheme.titleMedium?.copyWith(color: JColors.text)),
      const SizedBox(width: 12),
      Tooltip(
        message: 'Emergency stop: halt automation on all devices',
        child: OutlinedButton.icon(
          style: OutlinedButton.styleFrom(
              foregroundColor: JColors.danger,
              side: const BorderSide(color: JColors.danger),
              padding: EdgeInsets.symmetric(horizontal: compact ? 10 : 14)),
          onPressed: _stop,
          icon: const Icon(Icons.pan_tool_rounded, size: 16),
          label: Text(compact ? 'STOP' : 'EMERGENCY STOP', style: const TextStyle(fontFamily: JFonts.display, fontSize: 11)),
        ),
      ),
    ]);
  }

  Widget _orbBlock(double size) {
    final c = widget.c;
    return Column(mainAxisSize: MainAxisSize.min, children: [
      CoreOrb(
        state: c.state,
        size: size,
        onTap: () => c.state == AssistantState.speaking ? c.stopSpeaking() : (c.busy ? null : c.listen()),
      ),
      const SizedBox(height: 6),
      Text(c.state.name.toUpperCase(),
          style: Theme.of(context).textTheme.titleMedium?.copyWith(color: JColors.forState(c.state), letterSpacing: 4)),
      Text(c.statusText, maxLines: 1, overflow: TextOverflow.ellipsis, style: const TextStyle(color: JColors.dim)),
      if (c.providerLabel != null) Text(c.providerLabel!, style: const TextStyle(color: JColors.dim, fontSize: 11.5)),
    ]);
  }

  List<Widget> _extra() => widget.extraSettings?.call(context) ?? const [];

  // ------------------------------------------------------------ desktop / laptop
  Widget _desktop(BuildContext context) {
    final c = widget.c;
    return Scaffold(
      body: JarvisBackground(
        child: SafeArea(
          child: Padding(
            padding: const EdgeInsets.all(14),
            child: Column(children: [
              _statusBar(),
              const SizedBox(height: 12),
              Expanded(
                child: Row(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
                  SizedBox(width: 270, child: GlassPanel(child: ConversationList(c: c))),
                  const SizedBox(width: 14),
                  Expanded(
                    child: GlassPanel(
                      padding: const EdgeInsets.all(8),
                      glow: JColors.forState(c.state),
                      child: Column(children: [
                        const SizedBox(height: 6),
                        _orbBlock(c.messages.isEmpty ? 240 : 150),
                        Expanded(child: ChatView(c: c)),
                      ]),
                    ),
                  ),
                  const SizedBox(width: 14),
                  SizedBox(
                    width: 360,
                    child: GlassPanel(
                      child: Column(children: [
                        SegmentedButton<int>(
                          segments: const [
                            ButtonSegment(value: 0, icon: Icon(Icons.devices_rounded, size: 18), label: Text('Devices')),
                            ButtonSegment(value: 1, icon: Icon(Icons.psychology_rounded, size: 18), label: Text('Memory')),
                            ButtonSegment(value: 2, icon: Icon(Icons.tune_rounded, size: 18), label: Text('Settings')),
                          ],
                          selected: {_tab.clamp(0, 2)},
                          showSelectedIcon: false,
                          onSelectionChanged: (s) => setState(() => _tab = s.first),
                        ),
                        const SizedBox(height: 12),
                        Expanded(
                          child: switch (_tab.clamp(0, 2)) {
                            0 => DevicesPanel(c: c),
                            1 => MemoryPanel(c: c),
                            _ => SettingsPanel(c: c, extra: _extra()),
                          },
                        ),
                      ]),
                    ),
                  ),
                ]),
              ),
            ]),
          ),
        ),
      ),
    );
  }

  // ------------------------------------------------------------ phones & narrow windows
  Widget _mobile(BuildContext context, BoxConstraints box) {
    final c = widget.c;
    final body = switch (_tab) {
      0 => Column(children: [
          if (c.messages.isEmpty || box.maxHeight > 700) _orbBlock(c.messages.isEmpty ? 200 : 96),
          Expanded(child: ChatView(c: c, compact: true)),
        ]),
      1 => Padding(padding: const EdgeInsets.all(12), child: MemoryPanel(c: c)),
      2 => Padding(padding: const EdgeInsets.all(12), child: DevicesPanel(c: c)),
      _ => Padding(padding: const EdgeInsets.all(12), child: SettingsPanel(c: c, extra: _extra())),
    };
    return Scaffold(
      drawer: Drawer(
        backgroundColor: JColors.navy,
        child: SafeArea(
            child: Padding(
                padding: const EdgeInsets.all(12),
                child: ConversationList(c: c, onPicked: () {
                  Navigator.pop(context);
                  setState(() => _tab = 0);
                }))),
      ),
      body: JarvisBackground(
        child: SafeArea(
          child: Column(children: [
            Padding(
              padding: const EdgeInsets.fromLTRB(4, 6, 12, 4),
              child: Row(children: [
                Builder(
                    builder: (ctx) => IconButton(
                        tooltip: 'Conversations',
                        onPressed: () => Scaffold.of(ctx).openDrawer(),
                        icon: const Icon(Icons.menu_rounded, color: JColors.cyan))),
                Expanded(child: _statusBar(compact: true)),
              ]),
            ),
            Expanded(child: body),
          ]),
        ),
      ),
      bottomNavigationBar: NavigationBar(
        backgroundColor: const Color(0xF0050B18),
        indicatorColor: const Color(0x3321E6FF),
        selectedIndex: _tab,
        onDestinationSelected: (i) => setState(() => _tab = i),
        destinations: const [
          NavigationDestination(icon: Icon(Icons.blur_circular_rounded), label: 'Jarvis'),
          NavigationDestination(icon: Icon(Icons.psychology_rounded), label: 'Memory'),
          NavigationDestination(icon: Icon(Icons.devices_rounded), label: 'Devices'),
          NavigationDestination(icon: Icon(Icons.tune_rounded), label: 'Settings'),
        ],
      ),
    );
  }
}
