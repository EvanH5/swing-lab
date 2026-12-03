// Swing Lab's own line icons (web/static/index.html SVGs), drawn the same way: 24x24 box, round caps.
import 'dart:math' as math;

import 'package:material_ui/material_ui.dart';

import 'tokens.dart';

enum SLIcon { flag, list, chart, club, gear, chevron }

class SLIconView extends StatelessWidget {
  final SLIcon icon;
  final Color color;
  final double size, stroke;
  final bool filledFlag;
  const SLIconView(this.icon, {super.key, required this.color, this.size = 24, this.stroke = 1.7, this.filledFlag = false});

  @override
  Widget build(BuildContext context) =>
      CustomPaint(size: Size.square(size), painter: _IconPainter(icon, color, stroke, filledFlag));
}

class _IconPainter extends CustomPainter {
  final SLIcon icon;
  final Color color;
  final double stroke;
  final bool filledFlag;
  _IconPainter(this.icon, this.color, this.stroke, this.filledFlag);

  @override
  void paint(Canvas canvas, Size size) {
    canvas.scale(size.width / 24, size.height / 24);
    final p = Paint()
      ..color = color
      ..style = PaintingStyle.stroke
      ..strokeWidth = stroke
      ..strokeCap = StrokeCap.round
      ..strokeJoin = StrokeJoin.round;
    final path = Path();
    switch (icon) {
      case SLIcon.flag:
        if (filledFlag) {          // the wordmark's flag: pole + filled pennant
          canvas.drawLine(const Offset(8, 3), const Offset(8, 21), p..strokeWidth = 1.9);
          canvas.drawPath(Path()..moveTo(8.9, 3.4)..lineTo(19, 7.4)..lineTo(8.9, 11.4)..close(), Paint()..color = color);
          return;
        }
        path..moveTo(8, 3.5)..lineTo(8, 20.5)..moveTo(8.8, 4)..lineTo(17.8, 7.6)..lineTo(8.8, 11.2)..close();
      case SLIcon.list:
        path..moveTo(4, 6)..lineTo(20, 6)..moveTo(4, 12)..lineTo(20, 12)..moveTo(4, 18)..lineTo(14, 18);
      case SLIcon.chart:
        path..moveTo(4, 19)..lineTo(20, 19)..moveTo(5, 15)..lineTo(9.5, 10.5)..lineTo(13, 13.5)..lineTo(19, 7);
      case SLIcon.club:            // a club: shaft and head, for the club tab
        path..moveTo(15.5, 3)..lineTo(9.2, 18.2);
        path.addRRect(RRect.fromRectAndRadius(const Rect.fromLTWH(4.2, 17.4, 7.6, 3.6), const Radius.circular(1.6)));
      case SLIcon.gear:
        canvas.drawCircle(const Offset(12, 12), 3.2, p);
        canvas.drawCircle(const Offset(12, 12), 6.6, p);
        for (var i = 0; i < 8; i++) {
          final a = i * math.pi / 4;
          canvas.drawLine(Offset(12 + 6.8 * math.cos(a), 12 + 6.8 * math.sin(a)),
              Offset(12 + 9.2 * math.cos(a), 12 + 9.2 * math.sin(a)), p);
        }
        return;
      case SLIcon.chevron:
        path..moveTo(9, 6)..lineTo(15, 12)..lineTo(9, 18);
    }
    canvas.drawPath(path, p);
  }

  @override
  bool shouldRepaint(covariant _IconPainter o) => o.color != color || o.icon != icon;
}

/// The status icon of a goal row: good (filled check), warn (outlined "!"), none (dash).
class StatusIcon extends StatelessWidget {
  final String? status;
  const StatusIcon(this.status, {super.key});
  @override
  Widget build(BuildContext context) {
    final t = SL.of(context);
    return Semantics(
      label: status == 'good' ? 'within goal' : status == 'warn' ? 'outside goal' : 'no goal',
      child: CustomPaint(size: const Size.square(20), painter: _StatusPainter(status, t.good, t.warn, t.muted, t.panel)),
    );
  }
}

class _StatusPainter extends CustomPainter {
  final String? st;
  final Color good, warn, muted, panel;
  _StatusPainter(this.st, this.good, this.warn, this.muted, this.panel);
  @override
  void paint(Canvas c, Size s) {
    final line = Paint()
      ..style = PaintingStyle.stroke
      ..strokeCap = StrokeCap.round
      ..strokeJoin = StrokeJoin.round;
    if (st == 'good') {
      c.drawCircle(const Offset(10, 10), 9, Paint()..color = good);
      c.drawPath(Path()..moveTo(6, 10.3)..lineTo(8.6, 12.9)..lineTo(14.2, 7.4), line..color = panel..strokeWidth = 2.2);
    } else if (st == 'warn') {
      c.drawCircle(const Offset(10, 10), 9, line..color = warn..strokeWidth = 1.8);
      c.drawLine(const Offset(10, 5.6), const Offset(10, 11), line..strokeWidth = 2.2);
      c.drawLine(const Offset(10, 13.9), const Offset(10, 14), line);
    } else {
      c.drawLine(const Offset(6, 10), const Offset(14, 10), line..color = muted..strokeWidth = 1.8);
    }
  }

  @override
  bool shouldRepaint(covariant _StatusPainter o) => o.st != st || o.good != good;
}
