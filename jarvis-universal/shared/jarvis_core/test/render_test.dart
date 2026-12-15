import 'dart:io';
import 'dart:ui' as ui;

import 'package:flutter/material.dart';
import 'package:flutter/rendering.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:jarvis_core/jarvis_core.dart';

Future<void> _shot(WidgetTester t, GlobalKey key, String path) async {
  final boundary = key.currentContext!.findRenderObject()! as RenderRepaintBoundary;
  await t.runAsync(() async {
    final img = await boundary.toImage(pixelRatio: 1);
    final png = await img.toByteData(format: ui.ImageByteFormat.png);
    await File(path).writeAsBytes(png!.buffer.asUint8List());
  });
}

void main() {
  testWidgets('background and orb render', (t) async {
    final key = GlobalKey();
    t.view.physicalSize = const Size(1000, 700);
    t.view.devicePixelRatio = 1;
    await t.pumpWidget(MaterialApp(
      theme: jarvisTheme(),
      home: RepaintBoundary(
        key: key,
        child: const JarvisBackground(child: Center(child: CoreOrb(state: AssistantState.thinking, size: 240))),
      ),
    ));
    await t.pump(const Duration(milliseconds: 500));
    final out = Platform.environment['RENDER_OUT'];
    if (out != null) await _shot(t, key, out);
    expect(find.byType(CoreOrb), findsOneWidget);
  });
}
