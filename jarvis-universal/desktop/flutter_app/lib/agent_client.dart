import 'dart:async';
import 'dart:convert';
import 'dart:io';

import 'package:http/http.dart' as http;
import 'package:jarvis_core/jarvis_core.dart';

/// Talks to the local Python agent (desktop_agent/python_agent) over 127.0.0.1.
///
/// Security: the agent listens on loopback only and requires a random bearer token that it writes to
/// a per-user file (%APPDATA%\JARVIS\agent.json on Windows, ~/.config/jarvis/agent.json elsewhere).
/// Only processes running as the same OS user can read that file.
class AgentClient {
  final http.Client _http = http.Client();
  String? _token;
  int _port = 8765;
  DateTime _lastRead = DateTime(2000);

  static File configFile() {
    if (Platform.isWindows) {
      return File('${Platform.environment['APPDATA']}\\JARVIS\\agent.json');
    }
    final home = Platform.environment['HOME'] ?? '.';
    final xdg = Platform.environment['XDG_CONFIG_HOME'] ?? '$home/.config';
    return File('$xdg/jarvis/agent.json');
  }

  Future<bool> _loadConfig() async {
    if (_token != null && DateTime.now().difference(_lastRead).inSeconds < 30) return true;
    final f = configFile();
    if (!await f.exists()) return false;
    try {
      final j = jsonDecode(await f.readAsString()) as Map<String, dynamic>;
      _token = j['token'] as String?;
      _port = (j['port'] as num?)?.toInt() ?? 8765;
      _lastRead = DateTime.now();
      return _token != null;
    } catch (_) {
      return false;
    }
  }

  Uri _u(String path) => Uri.parse('http://127.0.0.1:$_port$path');
  Map<String, String> get _h => {'Authorization': 'Bearer $_token', 'Content-Type': 'application/json'};

  Future<Map<String, dynamic>?> health() async {
    if (!await _loadConfig()) return null;
    try {
      final r = await _http.get(_u('/health'), headers: _h).timeout(const Duration(seconds: 2));
      if (r.statusCode == 401) _token = null; // token rotated: re-read next time
      return r.statusCode == 200 ? jsonDecode(r.body) as Map<String, dynamic> : null;
    } catch (_) {
      return null;
    }
  }

  Future<Map<String, dynamic>> post(String path, [Map<String, dynamic>? body, Duration timeout = const Duration(seconds: 60)]) async {
    if (!await _loadConfig()) throw ApiException(503, 'JARVIS desktop agent is not running. Start it with run_desktop.bat.');
    final r = await _http.post(_u(path), headers: _h, body: jsonEncode(body ?? {})).timeout(timeout);
    final d = r.body.isEmpty ? <String, dynamic>{} : jsonDecode(utf8.decode(r.bodyBytes)) as Map<String, dynamic>;
    if (r.statusCode >= 400) throw ApiException(r.statusCode, d['detail']?.toString() ?? 'Agent error ${r.statusCode}');
    return d;
  }

  Future<Map<String, dynamic>> get(String path) async {
    if (!await _loadConfig()) throw ApiException(503, 'Agent not running.');
    final r = await _http.get(_u(path), headers: _h).timeout(const Duration(seconds: 10));
    if (r.statusCode >= 400) throw ApiException(r.statusCode, 'Agent error ${r.statusCode}');
    return jsonDecode(utf8.decode(r.bodyBytes)) as Map<String, dynamic>;
  }

  Stream<ChatEvent> chat(String text, {String? conversationId}) async* {
    if (!await _loadConfig()) throw ApiException(503, 'Agent not running.');
    final req = http.Request('POST', _u('/chat'))
      ..headers.addAll(_h)
      ..body = jsonEncode({'text': text, 'conversation_id': ?conversationId});
    final resp = await _http.send(req);
    if (resp.statusCode >= 400) throw ApiException(resp.statusCode, 'Agent error ${resp.statusCode}');
    await for (final line in resp.stream.transform(utf8.decoder).transform(const LineSplitter())) {
      if (line.startsWith('data:')) {
        final d = jsonDecode(line.substring(5).trim()) as Map<String, dynamic>;
        yield ChatEvent(d['type'] as String, d);
      }
    }
  }
}

class AgentBrain implements LocalBrain {
  final AgentClient agent;
  AgentBrain(this.agent);

  @override
  Future<bool> available() async => (await agent.health())?['brain_ready'] == true;

  @override
  Stream<ChatEvent> chat(String text, {String? conversationId}) => agent.chat(text, conversationId: conversationId);
}
