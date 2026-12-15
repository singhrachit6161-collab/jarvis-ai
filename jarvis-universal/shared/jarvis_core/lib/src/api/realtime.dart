import 'dart:async';
import 'dart:convert';
import 'dart:math';

import 'package:web_socket_channel/web_socket_channel.dart';

/// Real-time connection to the backend hub with automatic reconnect and heartbeat.
/// The token is sent in the first message (never in the URL).
class Realtime {
  final String Function() baseUrl;
  final Future<String> Function() token; // access token (apps) or device token (agents)
  final String? Function() deviceId;
  final _events = StreamController<Map<String, dynamic>>.broadcast();
  final _connected = StreamController<bool>.broadcast();

  WebSocketChannel? _ch;
  StreamSubscription? _sub;
  Timer? _ping;
  Timer? _retry;
  int _attempt = 0;
  bool _wanted = false;
  bool isConnected = false;

  Realtime({required this.baseUrl, required this.token, required this.deviceId});

  Stream<Map<String, dynamic>> get events => _events.stream;
  Stream<bool> get connection => _connected.stream;

  Uri _wsUri() {
    final u = Uri.parse(baseUrl());
    final path = u.path.endsWith('/') ? u.path.substring(0, u.path.length - 1) : u.path;
    return u.replace(scheme: u.scheme == 'https' ? 'wss' : 'ws', path: '$path/v1/ws');
  }

  Future<void> connect() async {
    _wanted = true;
    _retry?.cancel();
    await _sub?.cancel();
    try {
      final ch = WebSocketChannel.connect(_wsUri());
      await ch.ready.timeout(const Duration(seconds: 10));
      _ch = ch;
      ch.sink.add(jsonEncode({'type': 'auth', 'token': await token(), 'device_id': ?deviceId()}));
      _sub = ch.stream.listen((raw) {
        final ev = jsonDecode(raw as String) as Map<String, dynamic>;
        if (ev['type'] == 'ready') {
          _attempt = 0;
          _setConnected(true);
        }
        if (ev['type'] == 'revoked') _wanted = false;
        _events.add(ev);
      }, onDone: _onClosed, onError: (_) => _onClosed(), cancelOnError: true);
      _ping?.cancel();
      _ping = Timer.periodic(const Duration(seconds: 25), (_) => send({'type': 'ping'}));
    } catch (_) {
      _onClosed();
    }
  }

  void _setConnected(bool v) {
    if (isConnected == v) return;
    isConnected = v;
    _connected.add(v);
  }

  void _onClosed() {
    _ping?.cancel();
    _setConnected(false);
    if (!_wanted) return;
    final delay = Duration(milliseconds: min(30000, 1000 * pow(2, _attempt).toInt()) + Random().nextInt(500));
    _attempt++;
    _retry = Timer(delay, connect);
  }

  void send(Map<String, dynamic> msg) {
    try {
      _ch?.sink.add(jsonEncode(msg));
    } catch (_) {}
  }

  void reportStatus(Map<String, dynamic> status) => send({'type': 'status', 'status': status});

  Future<void> disconnect() async {
    _wanted = false;
    _retry?.cancel();
    _ping?.cancel();
    await _sub?.cancel();
    await _ch?.sink.close();
    _setConnected(false);
  }

  Future<void> dispose() async {
    await disconnect();
    await _events.close();
    await _connected.close();
  }
}
