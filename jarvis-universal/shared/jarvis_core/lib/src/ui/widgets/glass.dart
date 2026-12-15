import 'dart:math';
import 'dart:ui';
import 'dart:ui' as ui;

import 'package:flutter/material.dart';

import '../theme.dart';

/// Frosted-glass panel with a faint neon edge.
class GlassPanel extends StatelessWidget {
  final Widget child;
  final EdgeInsetsGeometry padding;
  final double radius;
  final Color? glow;

  const GlassPanel({super.key, required this.child, this.padding = const EdgeInsets.all(16), this.radius = 20, this.glow});

  @override
  Widget build(BuildContext context) {
    return Container(
      decoration: BoxDecoration(
        borderRadius: BorderRadius.circular(radius),
        boxShadow: [if (glow != null) BoxShadow(color: glow!.withValues(alpha: .18), blurRadius: 24, spreadRadius: -6)],
      ),
      child: ClipRRect(
        borderRadius: BorderRadius.circular(radius),
        child: BackdropFilter(
          filter: ImageFilter.blur(sigmaX: 14, sigmaY: 14),
          child: Container(
            padding: padding,
            decoration: BoxDecoration(
              borderRadius: BorderRadius.circular(radius),
              gradient: const LinearGradient(
                begin: Alignment.topLeft,
                end: Alignment.bottomRight,
                colors: [Color(0x1F6FE3FF), Color(0x0A2F7BFF)],
              ),
              border: Border.all(color: (glow ?? JColors.panelBorder).withValues(alpha: .35)),
            ),
            child: child,
          ),
        ),
      ),
    );
  }
}

/// Section header in the futuristic display font.
class JLabel extends StatelessWidget {
  final String text;
  final Widget? trailing;
  const JLabel(this.text, {super.key, this.trailing});

  @override
  Widget build(BuildContext context) => Padding(
        padding: const EdgeInsets.only(bottom: 10),
        child: Row(children: [
          Container(width: 3, height: 14, color: JColors.cyan),
          const SizedBox(width: 8),
          Expanded(
              child: Text(text.toUpperCase(),
                  style: Theme.of(context).textTheme.titleMedium?.copyWith(color: JColors.cyan, fontSize: 11.5))),
          ?trailing,
        ]),
      );
}

/// Deep-space background: navy gradient, grid lines and drifting particles.
class JarvisBackground extends StatefulWidget {
  final Widget child;
  const JarvisBackground({super.key, required this.child});

  @override
  State<JarvisBackground> createState() => _JarvisBackgroundState();
}

class _JarvisBackgroundState extends State<JarvisBackground> with SingleTickerProviderStateMixin {
  late final AnimationController _c = AnimationController(vsync: this, duration: const Duration(seconds: 60))..repeat();

  @override
  void dispose() {
    _c.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => Stack(children: [
        Positioned.fill(
          child: RepaintBoundary(
            child: AnimatedBuilder(animation: _c, builder: (_, _) => CustomPaint(painter: _BgPainter(_c.value))),
          ),
        ),
        widget.child,
      ]);
}

class _BgPainter extends CustomPainter {
  final double t;
  _BgPainter(this.t);
  static final _rnd = Random(7);
  static final _stars = List.generate(90, (_) => [_rnd.nextDouble(), _rnd.nextDouble(), _rnd.nextDouble()]);

  @override
  void paint(Canvas canvas, Size size) {
    final rect = Offset.zero & size;
    canvas.drawRect(
        rect,
        Paint()
          ..shader = ui.Gradient.radial(
            Offset(size.width / 2, size.height * .4),
            size.longestSide * .75,
            const [Color(0xFF0A1C3A), Color(0xFF040A18), JColors.bg],
            const [0, .5, 1],
          ));
    final grid = Paint()
      ..color = const Color(0x0C21E6FF)
      ..strokeWidth = 1;
    for (double x = 0; x < size.width; x += 48) {
      canvas.drawLine(Offset(x, 0), Offset(x, size.height), grid);
    }
    for (double y = 0; y < size.height; y += 48) {
      canvas.drawLine(Offset(0, y), Offset(size.width, y), grid);
    }
    final dot = Paint();
    for (final s in _stars) {
      final y = (s[1] - t * (0.2 + s[2] * 0.6)) % 1.0;
      dot.color = JColors.cyan.withValues(alpha: .08 + s[2] * .25);
      canvas.drawCircle(Offset(s[0] * size.width, y * size.height), .6 + s[2] * 1.4, dot);
    }
  }

  @override
  bool shouldRepaint(_BgPainter old) => old.t != t;
}
