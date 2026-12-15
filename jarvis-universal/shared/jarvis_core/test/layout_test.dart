import 'dart:io';
import 'dart:ui' as ui;

import 'package:flutter/material.dart';
import 'package:flutter/rendering.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:jarvis_core/jarvis_core.dart';

class FakeBridge extends PlatformBridge {
  @override
  String get platform => 'android';
  @override
  String get defaultDeviceName => 'Pixel';
  @override
  List<String> get capabilities => const ['notify', 'open_url'];
  @override
  Future<CommandResult> runCommand(JarvisTask task, Future<bool> Function(String) confirm) async => CommandResult.done('ok');
}

Future<void> _loadFonts() async {
  Future<void> load(String family, List<String> files) async {
    final l = FontLoader(family);
    for (final f in files) {
      l.addFont(File('assets/fonts/$f').readAsBytes().then((b) => ByteData.view(b.buffer)));
    }
    await l.load();
  }

  await load('packages/jarvis_core/Orbitron', ['Orbitron.ttf']);
  await load('packages/jarvis_core/Rajdhani', ['Rajdhani-Regular.ttf', 'Rajdhani-Medium.ttf', 'Rajdhani-SemiBold.ttf', 'Rajdhani-Bold.ttf']);
}

JarvisController _controller() {
  final c = JarvisController(bridge: FakeBridge(), defaultServerUrl: 'http://localhost:9');
  c.api = JarvisApi(baseUrl: 'http://localhost:9');
  c.ready = true;
  c.online = true;
  c.profile = {'profile': {'display_name': 'Rachit'}};
  c.state = AssistantState.speaking;
  c.statusText = 'Speaking…';
  c.providerLabel = 'Google Gemini · gemini-2.5-flash';
  c.conversationId = 'c1';
  c.devices = [
    Device(id: 'd1', name: 'Pixel 9', platform: 'android', kind: 'app', capabilities: const ['notify'], online: true, status: {'battery': 82}, thisDevice: true),
    Device(id: 'd2', name: 'Gaming PC', platform: 'windows', kind: 'agent', capabilities: const ['open_app', 'open_website'], online: true, status: {'cpu': 14, 'ram': 41}),
  ];
  c.messages = [
    ChatMessage(conversationId: 'c1', role: 'user', content: 'aaj ka weather batao'),
    ChatMessage(conversationId: 'c1', role: 'assistant', content: 'आज नई दिल्ली में आसमान साफ़ है, तापमान 21°C है और हल्की हवा चल रही है।'),
    ChatMessage(conversationId: 'c1', role: 'user', content: 'Open YouTube on my PC', deviceId: 'd1'),
    ChatMessage(conversationId: 'c1', role: 'assistant', content: 'Done — **YouTube** is open on *Gaming PC*.\n\n```python\nprint("hello")\n```'),
  ];
  c.toolFeed.add('✓ run_on_device');
  return c;
}

Future<void> _shot(WidgetTester t, GlobalKey key, String name) async {
  final out = Platform.environment['RENDER_DIR'];
  if (out == null) return;
  final boundary = key.currentContext!.findRenderObject()! as RenderRepaintBoundary;
  await t.runAsync(() async {
    final img = await boundary.toImage(pixelRatio: 1);
    final png = await img.toByteData(format: ui.ImageByteFormat.png);
    await File('$out/$name.png').writeAsBytes(png!.buffer.asUint8List());
  });
}

void main() {
  setUpAll(_loadFonts);

  for (final (name, size) in [('phone', const Size(412, 892)), ('desktop', const Size(1440, 900))]) {
    testWidgets('home layout $name', (t) async {
      t.view.physicalSize = size;
      t.view.devicePixelRatio = 1;
      addTearDown(t.view.reset);
      final key = GlobalKey();
      final c = _controller();
      await t.pumpWidget(RepaintBoundary(
        key: key,
        child: MaterialApp(debugShowCheckedModeBanner: false, theme: jarvisTheme(), home: HomeShell(c: c)),
      ));
      await t.pump(const Duration(milliseconds: 600));
      expect(find.textContaining('Gaming PC'), findsWidgets);
      expect(t.takeException(), isNull);
      await _shot(t, key, name);
    });
  }
}
