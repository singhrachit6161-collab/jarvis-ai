import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:jarvis_core/jarvis_core.dart';
import 'package:jarvis_mobile/android_native.dart';
import 'package:jarvis_mobile/mobile_bridge.dart';

JarvisTask cmd(String action, Map<String, dynamic> args) => JarvisTask(
      id: 't1', kind: 'command', title: action, payload: {'action': action, 'args': args},
      status: 'sent', createdAt: DateTime.now());

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();
  final calls = <MethodCall>[];

  setUp(() {
    calls.clear();
    AndroidNative.debugSupported = true;
    TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger
        .setMockMethodCallHandler(const MethodChannel('jarvis/native'), (call) async {
      calls.add(call);
      switch (call.method) {
        case 'globalActions':
          return ['back', 'home', 'recents', 'notifications', 'lock_screen'];
        case 'globalAction':
          return null; // success
        case 'accessibilityEnabled':
          return true;
      }
      return null;
    });
  });

  test('phone_action is offered only when accessibility is on', () async {
    final b = MobileBridge();
    expect(b.capabilities, isNot(contains('phone_action')));
    expect(await b.refreshPermissions(), isTrue);
    expect(b.capabilities, contains('phone_action'));
  });

  test('phone_action validates the name and asks first', () async {
    final b = MobileBridge()..accessibilityOn = true;

    var r = await b.runCommand(cmd('phone_action', {'name': 'factory_reset'}), (_) async => true);
    expect(r.status, 'rejected');
    expect(calls.where((c) => c.method == 'globalAction'), isEmpty);

    r = await b.runCommand(cmd('phone_action', {'name': 'home'}), (_) async => false);
    expect(r.status, 'rejected');
    expect(calls.where((c) => c.method == 'globalAction'), isEmpty);

    String? asked;
    r = await b.runCommand(cmd('phone_action', {'name': 'home'}), (q) async {
      asked = q;
      return true;
    });
    expect(r.status, 'done');
    expect(asked, contains('home'));
    expect(calls.where((c) => c.method == 'globalAction').single.arguments, {'name': 'home'});
  });

  test('open_url only allows http(s) links', () async {
    final b = MobileBridge();
    for (final url in ['javascript:alert(1)', 'file:///sdcard/x', 'intent://scan', 'tel:123', '']) {
      final r = await b.runCommand(cmd('open_url', {'url': url}), (_) async => true);
      expect(r.status, 'rejected', reason: url);
    }
  });

  test('unknown actions are rejected', () async {
    final r = await MobileBridge().runCommand(cmd('run_shell', {'cmd': 'rm -rf /'}), (_) async => true);
    expect(r.status, 'rejected');
  });
}
