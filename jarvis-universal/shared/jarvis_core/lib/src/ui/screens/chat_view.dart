import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_markdown_plus/flutter_markdown_plus.dart';

import '../../api/models.dart';
import '../../state/controller.dart';
import '../theme.dart';
import '../widgets/glass.dart';

/// Message list plus the input bar (text, mic, stop).
class ChatView extends StatefulWidget {
  final JarvisController c;
  final bool compact;
  const ChatView({super.key, required this.c, this.compact = false});

  @override
  State<ChatView> createState() => _ChatViewState();
}

class _ChatViewState extends State<ChatView> {
  final _input = TextEditingController();
  final _scroll = ScrollController();
  final _focus = FocusNode();
  int _lastCount = 0;
  int _lastLen = 0;

  void _send() {
    final text = _input.text;
    // Keep the typed text while a reply is still streaming; it can be sent once JARVIS is ready.
    if (text.trim().isEmpty || widget.c.state == AssistantState.thinking) return;
    _input.clear();
    widget.c.send(text);
    _focus.requestFocus();
  }

  void _autoScroll() {
    final msgs = widget.c.messages;
    final len = msgs.isEmpty ? 0 : msgs.last.content.length;
    if (msgs.length != _lastCount || len != _lastLen) {
      _lastCount = msgs.length;
      _lastLen = len;
      WidgetsBinding.instance.addPostFrameCallback((_) {
        if (_scroll.hasClients) {
          _scroll.animateTo(_scroll.position.maxScrollExtent, duration: const Duration(milliseconds: 200), curve: Curves.easeOut);
        }
      });
    }
  }

  @override
  Widget build(BuildContext context) {
    final c = widget.c;
    _autoScroll();
    return Column(children: [
      Expanded(
        child: c.messages.isEmpty
            ? _Empty(c: c)
            : ListView.builder(
                controller: _scroll,
                padding: const EdgeInsets.fromLTRB(12, 8, 12, 8),
                itemCount: c.messages.length,
                itemBuilder: (_, i) => _Bubble(m: c.messages[i], c: c),
              ),
      ),
      if (c.toolFeed.isNotEmpty || c.lastError != null)
        Padding(
          padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 4),
          child: Wrap(spacing: 8, runSpacing: 4, children: [
            for (final t in c.toolFeed) _Chip(t, JColors.amber),
            if (c.lastError != null) _Chip(c.lastError!, JColors.danger),
          ]),
        ),
      Padding(
        padding: EdgeInsets.fromLTRB(10, 6, 10, widget.compact ? 8 : 12),
        child: GlassPanel(
          padding: const EdgeInsets.fromLTRB(6, 4, 6, 4),
          radius: 18,
          child: Row(children: [
            IconButton(
              tooltip: c.state == AssistantState.listening ? 'Listening' : 'Speak (push to talk)',
              onPressed: c.busy ? null : c.listen,
              icon: Icon(Icons.mic_rounded, color: c.state == AssistantState.listening ? JColors.ok : JColors.cyan),
            ),
            Expanded(
              child: CallbackShortcuts(
                bindings: {const SingleActivator(LogicalKeyboardKey.enter): _send},
                child: TextField(
                  controller: _input,
                  focusNode: _focus,
                  minLines: 1,
                  maxLines: 5,
                  textInputAction: TextInputAction.send,
                  onSubmitted: (_) => _send(),
                  decoration: const InputDecoration(
                    hintText: 'Ask JARVIS anything… (English / हिंदी / Hinglish)',
                    border: InputBorder.none,
                    enabledBorder: InputBorder.none,
                    focusedBorder: InputBorder.none,
                    filled: false,
                  ),
                ),
              ),
            ),
            if (c.state == AssistantState.speaking)
              IconButton(tooltip: 'Stop speaking', onPressed: c.stopSpeaking, icon: const Icon(Icons.stop_circle_outlined, color: JColors.amber)),
            IconButton(
              tooltip: 'Send',
              onPressed: c.state == AssistantState.thinking ? null : _send,
              icon: const Icon(Icons.send_rounded, color: JColors.cyan),
            ),
          ]),
        ),
      ),
    ]);
  }
}

class _Chip extends StatelessWidget {
  final String text;
  final Color color;
  const _Chip(this.text, this.color);
  @override
  Widget build(BuildContext context) => Container(
        padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 3),
        decoration: BoxDecoration(borderRadius: BorderRadius.circular(20), border: Border.all(color: color.withValues(alpha: .6))),
        child: Text(text, style: TextStyle(color: color, fontSize: 12.5), maxLines: 2, overflow: TextOverflow.ellipsis),
      );
}

class _Empty extends StatelessWidget {
  final JarvisController c;
  const _Empty({required this.c});
  @override
  Widget build(BuildContext context) {
    const ideas = ['Aaj ka weather batao', 'Open YouTube on my laptop', 'Remember that my sister lives in Pune', 'Write a Python function to reverse a string'];
    return Center(
      child: SingleChildScrollView(
        padding: const EdgeInsets.all(20),
        child: Column(mainAxisSize: MainAxisSize.min, children: [
          Text('Good to see you, ${c.displayName}.', style: Theme.of(context).textTheme.titleMedium?.copyWith(color: JColors.text)),
          const SizedBox(height: 14),
          Wrap(alignment: WrapAlignment.center, spacing: 8, runSpacing: 8, children: [
            for (final i in ideas) ActionChip(label: Text(i), onPressed: () => c.send(i), side: const BorderSide(color: JColors.panelBorder)),
          ]),
        ]),
      ),
    );
  }
}

class _Bubble extends StatelessWidget {
  final ChatMessage m;
  final JarvisController c;
  const _Bubble({required this.m, required this.c});

  @override
  Widget build(BuildContext context) {
    final user = m.isUser;
    final fromOther = m.deviceId != null && m.deviceId != c.deviceId;
    final devName = fromOther ? c.devices.where((d) => d.id == m.deviceId).firstOrNull?.name : null;
    return Align(
      alignment: user ? Alignment.centerRight : Alignment.centerLeft,
      child: ConstrainedBox(
        constraints: BoxConstraints(maxWidth: MediaQuery.sizeOf(context).width * (user ? .8 : .92)),
        child: Container(
          margin: const EdgeInsets.symmetric(vertical: 5),
          padding: const EdgeInsets.fromLTRB(14, 10, 14, 10),
          decoration: BoxDecoration(
            borderRadius: BorderRadius.only(
              topLeft: const Radius.circular(16),
              topRight: const Radius.circular(16),
              bottomLeft: Radius.circular(user ? 16 : 4),
              bottomRight: Radius.circular(user ? 4 : 16),
            ),
            color: user ? const Color(0x2621E6FF) : const Color(0x14FFFFFF),
            border: Border.all(color: user ? const Color(0x5521E6FF) : const Color(0x22FFFFFF)),
          ),
          child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
            if (devName != null && user)
              Text('from $devName', style: const TextStyle(color: JColors.dim, fontSize: 11.5)),
            if (m.content.isEmpty && m.streaming)
              const _Typing()
            else if (user)
              SelectableText(m.content, style: Theme.of(context).textTheme.bodyLarge)
            else
              MarkdownBody(
                data: m.content,
                selectable: true,
                styleSheet: MarkdownStyleSheet.fromTheme(Theme.of(context)).copyWith(
                  p: Theme.of(context).textTheme.bodyLarge,
                  code: const TextStyle(fontFamily: 'monospace', color: JColors.cyan, backgroundColor: Color(0x22000000)),
                  codeblockDecoration: BoxDecoration(
                      color: const Color(0xCC010409),
                      borderRadius: BorderRadius.circular(10),
                      border: Border.all(color: JColors.panelBorder)),
                ),
              ),
            if (!user && !m.streaming && m.content.isNotEmpty)
              Align(
                alignment: Alignment.centerRight,
                child: IconButton(
                  visualDensity: VisualDensity.compact,
                  iconSize: 16,
                  tooltip: 'Copy',
                  onPressed: () => Clipboard.setData(ClipboardData(text: m.content)),
                  icon: const Icon(Icons.copy_rounded, color: JColors.dim),
                ),
              ),
          ]),
        ),
      ),
    );
  }
}

class _Typing extends StatefulWidget {
  const _Typing();
  @override
  State<_Typing> createState() => _TypingState();
}

class _TypingState extends State<_Typing> with SingleTickerProviderStateMixin {
  late final _a = AnimationController(vsync: this, duration: const Duration(milliseconds: 900))..repeat();
  @override
  void dispose() {
    _a.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => AnimatedBuilder(
        animation: _a,
        builder: (_, _) => Row(mainAxisSize: MainAxisSize.min, children: [
          for (var i = 0; i < 3; i++)
            Container(
              margin: const EdgeInsets.symmetric(horizontal: 3, vertical: 6),
              width: 7,
              height: 7,
              decoration: BoxDecoration(
                shape: BoxShape.circle,
                color: JColors.cyan.withValues(alpha: .3 + .7 * (((_a.value * 3 - i) % 3) < 1 ? 1 : 0)),
              ),
            ),
        ]),
      );
}
