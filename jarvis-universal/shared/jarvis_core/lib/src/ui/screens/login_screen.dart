import 'package:flutter/material.dart';

import '../../api/models.dart';
import '../../state/controller.dart';
import '../theme.dart';
import '../widgets/core_orb.dart';
import '../widgets/glass.dart';

class LoginScreen extends StatefulWidget {
  final JarvisController c;
  const LoginScreen({super.key, required this.c});

  @override
  State<LoginScreen> createState() => _LoginScreenState();
}

class _LoginScreenState extends State<LoginScreen> {
  final _email = TextEditingController();
  final _password = TextEditingController();
  final _name = TextEditingController();
  late final _server = TextEditingController(text: widget.c.serverUrl);
  bool _create = false, _busy = false, _showServer = false;
  String? _error, _info;

  Future<void> _submit() async {
    setState(() {
      _busy = true;
      _error = null;
      _info = null;
    });
    try {
      if (_server.text.trim() != widget.c.serverUrl) await widget.c.setServerUrl(_server.text);
      await widget.c.signIn(_email.text.trim(), _password.text,
          create: _create, name: _name.text.trim().isEmpty ? null : _name.text.trim());
    } on ApiException catch (e) {
      setState(() => e.status == 202 ? _info = e.message : _error = e.message);
    } catch (e) {
      setState(() => _error = 'Cannot reach the JARVIS server at ${widget.c.serverUrl}. Check the address and that it is running.');
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final t = Theme.of(context).textTheme;
    return Scaffold(
      body: JarvisBackground(
        child: SafeArea(
          child: Center(
            child: SingleChildScrollView(
              padding: const EdgeInsets.all(24),
              child: ConstrainedBox(
                constraints: const BoxConstraints(maxWidth: 420),
                child: AutofillGroup(
                  child: Column(mainAxisSize: MainAxisSize.min, children: [
                    const CoreOrb(state: AssistantState.idle, size: 170),
                    const SizedBox(height: 12),
                    Text('J.A.R.V.I.S', style: t.titleLarge?.copyWith(fontSize: 28, letterSpacing: 8, color: JColors.cyan)),
                    Text('Your assistant on every device', style: t.bodyMedium?.copyWith(color: JColors.dim)),
                    const SizedBox(height: 24),
                    GlassPanel(
                      padding: const EdgeInsets.all(20),
                      child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
                        if (_create) ...[
                          TextField(controller: _name, decoration: const InputDecoration(labelText: 'What should I call you?')),
                          const SizedBox(height: 12),
                        ],
                        TextField(
                          controller: _email,
                          keyboardType: TextInputType.emailAddress,
                          autofillHints: const [AutofillHints.email],
                          decoration: const InputDecoration(labelText: 'Email'),
                        ),
                        const SizedBox(height: 12),
                        TextField(
                          controller: _password,
                          obscureText: true,
                          autofillHints: [_create ? AutofillHints.newPassword : AutofillHints.password],
                          decoration: InputDecoration(labelText: 'Password', helperText: _create ? '8+ characters, mix letters and numbers' : null),
                          onSubmitted: (_) => _submit(),
                        ),
                        if (_showServer) ...[
                          const SizedBox(height: 12),
                          TextField(
                              controller: _server,
                              keyboardType: TextInputType.url,
                              decoration: const InputDecoration(labelText: 'JARVIS server address', hintText: 'https://jarvis.example.com')),
                        ],
                        if (_error != null) ...[
                          const SizedBox(height: 12),
                          Text(_error!, style: const TextStyle(color: JColors.danger)),
                        ],
                        if (_info != null) ...[
                          const SizedBox(height: 12),
                          Text(_info!, style: const TextStyle(color: JColors.ok)),
                        ],
                        const SizedBox(height: 18),
                        FilledButton(
                          onPressed: _busy ? null : _submit,
                          child: _busy
                              ? const SizedBox.square(dimension: 18, child: CircularProgressIndicator(strokeWidth: 2))
                              : Text(_create ? 'CREATE ACCOUNT' : 'SIGN IN'),
                        ),
                        const SizedBox(height: 6),
                        Row(mainAxisAlignment: MainAxisAlignment.spaceBetween, children: [
                          TextButton(
                            onPressed: () => setState(() => _create = !_create),
                            child: Text(_create ? 'I have an account' : 'Create an account'),
                          ),
                          TextButton(onPressed: () => setState(() => _showServer = !_showServer), child: const Text('Server')),
                        ]),
                      ]),
                    ),
                    const SizedBox(height: 14),
                    OutlinedButton.icon(
                      onPressed: _busy ? null : () => widget.c.startQuickMode(),
                      icon: const Icon(Icons.bolt_rounded),
                      label: const Text('START WITHOUT AN ACCOUNT'),
                    ),
                    Padding(
                      padding: const EdgeInsets.only(top: 6),
                      child: Text(
                        'Talk to JARVIS right away. Sign in to your own JARVIS server later for memory and control of your other devices.',
                        textAlign: TextAlign.center,
                        style: t.bodySmall?.copyWith(color: JColors.dim),
                      ),
                    ),
                    if (widget.c.lastError != null) ...[
                      const SizedBox(height: 12),
                      Text(widget.c.lastError!, style: const TextStyle(color: JColors.amber), textAlign: TextAlign.center),
                    ],
                  ]),
                ),
              ),
            ),
          ),
        ),
      ),
    );
  }
}
