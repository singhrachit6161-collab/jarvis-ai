import 'dart:convert';
import 'dart:io';

import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:path_provider/path_provider.dart';

import '../api/models.dart';

/// Tokens go to the OS secure store (Keychain, Android Keystore, Windows Credential Manager / DPAPI).
/// Non-secret settings and the offline cache go to a JSON file in the app's support folder.
class SecureStore {
  static const _s = FlutterSecureStorage();

  Future<Session?> session() async {
    final raw = await _s.read(key: 'session');
    if (raw == null) return null;
    try {
      return Session.fromJson(jsonDecode(raw) as Map<String, dynamic>);
    } catch (_) {
      return null;
    }
  }

  Future<void> saveSession(Session? s) =>
      s == null ? _s.delete(key: 'session') : _s.write(key: 'session', value: jsonEncode(s.toJson()));

  Future<String?> deviceToken() => _s.read(key: 'device_token');
  Future<void> saveDeviceToken(String? t) => t == null ? _s.delete(key: 'device_token') : _s.write(key: 'device_token', value: t);

  Future<void> clear() => _s.deleteAll();
}

class LocalPrefs {
  File? _file;
  Map<String, dynamic> _data = {};

  Future<void> load() async {
    final dir = await getApplicationSupportDirectory();
    await dir.create(recursive: true);
    _file = File('${dir.path}${Platform.pathSeparator}jarvis_local.json');
    if (await _file!.exists()) {
      try {
        _data = jsonDecode(await _file!.readAsString()) as Map<String, dynamic>;
      } catch (_) {
        _data = {};
      }
    }
  }

  T? get<T>(String key) => _data[key] as T?;

  Future<void> set(String key, Object? value) async {
    if (value == null) {
      _data.remove(key);
    } else {
      _data[key] = value;
    }
    await _file?.writeAsString(jsonEncode(_data));
  }
}

/// Offline cache: last known conversations, messages and memories, so the app opens instantly
/// and stays readable without a connection.
class OfflineCache {
  Directory? _dir;

  Future<void> init() async {
    final base = await getApplicationSupportDirectory();
    _dir = Directory('${base.path}${Platform.pathSeparator}cache');
    await _dir!.create(recursive: true);
  }

  File _f(String name) => File('${_dir!.path}${Platform.pathSeparator}$name.json');

  Future<void> put(String name, Object value) async {
    if (_dir == null) return;
    await _f(name).writeAsString(jsonEncode(value));
  }

  Future<dynamic> get(String name) async {
    if (_dir == null) return null;
    final f = _f(name);
    if (!await f.exists()) return null;
    try {
      return jsonDecode(await f.readAsString());
    } catch (_) {
      return null;
    }
  }

  Future<void> clear() async {
    if (_dir != null && await _dir!.exists()) await _dir!.delete(recursive: true);
    await init();
  }
}
