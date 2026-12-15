import 'dart:math';

import 'package:flutter/material.dart';

import '../../state/controller.dart';
import '../theme.dart';

/// The animated JARVIS core: rotating arc rings, orbiting particles and a circular audio waveform.
/// Colour and motion follow the assistant state; [level] (0..1) drives the waveform (mic or speech level).
class CoreOrb extends StatefulWidget {
  final AssistantState state;
  final double size;
  final double level;
  final VoidCallback? onTap;

  const CoreOrb({super.key, required this.state, this.size = 260, this.level = 0, this.onTap});

  @override
  State<CoreOrb> createState() => _CoreOrbState();
}

class _CoreOrbState extends State<CoreOrb> with TickerProviderStateMixin {
  late final AnimationController _spin = AnimationController(vsync: this, duration: const Duration(seconds: 12))..repeat();
  late final AnimationController _pulse =
      AnimationController(vsync: this, duration: const Duration(milliseconds: 1600))..repeat(reverse: true);
  Color _from = JColors.cyan;
  Color _to = JColors.cyan;
  late final AnimationController _fade = AnimationController(vsync: this, duration: const Duration(milliseconds: 500))..value = 1;

  @override
  void didUpdateWidget(CoreOrb old) {
    super.didUpdateWidget(old);
    if (old.state != widget.state) {
      _from = Color.lerp(_from, _to, _fade.value)!;
      _to = JColors.forState(widget.state);
      _fade.forward(from: 0);
    }
  }

  @override
  void dispose() {
    _spin.dispose();
    _pulse.dispose();
    _fade.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    return Semantics(
      button: widget.onTap != null,
      label: 'JARVIS core, ${widget.state.name}. Tap to talk.',
      child: GestureDetector(
        onTap: widget.onTap,
        child: RepaintBoundary(
          child: SizedBox.square(
            dimension: widget.size,
            child: AnimatedBuilder(
              animation: Listenable.merge([_spin, _pulse, _fade]),
              builder: (_, _) => CustomPaint(
                painter: _OrbPainter(
                  t: _spin.value,
                  pulse: _pulse.value,
                  color: Color.lerp(_from, _to, Curves.easeOut.transform(_fade.value))!,
                  state: widget.state,
                  level: widget.level,
                ),
              ),
            ),
          ),
        ),
      ),
    );
  }
}

class _OrbPainter extends CustomPainter {
  final double t, pulse, level;
  final Color color;
  final AssistantState state;

  _OrbPainter({required this.t, required this.pulse, required this.color, required this.state, required this.level});

  double get _energy => switch (state) {
        AssistantState.idle => .25,
        AssistantState.listening => .55 + level * .6,
        AssistantState.thinking => .7,
        AssistantState.speaking => .6 + level * .5,
        AssistantState.executing => .8,
        AssistantState.error => .4,
      };

  double get _speed => switch (state) {
        AssistantState.thinking => 3.0,
        AssistantState.executing => 2.2,
        AssistantState.listening => 1.4,
        _ => 1.0,
      };

  @override
  void paint(Canvas canvas, Size size) {
    final c = size.center(Offset.zero);
    final r = size.shortestSide / 2;
    final a = t * 2 * pi * _speed;

    // outer glow
    canvas.drawCircle(
        c,
        r * .95,
        Paint()
          ..shader = RadialGradient(colors: [color.withValues(alpha: .22 * _energy), Colors.transparent])
              .createShader(Rect.fromCircle(center: c, radius: r)));

    // rotating segmented rings
    void ring(double radius, double width, double rot, int segments, double gapFrac, double alpha) {
      final p = Paint()
        ..style = PaintingStyle.stroke
        ..strokeWidth = width
        ..strokeCap = StrokeCap.round
        ..color = color.withValues(alpha: alpha);
      final seg = 2 * pi / segments;
      for (var i = 0; i < segments; i++) {
        canvas.drawArc(Rect.fromCircle(center: c, radius: radius), rot + i * seg, seg * (1 - gapFrac), false, p);
      }
    }

    ring(r * .92, 1.2, a * .3, 60, .55, .35);
    ring(r * .84, 3, -a * .5, 3, .28, .75);
    ring(r * .76, 1.5, a * .8, 12, .4, .5);
    ring(r * .70, 6, -a * .2, 1, .78, .25 + .3 * pulse);

    // circular waveform
    final bars = 72;
    final base = r * .50;
    final wave = Paint()
      ..strokeWidth = 2.2
      ..strokeCap = StrokeCap.round;
    for (var i = 0; i < bars; i++) {
      final ang = i / bars * 2 * pi;
      final n = (sin(ang * 5 + a * 3) + sin(ang * 9 - a * 4.3) + sin(ang * 2 + a * 1.7)) / 3;
      final h = r * (.03 + _energy * .11 * (0.5 + 0.5 * n) + (state == AssistantState.idle ? .015 * pulse : 0));
      wave.color = color.withValues(alpha: .45 + .5 * ((n + 1) / 2));
      final dir = Offset(cos(ang), sin(ang));
      canvas.drawLine(c + dir * base, c + dir * (base + h), wave);
    }

    // orbiting particles
    final dot = Paint();
    for (var i = 0; i < 14; i++) {
      final ang = a * (i.isEven ? .6 : -.45) + i * 2 * pi / 14;
      final rr = r * (.6 + .32 * ((i * 37 % 10) / 10));
      dot.color = color.withValues(alpha: .35 + .5 * ((i % 3) / 3));
      canvas.drawCircle(c + Offset(cos(ang), sin(ang)) * rr, 1.4 + (i % 3) * .7, dot);
    }

    // core sphere
    final coreR = r * (.36 + .025 * pulse + .04 * level);
    canvas.drawCircle(
        c,
        coreR,
        Paint()
          ..shader = RadialGradient(
            center: const Alignment(-.25, -.3),
            colors: [Colors.white.withValues(alpha: .95), color, color.withValues(alpha: .15)],
            stops: const [0, .35, 1],
          ).createShader(Rect.fromCircle(center: c, radius: coreR)));
    canvas.drawCircle(
        c,
        coreR,
        Paint()
          ..style = PaintingStyle.stroke
          ..strokeWidth = 1.5
          ..color = Colors.white.withValues(alpha: .4));
  }

  @override
  bool shouldRepaint(_OrbPainter o) =>
      o.t != t || o.pulse != pulse || o.color != color || o.state != state || o.level != level;
}
