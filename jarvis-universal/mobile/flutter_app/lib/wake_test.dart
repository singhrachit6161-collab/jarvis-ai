import 'dart:async';

import 'package:flutter/material.dart';
import 'package:jarvis_core/jarvis_core.dart';

import 'native_bridge.dart';

/// "Test Hey JARVIS": shows whether the microphone hears you and how strongly the wake word is
/// recognised, and lets you choose the sensitivity. While open, a detection is only counted.
Future<void> showWakeTest(BuildContext context, {required Future<void> Function(double) onSensitivity}) async {
  await NativeBridge.wakeWordTest(true);
  if (!context.mounted) return;
  await showDialog<void>(context: context, builder: (_) => _WakeTest(onSensitivity: onSensitivity));
  await NativeBridge.wakeWordTest(false);
}

const sensitivities = {'Normal': 0.5, 'High': 0.35, 'Very high': 0.2};

class _WakeTest extends StatefulWidget {
  final Future<void> Function(double) onSensitivity;
  const _WakeTest({required this.onSensitivity});
  @override
  State<_WakeTest> createState() => _WakeTestState();
}

class _WakeTestState extends State<_WakeTest> {
  Map<String, dynamic> s = const {};
  Timer? _t;
  double _best = 0;
  int? _startDetections;

  @override
  void initState() {
    super.initState();
    _t = Timer.periodic(const Duration(milliseconds: 150), (_) async {
      final v = await NativeBridge.wakeWordStats();
      if (!mounted) return;
      setState(() {
        s = v;
        _startDetections ??= (v['detections'] as int?) ?? 0;
        final score = (v['score'] as num?)?.toDouble() ?? 0;
        _best = score > _best ? score : _best * 0.985; // slowly fading "best recent score"
      });
    });
  }

  @override
  void dispose() {
    _t?.cancel();
    super.dispose();
  }

  Widget _bar(String label, double v, {double? mark, Color color = JColors.cyan}) => Padding(
        padding: const EdgeInsets.symmetric(vertical: 6),
        child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          Text(label, style: const TextStyle(color: JColors.dim, fontSize: 12.5)),
          const SizedBox(height: 4),
          LayoutBuilder(builder: (_, box) {
            return Stack(children: [
              ClipRRect(
                borderRadius: BorderRadius.circular(6),
                child: LinearProgressIndicator(value: v.clamp(0, 1), minHeight: 12, color: color, backgroundColor: Colors.white10),
              ),
              if (mark != null)
                Positioned(left: (box.maxWidth * mark).clamp(0, box.maxWidth - 2), top: 0, bottom: 0, child: Container(width: 2, color: JColors.amber)),
            ]);
          }),
        ]),
      );

  @override
  Widget build(BuildContext context) {
    final running = s['running'] == true;
    final listening = s['listening'] == true;
    final threshold = (s['threshold'] as num?)?.toDouble() ?? 0.35;
    final heard = ((s['detections'] as int?) ?? 0) - (_startDetections ?? 0);
    final level = (s['level'] as num?)?.toDouble() ?? 0;
    final current = sensitivities.entries.firstWhere((e) => (e.value - threshold).abs() < 0.01,
        orElse: () => const MapEntry('Custom', 0)).key;
    final String status;
    if (!running) {
      status = 'Hey JARVIS is not running. ${s['error'] ?? 'Turn it on first.'}';
    } else if (!listening) {
      status = 'Waiting for the microphone… (another app may be using it)';
    } else if (heard > 0) {
      status = 'Heard "Hey JARVIS" $heard time${heard == 1 ? '' : 's'}. It works!';
    } else {
      status = 'Say "Hey JARVIS" (not "Hello Jarvis"), like you would to Alexa.';
    }
    return AlertDialog(
      title: const Text('Test Hey JARVIS'),
      content: SizedBox(
        width: 360,
        child: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.start, children: [
          Text(status, style: TextStyle(color: heard > 0 ? JColors.ok : running ? Colors.white : JColors.danger)),
          const SizedBox(height: 10),
          _bar(level < 0.01 && listening ? 'Microphone: silent (speak, or check the mic is not blocked)' : 'Microphone', level),
          _bar('"Hey JARVIS" recognised (wakes above the yellow line)', _best, mark: threshold,
              color: _best >= threshold ? JColors.ok : JColors.cyan),
          const SizedBox(height: 10),
          const Text('Sensitivity', style: TextStyle(color: JColors.dim, fontSize: 12.5)),
          const SizedBox(height: 6),
          Wrap(spacing: 8, children: [
            for (final e in sensitivities.entries)
              ChoiceChip(
                label: Text(e.key),
                selected: current == e.key,
                onSelected: (_) async {
                  await widget.onSensitivity(e.value);
                },
              ),
          ]),
          const SizedBox(height: 6),
          const Text('Higher wakes more easily, but also wakes by mistake more often (TV, other people).',
              style: TextStyle(color: JColors.dim, fontSize: 12)),
        ]),
      ),
      actions: [TextButton(onPressed: () => Navigator.pop(context), child: const Text('Done'))],
    );
  }
}
