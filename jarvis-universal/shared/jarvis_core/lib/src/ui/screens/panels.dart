import 'dart:convert';
import 'dart:io';

import 'package:flutter/material.dart';
import 'package:path_provider/path_provider.dart';

import '../../api/models.dart';
import '../../state/controller.dart';
import '../theme.dart';
import '../widgets/glass.dart';

String ago(DateTime t) {
  final d = DateTime.now().difference(t);
  if (d.inMinutes < 1) return 'just now';
  if (d.inHours < 1) return '${d.inMinutes}m ago';
  if (d.inDays < 1) return '${d.inHours}h ago';
  return '${d.inDays}d ago';
}

void toast(BuildContext context, String msg) =>
    ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(msg), behavior: SnackBarBehavior.floating));

Future<bool> confirmDialog(BuildContext context, String title, String body, {String ok = 'Confirm', bool danger = false}) async =>
    await showDialog<bool>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: Text(title, style: Theme.of(ctx).textTheme.titleMedium),
        content: Text(body),
        actions: [
          TextButton(onPressed: () => Navigator.pop(ctx, false), child: const Text('Cancel')),
          FilledButton(
            style: danger ? FilledButton.styleFrom(backgroundColor: JColors.danger, foregroundColor: Colors.white) : null,
            onPressed: () => Navigator.pop(ctx, true),
            child: Text(ok),
          ),
        ],
      ),
    ) ??
    false;

// ---------------------------------------------------------------- conversations
class ConversationList extends StatelessWidget {
  final JarvisController c;
  final VoidCallback? onPicked;
  const ConversationList({super.key, required this.c, this.onPicked});

  @override
  Widget build(BuildContext context) => Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        JLabel('Conversations',
            trailing: IconButton(
                tooltip: 'New conversation',
                visualDensity: VisualDensity.compact,
                onPressed: () {
                  c.newConversation();
                  onPicked?.call();
                },
                icon: const Icon(Icons.add_comment_outlined, color: JColors.cyan, size: 20))),
        Expanded(
          child: c.conversations.isEmpty
              ? const Center(child: Text('No conversations yet', style: TextStyle(color: JColors.dim)))
              : ListView(children: [
                  for (final cv in c.conversations)
                    ListTile(
                      dense: true,
                      selected: cv.id == c.conversationId,
                      selectedTileColor: const Color(0x1A21E6FF),
                      shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(10)),
                      title: Text(cv.title, maxLines: 1, overflow: TextOverflow.ellipsis, style: const TextStyle(fontSize: 15)),
                      subtitle: Text(ago(cv.updatedAt), style: const TextStyle(color: JColors.dim, fontSize: 12)),
                      onTap: () {
                        c.openConversation(cv.id);
                        onPicked?.call();
                      },
                      trailing: IconButton(
                        iconSize: 18,
                        tooltip: 'Delete',
                        icon: const Icon(Icons.delete_outline, color: JColors.dim),
                        onPressed: () async {
                          if (await confirmDialog(context, 'Delete conversation?', '"${cv.title}" will be removed from all devices.',
                              ok: 'Delete', danger: true)) {
                            await c.api.deleteConversation(cv.id);
                            if (cv.id == c.conversationId) c.newConversation();
                            await c.refreshAll();
                          }
                        },
                      ),
                    ),
                ]),
        ),
      ]);
}

// ---------------------------------------------------------------- memory
class MemoryPanel extends StatefulWidget {
  final JarvisController c;
  const MemoryPanel({super.key, required this.c});
  @override
  State<MemoryPanel> createState() => _MemoryPanelState();
}

class _MemoryPanelState extends State<MemoryPanel> {
  final _add = TextEditingController();
  final _search = TextEditingController();

  @override
  Widget build(BuildContext context) {
    final c = widget.c;
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      const JLabel('Long-term memory'),
      TextField(
        controller: _search,
        decoration: const InputDecoration(hintText: 'Search memories', prefixIcon: Icon(Icons.search, color: JColors.dim), isDense: true),
        onChanged: (q) => c.loadMemories(q),
      ),
      const SizedBox(height: 8),
      Row(children: [
        Expanded(
          child: TextField(
            controller: _add,
            decoration: const InputDecoration(hintText: 'Add something to remember', isDense: true),
            onSubmitted: (_) => _save(),
          ),
        ),
        IconButton(onPressed: _save, icon: const Icon(Icons.add_circle, color: JColors.cyan)),
      ]),
      const SizedBox(height: 6),
      const Text('Passwords, PINs and keys are never stored.', style: TextStyle(color: JColors.dim, fontSize: 12)),
      const SizedBox(height: 8),
      Expanded(
        child: c.memories.isEmpty
            ? const Center(child: Text('Nothing remembered yet', style: TextStyle(color: JColors.dim)))
            : ListView(children: [
                for (final m in c.memories)
                  Card(
                    color: const Color(0x0FFFFFFF),
                    margin: const EdgeInsets.symmetric(vertical: 4),
                    child: ListTile(
                      dense: true,
                      title: Text(m.content, style: const TextStyle(fontSize: 15)),
                      subtitle: Text('${m.kind} · ${ago(m.createdAt)}', style: const TextStyle(color: JColors.dim, fontSize: 12)),
                      trailing: IconButton(
                        tooltip: 'Forget',
                        icon: const Icon(Icons.delete_outline, color: JColors.dim, size: 20),
                        onPressed: () => c.deleteMemory(m.id),
                      ),
                    ),
                  ),
              ]),
      ),
      TextButton.icon(
        onPressed: () async {
          if (await confirmDialog(context, 'Clear all memory?', 'JARVIS will forget everything it saved about you, on all devices.',
              ok: 'Clear', danger: true)) {
            await c.api.clearMemories();
            await c.loadMemories();
          }
        },
        icon: const Icon(Icons.delete_sweep_outlined, color: JColors.danger),
        label: const Text('Clear all memory', style: TextStyle(color: JColors.danger)),
      ),
    ]);
  }

  Future<void> _save() async {
    final t = _add.text.trim();
    if (t.isEmpty) return;
    try {
      await widget.c.addMemory(t);
      _add.clear();
    } on ApiException catch (e) {
      if (mounted) toast(context, e.message);
    }
  }
}

// ---------------------------------------------------------------- devices & tasks
class DevicesPanel extends StatelessWidget {
  final JarvisController c;
  const DevicesPanel({super.key, required this.c});

  IconData _icon(Device d) => switch (d.platform) {
        'android' || 'ios' => Icons.smartphone_rounded,
        _ => d.kind == 'agent' ? Icons.memory_rounded : Icons.laptop_windows_rounded,
      };

  @override
  Widget build(BuildContext context) {
    final cmds = c.tasks.where((t) => t.kind == 'command').take(6).toList();
    final todos = c.tasks.where((t) => t.kind == 'todo').toList();
    return ListView(children: [
      JLabel('Devices',
          trailing: IconButton(
              visualDensity: VisualDensity.compact,
              onPressed: c.loadDevices,
              tooltip: 'Refresh',
              icon: const Icon(Icons.refresh, size: 18, color: JColors.cyan))),
      for (final d in c.devices)
        Card(
          color: const Color(0x0FFFFFFF),
          margin: const EdgeInsets.symmetric(vertical: 4),
          child: ListTile(
            leading: Stack(children: [
              Icon(_icon(d), color: d.online ? JColors.cyan : JColors.dim),
              Positioned(
                right: 0,
                bottom: 0,
                child: Container(
                    width: 8, height: 8, decoration: BoxDecoration(shape: BoxShape.circle, color: d.online ? JColors.ok : JColors.dim)),
              ),
            ]),
            title: Text(d.thisDevice ? '${d.name} (this device)' : d.name),
            subtitle: Text(
              [
                d.online ? 'online' : 'offline${d.lastSeen != null ? ' · seen ${ago(d.lastSeen!)}' : ''}',
                if (d.status['battery'] != null) 'battery ${d.status['battery']}%',
                if (d.status['cpu'] != null) 'cpu ${d.status['cpu']}%',
                if (d.status['ram'] != null) 'ram ${d.status['ram']}%',
              ].join(' · '),
              style: const TextStyle(color: JColors.dim, fontSize: 12.5),
            ),
            trailing: PopupMenuButton<String>(
              icon: const Icon(Icons.more_vert, color: JColors.dim),
              onSelected: (v) async {
                if (v == 'send') {
                  await showDialog(context: context, builder: (_) => _CommandDialog(c: c, device: d));
                } else if (v == 'notify') {
                  await showDialog(context: context, builder: (_) => _CommandDialog(c: c, device: d, notifyOnly: true));
                } else if (v == 'revoke' &&
                    await confirmDialog(context, 'Remove ${d.name}?',
                        'Its access is revoked immediately. It must sign in again to reconnect.',
                        ok: 'Remove', danger: true)) {
                  await c.revokeDevice(d);
                }
              },
              itemBuilder: (_) => [
                if (!d.thisDevice && d.capabilities.isNotEmpty) const PopupMenuItem(value: 'send', child: Text('Send command')),
                if (!d.thisDevice) const PopupMenuItem(value: 'notify', child: Text('Send a note')),
                const PopupMenuItem(value: 'revoke', child: Text('Remove device', style: TextStyle(color: JColors.danger))),
              ],
            ),
          ),
        ),
      const SizedBox(height: 14),
      if (cmds.isNotEmpty) ...[
        const JLabel('Recent commands'),
        for (final t in cmds)
          ListTile(
            dense: true,
            leading: Icon(_taskIcon(t.status), color: _taskColor(t.status), size: 20),
            title: Text(t.title),
            subtitle: Text('${t.status}${t.result != null ? ' · ${t.result}' : ''}',
                maxLines: 2, overflow: TextOverflow.ellipsis, style: const TextStyle(color: JColors.dim, fontSize: 12)),
          ),
      ],
      const SizedBox(height: 10),
      const JLabel('Tasks'),
      _AddTodo(c: c),
      for (final t in todos)
        CheckboxListTile(
          dense: true,
          value: t.status == 'done',
          onChanged: t.status == 'done'
              ? null
              : (_) async {
                  await c.api.updateTask(t.id, 'done');
                  await c.loadTasks();
                },
          title: Text(t.title,
              style: TextStyle(decoration: t.status == 'done' ? TextDecoration.lineThrough : null, fontSize: 15)),
          subtitle: t.dueAt != null ? Text('due ${t.dueAt}'.split('.').first, style: const TextStyle(fontSize: 12)) : null,
          controlAffinity: ListTileControlAffinity.leading,
        ),
    ]);
  }

  static IconData _taskIcon(String s) => switch (s) {
        'done' => Icons.check_circle,
        'failed' || 'rejected' => Icons.cancel,
        'cancelled' => Icons.block,
        'awaiting_confirmation' => Icons.help,
        _ => Icons.schedule,
      };
  static Color _taskColor(String s) => switch (s) {
        'done' => JColors.ok,
        'failed' || 'rejected' => JColors.danger,
        'awaiting_confirmation' => JColors.amber,
        _ => JColors.dim,
      };
}

class _AddTodo extends StatefulWidget {
  final JarvisController c;
  const _AddTodo({required this.c});
  @override
  State<_AddTodo> createState() => _AddTodoState();
}

class _AddTodoState extends State<_AddTodo> {
  final _t = TextEditingController();
  @override
  Widget build(BuildContext context) => Row(children: [
        Expanded(
            child: TextField(
                controller: _t, decoration: const InputDecoration(hintText: 'Add a task', isDense: true), onSubmitted: (_) => _go())),
        IconButton(onPressed: _go, icon: const Icon(Icons.add_task, color: JColors.cyan)),
      ]);

  Future<void> _go() async {
    if (_t.text.trim().isEmpty) return;
    await widget.c.api.addTask(_t.text.trim());
    _t.clear();
    await widget.c.loadTasks();
  }
}

/// Labels and argument fields for actions devices commonly offer.
const _actionArgs = <String, List<String>>{
  'open_app': ['name'],
  'open_website': ['url'],
  'youtube_search': ['query'],
  'play_youtube': ['query'],
  'google_search_in_browser': ['query'],
  'open_folder': ['folder'],
  'search_files': ['query'],
  'set_volume': ['level'],
  'type_text': ['text'],
  'open_url': ['url'],
  'notify': ['title', 'body'],
  'take_screenshot': [],
  'system_status': [],
  'lock_screen': [],
};

class _CommandDialog extends StatefulWidget {
  final JarvisController c;
  final Device device;
  final bool notifyOnly;
  const _CommandDialog({required this.c, required this.device, this.notifyOnly = false});
  @override
  State<_CommandDialog> createState() => _CommandDialogState();
}

class _CommandDialogState extends State<_CommandDialog> {
  late String _action = widget.notifyOnly ? 'notify' : widget.device.capabilities.first;
  final Map<String, TextEditingController> _f = {};
  bool _busy = false;
  String? _msg;

  TextEditingController _ctl(String k) => _f.putIfAbsent(k, TextEditingController.new);

  @override
  Widget build(BuildContext context) {
    final fields = widget.notifyOnly ? ['title', 'body'] : (_actionArgs[_action] ?? ['value']);
    return AlertDialog(
      title: Text(widget.notifyOnly ? 'Note to ${widget.device.name}' : 'Command ${widget.device.name}',
          style: Theme.of(context).textTheme.titleMedium),
      content: SizedBox(
        width: 380,
        child: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          if (!widget.notifyOnly)
            DropdownButtonFormField<String>(
              initialValue: _action,
              items: [for (final a in widget.device.capabilities) DropdownMenuItem(value: a, child: Text(a.replaceAll('_', ' ')))],
              onChanged: (v) => setState(() => _action = v!),
              decoration: const InputDecoration(labelText: 'Action'),
            ),
          for (final k in fields) ...[
            const SizedBox(height: 10),
            TextField(controller: _ctl(k), decoration: InputDecoration(labelText: k)),
          ],
          if (!widget.device.online) ...[
            const SizedBox(height: 10),
            const Text('This device is offline. Commands only run on online devices.', style: TextStyle(color: JColors.amber)),
          ],
          if (_msg != null) ...[const SizedBox(height: 10), Text(_msg!)],
        ]),
      ),
      actions: [
        TextButton(onPressed: () => Navigator.pop(context), child: const Text('Close')),
        FilledButton(
          onPressed: _busy ? null : _send,
          child: Text(_busy ? 'SENDING…' : 'SEND'),
        ),
      ],
    );
  }

  Future<void> _send() async {
    setState(() => _busy = true);
    try {
      if (widget.notifyOnly) {
        await widget.c.api.addTask(_ctl('title').text.trim().isEmpty ? 'Note' : _ctl('title').text.trim(),
            kind: 'notify', targetDevice: widget.device.id, body: _ctl('body').text.trim());
        setState(() => _msg = 'Sent.');
      } else {
        final args = <String, dynamic>{};
        for (final k in _actionArgs[_action] ?? const <String>[]) {
          final v = _ctl(k).text.trim();
          if (v.isNotEmpty) args[k] = int.tryParse(v) ?? v;
        }
        final t = await widget.c.sendCommand(widget.device, _action, args);
        setState(() => _msg = 'Sent (${t.status}). You\'ll see the result in Recent commands.');
      }
    } on ApiException catch (e) {
      setState(() => _msg = e.message);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }
}

// ---------------------------------------------------------------- settings
class SettingsPanel extends StatefulWidget {
  final JarvisController c;
  final List<Widget> extra; // platform-specific settings (e.g. desktop agent, Android overlay)
  const SettingsPanel({super.key, required this.c, this.extra = const []});
  @override
  State<SettingsPanel> createState() => _SettingsPanelState();
}

class _SettingsPanelState extends State<SettingsPanel> {
  Map<String, dynamic> _prefs = {};
  List<String> _keys = [];
  List<Map<String, dynamic>> _providers = [];
  bool _loading = true;

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    try {
      final r = await Future.wait([widget.c.api.preferences(), widget.c.api.storedKeys(), widget.c.api.providerStatus()]);
      _prefs = r[0] as Map<String, dynamic>;
      _keys = r[1] as List<String>;
      _providers = r[2] as List<Map<String, dynamic>>;
    } catch (_) {}
    if (mounted) setState(() => _loading = false);
  }

  List<String> get _order => ((_prefs['ai.provider_order'] as List?) ?? ['ollama', 'gemini', 'groq', 'openrouter']).cast<String>();

  @override
  Widget build(BuildContext context) {
    final c = widget.c;
    final lang = (c.profile?['profile'] as Map?)?['language'] as String? ?? 'auto';
    return ListView(children: [
      const JLabel('Assistant'),
      SwitchListTile(
          title: const Text('Speak replies'), value: c.voiceReplies, onChanged: (v) => c.setVoiceReplies(v).then((_) => setState(() {}))),
      SwitchListTile(
        title: const Text('Allow automation on this device'),
        subtitle: const Text('When off, commands from other devices are refused here.'),
        value: c.automationEnabled,
        onChanged: (v) => c.setAutomation(v).then((_) => setState(() {})),
      ),
      ListTile(
        title: const Text('Reply language'),
        trailing: DropdownButton<String>(
          value: lang,
          items: const [
            DropdownMenuItem(value: 'auto', child: Text('Match my language')),
            DropdownMenuItem(value: 'en', child: Text('English')),
            DropdownMenuItem(value: 'hi', child: Text('हिंदी')),
          ],
          onChanged: (v) async {
            await c.api.updateProfile(language: v);
            c.profile = await c.api.me();
            setState(() {});
          },
        ),
      ),
      if (c.bridge.localBrain != null)
        SwitchListTile(
          title: const Text('Use local brain (Ollama on this PC)'),
          subtitle: const Text('Answers on this computer; conversations still sync.'),
          value: c.brain == Brain.local,
          onChanged: (v) => c.setBrain(v ? Brain.local : Brain.cloud).then((_) => setState(() {})),
        ),
      ...widget.extra,
      const SizedBox(height: 10),
      const JLabel('AI providers'),
      if (_loading) const LinearProgressIndicator(),
      const Padding(
        padding: EdgeInsets.symmetric(horizontal: 16),
        child: Text('Tried in this order. Cloud providers need a key (stored encrypted on your server, never on this device).',
            style: TextStyle(color: JColors.dim, fontSize: 13)),
      ),
      ReorderableListView(
        shrinkWrap: true,
        physics: const NeverScrollableScrollPhysics(),
        buildDefaultDragHandles: true,
        onReorderItem: (a, b) async {
          final o = [..._order];
          final item = o.removeAt(a);
          o.insert(b, item);
          setState(() => _prefs['ai.provider_order'] = o);
          await c.api.setPreference('ai.provider_order', o);
          await _load();
        },
        children: [
          for (final p in _order)
            ListTile(
              key: ValueKey(p),
              leading: Icon(_statusIcon(p), color: _statusColor(p), size: 20),
              title: Text(const {'ollama': 'Ollama (local)', 'gemini': 'Google Gemini', 'groq': 'Groq', 'openrouter': 'OpenRouter'}[p] ?? p),
              subtitle: Text(_subtitle(p), style: const TextStyle(color: JColors.dim, fontSize: 12)),
              trailing: p == 'ollama'
                  ? null
                  : TextButton(onPressed: () => _editKey(p), child: Text(_keys.contains('${p}_api_key') ? 'Change key' : 'Add key')),
            ),
        ],
      ),
      const SizedBox(height: 10),
      const JLabel('Your data'),
      ListTile(
        leading: const Icon(Icons.download_rounded, color: JColors.cyan),
        title: const Text('Export my data'),
        subtitle: const Text('Conversations, memory, tasks, devices and activity as JSON'),
        onTap: () async {
          final data = await c.api.exportData();
          final dir = await getApplicationDocumentsDirectory();
          final f = File('${dir.path}${Platform.pathSeparator}jarvis-export-${DateTime.now().millisecondsSinceEpoch}.json');
          await f.writeAsString(const JsonEncoder.withIndent('  ').convert(data));
          if (context.mounted) toast(context, 'Saved to ${f.path}');
        },
      ),
      ListTile(
        leading: const Icon(Icons.history_toggle_off, color: JColors.amber),
        title: const Text('Clear conversation history'),
        onTap: () async {
          if (await confirmDialog(context, 'Clear all conversations?', 'This removes every conversation on all devices.',
              ok: 'Clear', danger: true)) {
            await c.api.clearHistory();
            c.newConversation();
            await c.refreshAll();
          }
        },
      ),
      ListTile(
        leading: const Icon(Icons.receipt_long_outlined, color: JColors.cyan),
        title: const Text('Activity log'),
        onTap: () => showDialog(context: context, builder: (_) => _ActivityDialog(c: c)),
      ),
      const SizedBox(height: 10),
      const JLabel('Account'),
      ListTile(
        title: Text(c.quickMode ? 'Quick mode (no account)' : c.api.session?.email ?? ''),
        subtitle: Text(
            c.quickMode
                ? 'Chat and voice through ${Uri.parse(c.quickUrl).host}. Sign in to your own JARVIS server for memory and your other devices.'
                : 'Server: ${c.serverUrl}',
            style: const TextStyle(color: JColors.dim, fontSize: 12)),
        trailing: TextButton(onPressed: () => c.signOut(), child: Text(c.quickMode ? 'Sign in' : 'Sign out')),
      ),
      const SizedBox(height: 20),
    ]);
  }

  Map<String, dynamic>? _st(String p) => _providers.where((x) => x['provider'] == p).firstOrNull;
  String _subtitle(String p) {
    final s = _st(p);
    if (s == null) return p == 'ollama' ? 'Not reachable from the server' : 'No key';
    return '${s['model']} · ${s['ok'] == true ? 'ready' : 'unavailable${(s['detail'] ?? '') != '' ? ' (${s['detail']})' : ''}'}';
  }

  IconData _statusIcon(String p) => _st(p)?['ok'] == true ? Icons.check_circle : Icons.radio_button_unchecked;
  Color _statusColor(String p) => _st(p)?['ok'] == true ? JColors.ok : JColors.dim;

  Future<void> _editKey(String p) async {
    final ctl = TextEditingController();
    final ok = await showDialog<bool>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: Text('$p API key'),
        content: TextField(controller: ctl, obscureText: true, decoration: const InputDecoration(labelText: 'Paste key')),
        actions: [
          if (_keys.contains('${p}_api_key'))
            TextButton(
                onPressed: () async {
                  await widget.c.api.deleteKey('${p}_api_key');
                  if (ctx.mounted) Navigator.pop(ctx, true);
                },
                child: const Text('Remove', style: TextStyle(color: JColors.danger))),
          TextButton(onPressed: () => Navigator.pop(ctx, false), child: const Text('Cancel')),
          FilledButton(
              onPressed: () async {
                if (ctl.text.trim().isEmpty) return;
                await widget.c.api.storeKey('${p}_api_key', ctl.text.trim());
                if (ctx.mounted) Navigator.pop(ctx, true);
              },
              child: const Text('Save')),
        ],
      ),
    );
    if (ok == true) await _load();
  }
}

class _ActivityDialog extends StatelessWidget {
  final JarvisController c;
  const _ActivityDialog({required this.c});
  @override
  Widget build(BuildContext context) => AlertDialog(
        title: Text('Activity log', style: Theme.of(context).textTheme.titleMedium),
        content: SizedBox(
          width: 460,
          height: 420,
          child: FutureBuilder(
            future: c.api.activity(),
            builder: (_, snap) {
              if (!snap.hasData) return const Center(child: CircularProgressIndicator());
              final items = snap.data!;
              return ListView(children: [
                for (final a in items)
                  ListTile(
                    dense: true,
                    leading: Icon(a['ok'] == true ? Icons.check : Icons.close, color: a['ok'] == true ? JColors.ok : JColors.danger, size: 18),
                    title: Text(a['action'] as String),
                    subtitle: Text('${a['created_at']}'.split('.').first.replaceAll('T', ' '),
                        style: const TextStyle(color: JColors.dim, fontSize: 12)),
                  ),
              ]);
            },
          ),
        ),
        actions: [TextButton(onPressed: () => Navigator.pop(context), child: const Text('Close'))],
      );
}
