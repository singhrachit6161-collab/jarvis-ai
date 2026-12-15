// Data models mirroring the backend API (see shared/api_contracts/openapi.json).

class Session {
  final String accessToken;
  final String refreshToken;
  final DateTime expiresAt;
  final String userId;
  final String? email;

  Session({required this.accessToken, required this.refreshToken, required this.expiresAt, required this.userId, this.email});

  factory Session.fromJson(Map<String, dynamic> j) => Session(
        accessToken: j['access_token'] as String,
        refreshToken: j['refresh_token'] as String,
        expiresAt: j['expires_at'] != null
            ? DateTime.parse(j['expires_at'] as String)
            : DateTime.now().add(Duration(seconds: (j['expires_in'] as num?)?.toInt() ?? 3600)),
        userId: (j['user'] as Map?)?['id'] as String? ?? j['user_id'] as String,
        email: (j['user'] as Map?)?['email'] as String? ?? j['email'] as String?,
      );

  Map<String, dynamic> toJson() => {
        'access_token': accessToken,
        'refresh_token': refreshToken,
        'expires_at': expiresAt.toIso8601String(),
        'user_id': userId,
        'email': email,
      };

  bool get nearExpiry => DateTime.now().isAfter(expiresAt.subtract(const Duration(minutes: 2)));
}

DateTime _dt(dynamic v) => v == null ? DateTime.now() : DateTime.parse(v as String).toLocal();

class Conversation {
  final String id;
  final String title;
  final String? summary;
  final DateTime updatedAt;
  final int messageCount;
  Conversation({required this.id, required this.title, this.summary, required this.updatedAt, this.messageCount = 0});
  factory Conversation.fromJson(Map<String, dynamic> j) => Conversation(
      id: j['id'] as String,
      title: j['title'] as String? ?? 'Conversation',
      summary: j['summary'] as String?,
      updatedAt: _dt(j['updated_at']),
      messageCount: (j['message_count'] as num?)?.toInt() ?? 0);
}

class ChatMessage {
  final int? id;
  final String conversationId;
  final String role; // user | assistant
  String content;
  final String? language;
  final String? deviceId;
  final DateTime createdAt;
  final Map<String, dynamic> meta;
  bool streaming;

  ChatMessage({
    this.id,
    required this.conversationId,
    required this.role,
    required this.content,
    this.language,
    this.deviceId,
    DateTime? createdAt,
    this.meta = const {},
    this.streaming = false,
  }) : createdAt = createdAt ?? DateTime.now();

  factory ChatMessage.fromJson(Map<String, dynamic> j) => ChatMessage(
      id: (j['id'] as num?)?.toInt(),
      conversationId: j['conversation_id'] as String,
      role: j['role'] as String,
      content: j['content'] as String,
      language: j['language'] as String?,
      deviceId: j['device_id'] as String?,
      createdAt: _dt(j['created_at']),
      meta: (j['meta'] as Map?)?.cast<String, dynamic>() ?? const {});

  bool get isUser => role == 'user';
}

class Memory {
  final String id;
  final String kind;
  final String content;
  final DateTime createdAt;
  Memory({required this.id, required this.kind, required this.content, required this.createdAt});
  factory Memory.fromJson(Map<String, dynamic> j) =>
      Memory(id: j['id'] as String, kind: j['kind'] as String? ?? 'fact', content: j['content'] as String, createdAt: _dt(j['created_at']));
}

class Device {
  final String id;
  final String name;
  final String platform;
  final String kind;
  final List<String> capabilities;
  bool online;
  Map<String, dynamic> status;
  final bool thisDevice;
  final DateTime? lastSeen;

  Device({
    required this.id,
    required this.name,
    required this.platform,
    required this.kind,
    required this.capabilities,
    required this.online,
    required this.status,
    this.thisDevice = false,
    this.lastSeen,
  });

  factory Device.fromJson(Map<String, dynamic> j) => Device(
      id: j['id'] as String,
      name: j['name'] as String,
      platform: j['platform'] as String,
      kind: j['kind'] as String? ?? 'app',
      capabilities: ((j['capabilities'] as List?) ?? const []).cast<String>(),
      online: j['online'] as bool? ?? false,
      status: (j['status'] as Map?)?.cast<String, dynamic>() ?? {},
      thisDevice: j['this_device'] as bool? ?? false,
      lastSeen: j['last_seen'] == null ? null : _dt(j['last_seen']));

  bool get isComputer => const ['windows', 'linux', 'macos'].contains(platform);
}

class JarvisTask {
  final String id;
  final String kind; // todo | command | notify
  final String title;
  final Map<String, dynamic> payload;
  final String? sourceDevice;
  final String? targetDevice;
  final String status;
  final String? result;
  final DateTime? dueAt;
  final DateTime createdAt;

  JarvisTask({
    required this.id,
    required this.kind,
    required this.title,
    required this.payload,
    this.sourceDevice,
    this.targetDevice,
    required this.status,
    this.result,
    this.dueAt,
    required this.createdAt,
  });

  factory JarvisTask.fromJson(Map<String, dynamic> j) => JarvisTask(
      id: j['id'] as String,
      kind: j['kind'] as String,
      title: j['title'] as String,
      payload: (j['payload'] as Map?)?.cast<String, dynamic>() ?? {},
      sourceDevice: j['source_device'] as String?,
      targetDevice: j['target_device'] as String?,
      status: j['status'] as String,
      result: j['result'] as String?,
      dueAt: j['due_at'] == null ? null : _dt(j['due_at']),
      createdAt: _dt(j['created_at']));

  String? get action => payload['action'] as String?;
  Map<String, dynamic> get args => (payload['args'] as Map?)?.cast<String, dynamic>() ?? {};
  bool get finished => const ['done', 'failed', 'rejected', 'cancelled'].contains(status);
}

/// One event of a streamed chat reply.
class ChatEvent {
  final String type; // meta | token | tool | fallback | done | error
  final Map<String, dynamic> data;
  ChatEvent(this.type, this.data);
  String get text => data['text'] as String? ?? '';
}

class ApiException implements Exception {
  final int status;
  final String message;
  ApiException(this.status, this.message);
  @override
  String toString() => message;
}
