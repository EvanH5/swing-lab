// Swing Lab's building blocks, matching web/static/style.css: page head, card, overline, verdict,
// "est" tag, goal row, tip box, buttons, segmented control, the thin swing curve.
import 'package:material_ui/material_ui.dart';

import '../logic/goals.dart';
import 'icons.dart';
import 'tokens.dart';

class PageHead extends StatelessWidget {
  final String title;
  final String? lede;
  final Widget? trailing;
  const PageHead(this.title, {super.key, this.lede, this.trailing});
  @override
  Widget build(BuildContext context) {
    final t = SL.of(context);
    return Padding(
      padding: const EdgeInsets.only(bottom: 18),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(title, style: serif(26, t.inkStrong, height: 1.15)),
          if (lede != null)
            Padding(
              padding: const EdgeInsets.only(top: 6),
              child: Text(
                lede!,
                style: TextStyle(color: t.muted, fontSize: 15, height: 1.4),
              ),
            ),
          if (trailing != null)
            Padding(padding: const EdgeInsets.only(top: 14), child: trailing),
        ],
      ),
    );
  }
}

class SLCard extends StatelessWidget {
  final Widget child;
  final EdgeInsets padding;
  const SLCard({
    super.key,
    required this.child,
    this.padding = const EdgeInsets.all(18),
  });
  @override
  Widget build(BuildContext context) {
    final t = SL.of(context);
    return Container(
      margin: const EdgeInsets.only(bottom: 16),
      padding: padding,
      decoration: BoxDecoration(
        color: t.panel,
        borderRadius: BorderRadius.circular(12),
        border: Border.all(color: t.line),
      ),
      child: child,
    );
  }
}

class Overline extends StatelessWidget {
  final String text;
  const Overline(this.text, {super.key});
  @override
  Widget build(BuildContext context) => Text(
    text.toUpperCase(),
    style: TextStyle(
      fontSize: 11.5,
      fontWeight: FontWeight.w700,
      letterSpacing: 1.15,
      color: SL.of(context).goldInk,
    ),
  );
}

class EstTag extends StatelessWidget {
  final String text;
  const EstTag({super.key, this.text = 'est'});
  @override
  Widget build(BuildContext context) {
    final t = SL.of(context);
    final exp = text == 'experimental';
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 6, vertical: 1),
      decoration: BoxDecoration(
        color: exp ? t.panel2 : t.goldBg,
        borderRadius: BorderRadius.circular(6),
      ),
      child: Text(
        text,
        style: TextStyle(
          fontSize: 10.5,
          fontWeight: FontWeight.w600,
          letterSpacing: 0.3,
          color: exp ? t.muted : t.goldInk,
        ),
      ),
    );
  }
}

class VerdictText extends StatelessWidget {
  final String text;
  final bool estimate;
  const VerdictText(this.text, {super.key, this.estimate = false});
  @override
  Widget build(BuildContext context) {
    final t = SL.of(context);
    return Padding(
      padding: const EdgeInsets.only(bottom: 10),
      child: Wrap(
        crossAxisAlignment: WrapCrossAlignment.center,
        spacing: 8,
        runSpacing: 4,
        children: [
          Text(text, style: serif(21, t.inkStrong, height: 1.3)),
          if (estimate) const EstTag(text: 'estimate'),
        ],
      ),
    );
  }
}

/// A goal row: status icon, name (+ context line), value in the serif with its unit and "est".
class GoalRow extends StatelessWidget {
  final Metric m;
  final bool context, first;
  const GoalRow(this.m, {super.key, this.context = true, this.first = false});
  @override
  Widget build(BuildContext ctx) {
    final t = SL.of(ctx);
    return Container(
      padding: const EdgeInsets.symmetric(vertical: 11),
      decoration: BoxDecoration(
        border: first ? null : Border(top: BorderSide(color: t.line)),
      ),
      child: Row(
        children: [
          SizedBox(width: 22, child: StatusIcon(m.has ? m.status : null)),
          const SizedBox(width: 12),
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  m.name,
                  style: TextStyle(
                    fontSize: 14,
                    fontWeight: FontWeight.w500,
                    color: t.ink,
                  ),
                ),
                if (context && m.context.isNotEmpty)
                  Text(
                    m.context.join(' · '),
                    style: TextStyle(fontSize: 12, color: t.muted),
                  ),
              ],
            ),
          ),
          Text.rich(
            TextSpan(
              children: [
                TextSpan(text: m.text, style: serif(20, t.inkStrong)),
                if (m.has && m.unit.isNotEmpty)
                  TextSpan(
                    text: m.unit == ': 1' ? ' : 1' : ' ${m.unit}',
                    style: TextStyle(fontSize: 13, color: t.muted),
                  ),
                if (m.suffix.isNotEmpty)
                  TextSpan(
                    text: m.suffix,
                    style: TextStyle(fontSize: 13, color: t.muted),
                  ),
              ],
            ),
          ),
          if (m.has)
            const Padding(padding: EdgeInsets.only(left: 6), child: EstTag()),
        ],
      ),
    );
  }
}

class TipBox extends StatelessWidget {
  final String text;
  const TipBox(this.text, {super.key});
  @override
  Widget build(BuildContext context) {
    final t = SL.of(context);
    return Container(
      width: double.infinity,
      margin: const EdgeInsets.only(top: 12),
      padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 11),
      decoration: BoxDecoration(
        color: t.tipBg,
        borderRadius: BorderRadius.circular(10),
      ),
      child: Text(text, style: TextStyle(fontSize: 14, color: t.tipInk)),
    );
  }
}

class SLButton extends StatelessWidget {
  final String label;
  final VoidCallback? onPressed;
  final bool primary, danger, dot;
  const SLButton(
    this.label, {
    super.key,
    this.onPressed,
    this.primary = false,
    this.danger = false,
    this.dot = false,
  });
  @override
  Widget build(BuildContext context) {
    final t = SL.of(context);
    final fg = primary
        ? t.btnInk
        : danger
        ? t.bad
        : t.ink;
    return Opacity(
      opacity: onPressed == null ? 0.5 : 1,
      child: Material(
        color: primary ? t.btn : t.panel,
        shape: RoundedRectangleBorder(
          borderRadius: BorderRadius.circular(10),
          side: BorderSide(color: primary ? t.btn : t.line),
        ),
        child: InkWell(
          borderRadius: BorderRadius.circular(10),
          onTap: onPressed,
          child: ConstrainedBox(
            constraints: const BoxConstraints(minHeight: 44),
            child: Padding(
              padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 10),
              child: Row(
                mainAxisSize: MainAxisSize.min,
                children: [
                  if (dot)
                    Container(
                      width: 9,
                      height: 9,
                      margin: const EdgeInsets.only(right: 8),
                      decoration: const BoxDecoration(
                        color: Color(0xFFE0574C),
                        shape: BoxShape.circle,
                      ),
                    ),
                  Text(
                    label,
                    style: TextStyle(
                      fontSize: 15,
                      fontWeight: FontWeight.w600,
                      color: fg,
                    ),
                  ),
                ],
              ),
            ),
          ),
        ),
      ),
    );
  }
}

class SLLink extends StatelessWidget {
  final String label;
  final VoidCallback onTap;
  const SLLink(this.label, {super.key, required this.onTap});
  @override
  Widget build(BuildContext context) => InkWell(
    onTap: onTap,
    child: Padding(
      padding: const EdgeInsets.symmetric(vertical: 6),
      child: Text(
        label,
        style: TextStyle(
          fontSize: 14,
          fontWeight: FontWeight.w600,
          color: SL.of(context).link,
        ),
      ),
    ),
  );
}

/// Segmented control (.seg): the selected segment in brand green.
class Seg extends StatelessWidget {
  final List<(String, String)> items;
  final String value;
  final ValueChanged<String> onChanged;
  const Seg({
    super.key,
    required this.items,
    required this.value,
    required this.onChanged,
  });
  @override
  Widget build(BuildContext context) {
    final t = SL.of(context);
    return Container(
      decoration: BoxDecoration(
        color: t.panel,
        borderRadius: BorderRadius.circular(10),
        border: Border.all(color: t.line),
      ),
      clipBehavior: Clip.antiAlias,
      child: FittedBox(
        // shrinks on a narrow phone instead of overflowing
        fit: BoxFit.scaleDown,
        alignment: Alignment.centerLeft,
        child: IntrinsicHeight(
          child: Row(
            mainAxisSize: MainAxisSize.min,
            children: [
              for (var i = 0; i < items.length; i++) ...[
                if (i > 0)
                  VerticalDivider(width: 1, thickness: 1, color: t.line),
                InkWell(
                  onTap: () => onChanged(items[i].$1),
                  child: Container(
                    color: items[i].$1 == value ? t.brand : null,
                    constraints: const BoxConstraints(minHeight: 40),
                    padding: const EdgeInsets.symmetric(
                      horizontal: 13,
                      vertical: 9,
                    ),
                    alignment: Alignment.center,
                    child: Text(
                      items[i].$2,
                      style: TextStyle(
                        fontSize: 14,
                        fontWeight: FontWeight.w500,
                        color: items[i].$1 == value ? t.onBrand : t.ink,
                      ),
                    ),
                  ),
                ),
              ],
            ],
          ),
        ),
      ),
    );
  }
}

/// The thin swing curve (web ui/media.js thinCurve): rotation rate with the backswing (green) and
/// downswing (gold) shaded.
class SwingCurve extends StatelessWidget {
  final List<(double, double)> pts;
  final double? takeaway, top, impact;
  final double height;
  const SwingCurve({
    super.key,
    required this.pts,
    this.takeaway,
    this.top,
    this.impact,
    this.height = 90,
  });
  @override
  Widget build(BuildContext context) => SizedBox(
    height: height,
    width: double.infinity,
    child: CustomPaint(
      painter: _CurvePainter(pts, takeaway, top, impact, SL.of(context)),
    ),
  );
}

class _CurvePainter extends CustomPainter {
  final List<(double, double)> pts;
  final double? tk, top, imp;
  final SL t;
  _CurvePainter(this.pts, this.tk, this.top, this.imp, this.t);
  @override
  void paint(Canvas c, Size s) {
    if (pts.length < 2) return;
    final t0 = pts.first.$1, t1 = pts.last.$1;
    final ymax = pts
        .map((p) => p.$2)
        .reduce((a, b) => a > b ? a : b)
        .clamp(1, double.infinity);
    double x(double v) => (v - t0) / (t1 - t0) * s.width;
    if (tk != null && top != null) {
      c.drawRect(
        Rect.fromLTRB(x(tk!), 0, x(top!), s.height),
        Paint()..color = t.phaseBack,
      );
    }
    if (top != null && imp != null) {
      c.drawRect(
        Rect.fromLTRB(x(top!), 0, x(imp!), s.height),
        Paint()..color = t.phaseDown,
      );
    }
    final path = Path();
    for (var i = 0; i < pts.length; i++) {
      final px = x(pts[i].$1),
          py = s.height - 2 - pts[i].$2 / ymax * (s.height - 6);
      i == 0 ? path.moveTo(px, py) : path.lineTo(px, py);
    }
    c.drawPath(
      path,
      Paint()
        ..color = t.curve.withValues(alpha: 0.85)
        ..style = PaintingStyle.stroke
        ..strokeWidth = 1.6
        ..strokeJoin = StrokeJoin.round,
    );
    if (imp != null) {
      c.drawRect(
        Rect.fromLTWH(x(imp!) - 1, 0, 2, s.height),
        Paint()..color = t.playhead,
      );
    }
  }

  @override
  bool shouldRepaint(covariant _CurvePainter o) => o.pts != pts || o.t != t;
}

/// A small line of club speeds per swing (the Today card's sparkline).
class Sparkline extends StatelessWidget {
  final List<double> values;
  const Sparkline(this.values, {super.key});
  @override
  Widget build(BuildContext context) => SizedBox(
    height: 44,
    width: double.infinity,
    child: CustomPaint(painter: _SparkPainter(values, SL.of(context))),
  );
}

class _SparkPainter extends CustomPainter {
  final List<double> v;
  final SL t;
  _SparkPainter(this.v, this.t);
  @override
  void paint(Canvas c, Size s) {
    if (v.length < 2) return;
    final lo = v.reduce((a, b) => a < b ? a : b),
        hi = v.reduce((a, b) => a > b ? a : b);
    final span = (hi - lo).abs() < 1e-6 ? 1 : hi - lo;
    Offset p(int i) => Offset(
      8 + i / (v.length - 1) * (s.width - 16),
      s.height - 6 - (v[i] - lo) / span * (s.height - 12),
    );
    final path = Path()..moveTo(p(0).dx, p(0).dy);
    for (var i = 1; i < v.length; i++) {
      path.lineTo(p(i).dx, p(i).dy);
    }
    c.drawPath(
      path,
      Paint()
        ..color = t.curve
        ..style = PaintingStyle.stroke
        ..strokeWidth = 1.5,
    );
    for (var i = 0; i < v.length; i++) {
      c.drawCircle(p(i), 2.6, Paint()..color = t.gold);
    }
  }

  @override
  bool shouldRepaint(covariant _SparkPainter o) => o.v != v;
}
