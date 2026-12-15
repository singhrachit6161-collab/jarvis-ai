import 'package:flutter/material.dart';
import 'package:jarvis_core/jarvis_core.dart';

import 'mobile_bridge.dart';

/// Server address can be baked in at build time:  flutter build apk --dart-define=JARVIS_SERVER=https://jarvis.example.com
const defaultServer = String.fromEnvironment('JARVIS_SERVER', defaultValue: 'http://10.0.2.2:8000');

Future<void> main() async {
  WidgetsFlutterBinding.ensureInitialized();
  final bridge = MobileBridge();
  await bridge.init();
  final controller = JarvisController(bridge: bridge, defaultServerUrl: defaultServer);
  await controller.init();
  runApp(JarvisApp(c: controller));
}
