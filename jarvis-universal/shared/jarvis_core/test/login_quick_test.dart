import 'dart:io';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:jarvis_core/jarvis_core.dart';

import 'quick_mode_test.dart' show QuickBridge;

// Real app fonts (the test default draws every letter as a wide square).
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

void main() {
  setUpAll(_loadFonts);
  testWidgets('login screen offers "Start without an account" on a phone screen', (t) async {
    t.view.physicalSize = const Size(1080, 2340); // a 360 dp wide phone
    t.view.devicePixelRatio = 3;
    addTearDown(t.view.reset);
    final c = JarvisController(bridge: QuickBridge(), defaultServerUrl: 'https://10.0.2.2:9');
    c.api = JarvisApi(baseUrl: c.defaultServerUrl);
    await t.pumpWidget(MaterialApp(theme: jarvisTheme(), home: LoginScreen(c: c)));
    final btn = find.text('START WITHOUT AN ACCOUNT');
    await t.ensureVisible(btn);
    await t.tap(btn);
    await t.pump();
    expect(c.signedIn, isTrue);
    expect(t.takeException(), isNull);
  });
}
