import 'dart:convert';
import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:jarvis_core/jarvis_core.dart';

class QuickBridge extends PlatformBridge {
  final opened = <String>[];
  final spoken = <String>[];
  @override
  String get platform => 'android';
  @override
  String get defaultDeviceName => 'Phone';
  @override
  List<String> get capabilities => const [];
  @override
  Future<CommandResult> runCommand(JarvisTask task, Future<bool> Function(String) confirm) async => CommandResult.done('ok');
  @override
  Future<bool> openExternal(String url) async {
    opened.add(url);
    return true;
  }

  @override
  Future<bool> speak(String text, {String language = 'en'}) async {
    spoken.add('$language:$text');
    return true;
  }
}

void main() {
  late HttpServer server;
  final received = <Map>[];

  setUp(() async {
    received.clear();
    server = await HttpServer.bind(InternetAddress.loopbackIPv4, 0);
    server.listen((req) async {
      final body = jsonDecode(await utf8.decoder.bind(req).join()) as Map;
      received.add(body);
      final last = ((body['messages'] as List).last as Map)['content'] as String;
      final reply = switch (last) {
        'play malang' => {
            'reply': 'Playing Malang, Sir.',
            'actions': [
              {'type': 'play_youtube', 'url': 'https://www.youtube.com/watch?v=KBIq11mNB0I', 'videos': []}
            ],
          },
        'bad link' => {
            'reply': 'Opening it.',
            'actions': [
              {'type': 'open_url', 'url': 'javascript:alert(1)'}
            ],
          },
        'fail' => null,
        _ => {'reply': 'नमस्ते, Sir.', 'actions': []},
      };
      req.response.statusCode = reply == null ? 502 : 200;
      req.response.headers.contentType = ContentType.json;
      req.response.write(jsonEncode(reply ?? {'error': 'Gemini error: busy'}));
      await req.response.close();
    });
  });
  tearDown(() => server.close(force: true));

  JarvisController make(QuickBridge b) {
    final c = JarvisController(bridge: b, defaultServerUrl: 'https://10.0.2.2:9', quickUrl: 'http://127.0.0.1:${server.port}');
    c.api = JarvisApi(baseUrl: c.defaultServerUrl);
    return c;
  }

  test('quick mode signs in without an account and plays videos in the YouTube app', () async {
    final b = QuickBridge();
    final c = make(b);
    expect(c.signedIn, isFalse);
    await c.startQuickMode();
    expect(c.signedIn, isTrue);
    expect(c.quickMode, isTrue);

    await c.send('play malang');
    expect(c.messages.map((m) => '${m.role}:${m.content}'), ['user:play malang', 'assistant:Playing Malang, Sir.']);
    expect(b.opened, ['https://www.youtube.com/watch?v=KBIq11mNB0I']);
    expect(b.spoken, ['en:Playing Malang, Sir.']);
    expect(c.state, AssistantState.idle);

    // the conversation so far is sent along; Hindi replies are spoken in Hindi
    await c.send('hello');
    expect((received.last['messages'] as List).length, 3);
    expect(b.spoken.last, startsWith('hi:'));
  });

  test('quick mode never opens non-http links and reports server errors', () async {
    final b = QuickBridge();
    final c = make(b);
    await c.startQuickMode();
    await c.send('bad link');
    expect(b.opened, isEmpty);
    await c.send('fail');
    expect(c.state, AssistantState.error);
    expect(c.lastError, contains('busy'));
    expect(c.messages.last.role, 'user'); // no empty JARVIS bubble left behind
  });
}
