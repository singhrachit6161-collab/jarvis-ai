import 'dart:io';

import 'package:battery_plus/battery_plus.dart';
import 'package:flutter_local_notifications/flutter_local_notifications.dart';
import 'package:jarvis_core/jarvis_core.dart';
import 'package:url_launcher/url_launcher.dart';

/// Android / iOS bridge. Phone actions use only official, permission-based mechanisms:
/// opening links via the OS, local notifications. Nothing runs shell commands.
class MobileBridge extends PlatformBridge {
  final _notifications = FlutterLocalNotificationsPlugin();
  final _battery = Battery();
  int _nid = 0;

  Future<void> init() async {
    await _notifications.initialize(
      settings: const InitializationSettings(
        android: AndroidInitializationSettings('@mipmap/ic_launcher'),
        iOS: DarwinInitializationSettings(),
      ),
    );
    if (Platform.isAndroid) {
      await _notifications
          .resolvePlatformSpecificImplementation<AndroidFlutterLocalNotificationsPlugin>()
          ?.requestNotificationsPermission();
    }
  }

  @override
  String get platform => Platform.isIOS ? 'ios' : 'android';

  @override
  String get defaultDeviceName => Platform.isIOS ? 'iPhone' : 'Android phone';

  @override
  List<String> get capabilities => const ['notify', 'open_url'];

  @override
  Future<CommandResult> runCommand(JarvisTask task, Future<bool> Function(String question) confirm) async {
    switch (task.action) {
      case 'notify':
        await notify(task.args['title']?.toString() ?? 'JARVIS', task.args['body']?.toString() ?? '');
        return CommandResult.done('Notification shown.');
      case 'open_url':
        final uri = Uri.tryParse(task.args['url']?.toString() ?? '');
        if (uri == null || !(uri.scheme == 'https' || uri.scheme == 'http')) {
          return CommandResult.rejected('Only http(s) links can be opened.');
        }
        if (!await confirm('Open ${uri.host} on this phone?')) return CommandResult.rejected('You declined on the phone.');
        final ok = await launchUrl(uri, mode: LaunchMode.externalApplication);
        return ok ? CommandResult.done('Opened ${uri.host}.') : CommandResult.failed('Could not open the link.');
    }
    return CommandResult.rejected('Unsupported action ${task.action}.');
  }

  @override
  Future<void> notify(String title, String body) => _notifications.show(
        id: _nid++,
        title: title,
        body: body,
        notificationDetails: const NotificationDetails(
          android: AndroidNotificationDetails('jarvis', 'JARVIS', channelDescription: 'Messages and task results from JARVIS',
              importance: Importance.high, priority: Priority.high),
          iOS: DarwinNotificationDetails(),
        ),
      );

  @override
  Future<Map<String, dynamic>> status() async {
    try {
      final level = await _battery.batteryLevel;
      final st = await _battery.batteryState;
      return {'battery': level, 'charging': st == BatteryState.charging || st == BatteryState.full};
    } catch (_) {
      return {};
    }
  }
}
