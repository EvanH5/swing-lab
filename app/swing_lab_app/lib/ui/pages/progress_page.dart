// Progress: tempo, club speed and face over the last swings, each against its goal band, with a
// one-line summary under each chart (as the website's Progress page).
import 'package:material_ui/material_ui.dart';

import '../../logic/days.dart';
import '../../logic/goals.dart';
import '../shell.dart';
import '../tokens.dart';
import '../widgets.dart';

class ProgressPage extends StatefulWidget {
  final AppModel model;
  const ProgressPage({super.key, required this.model});
  @override
  State<ProgressPage> createState() => _ProgressPageState();
}

class _ProgressPageState extends State<ProgressPage> {
  String range = '30';

  @override
  Widget build(BuildContext context) {
    return ListenableBuilder(
      listenable: Listenable.merge([widget.model, widget.model.link]),
      builder: (context, _) {
        final t = SL.of(context);
        final g = widget.model.prefs.goals;
        var all = numbered(widget.model.link.store);
        if (range != 'all') all = all.sublist(all.length > int.parse(range) ? all.length - int.parse(range) : 0);
        final tempo = [for (final s in all) s.e.tempoRatio];
        final speed = [for (final s in all) s.e.speedMph];
        final face = [for (final s in all) s.e.faceDeg];
        String pct(Iterable<double?> v, bool Function(double) ok) {
          final xs = v.whereType<double>().toList();
          return xs.isEmpty ? 'no swings yet' : '${xs.where(ok).length} of ${xs.length} inside the goal';
        }

        final lo = g.tempoRatio * (1 - g.tempoTolPct / 100), hi = g.tempoRatio * (1 + g.tempoTolPct / 100);
        final sp = speed.whereType<double>().toList();
        return ListView(padding: const EdgeInsets.fromLTRB(16, 20, 16, 32), children: [
          PageHead('Progress',
              lede: 'Each dot is a swing, oldest on the left. The shaded band is your goal.',
              trailing: Seg(items: const [('10', 'Last 10'), ('30', 'Last 30'), ('all', 'All')], value: range, onChanged: (v) => setState(() => range = v))),
          _ChartCard(title: 'Tempo', unit: ': 1', values: tempo, band: (lo, hi), summary: pct(tempo, (x) => x >= lo && x <= hi)),
          _ChartCard(title: 'Club speed', unit: 'mph', values: speed, band: g.speedTargetMph == null ? null : (g.speedTargetMph!, double.infinity),
              summary: sp.isEmpty ? 'no speeds yet' : 'average ${(sp.reduce((a, b) => a + b) / sp.length).toStringAsFixed(1)} mph, best ${sp.reduce((a, b) => a > b ? a : b).toStringAsFixed(1)}'),
          _ChartCard(title: 'Face at impact', unit: '°  (+ closed)', values: face, band: (-g.faceTolDeg, g.faceTolDeg),
              summary: pct(face, (x) => x.abs() <= g.faceTolDeg)),
          Text('All v2 numbers are estimates until a reference session checks them.', style: TextStyle(fontSize: 13, color: t.muted)),
        ]);
      },
    );
  }
}

class _ChartCard extends StatelessWidget {
  final String title, unit, summary;
  final List<double?> values;
  final (double, double)? band;
  const _ChartCard({required this.title, required this.unit, required this.values, required this.band, required this.summary});
  @override
  Widget build(BuildContext context) {
    final t = SL.of(context);
    return SLCard(
      child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        Row(children: [
          Expanded(child: Text(title, style: TextStyle(fontSize: 17, fontWeight: FontWeight.w600, color: t.inkStrong))),
          Text(unit, style: TextStyle(fontSize: 13, color: t.muted)),
        ]),
        const SizedBox(height: 10),
        SizedBox(height: 140, width: double.infinity, child: CustomPaint(painter: _Chart(values, band, t))),
        const SizedBox(height: 8),
        Text(summary, style: TextStyle(fontSize: 13, color: t.muted)),
      ]),
    );
  }
}

class _Chart extends CustomPainter {
  final List<double?> v;
  final (double, double)? band;
  final SL t;
  _Chart(this.v, this.band, this.t);
  @override
  void paint(Canvas c, Size s) {
    final xs = v.whereType<double>().toList();
    if (xs.isEmpty) return;
    var lo = xs.reduce((a, b) => a < b ? a : b), hi = xs.reduce((a, b) => a > b ? a : b);
    if (band != null) {
      lo = lo < band!.$1 ? lo : band!.$1;
      if (band!.$2.isFinite) hi = hi > band!.$2 ? hi : band!.$2;
    }
    final pad = (hi - lo).abs() < 1e-6 ? 1.0 : (hi - lo) * 0.12;
    lo -= pad;
    hi += pad;
    double y(double val) => s.height - (val - lo) / (hi - lo) * s.height;
    double x(int i) => v.length == 1 ? s.width / 2 : 8 + i / (v.length - 1) * (s.width - 16);
    final grid = Paint()..color = t.grid..strokeWidth = 1;
    for (var k = 0; k <= 3; k++) {
      c.drawLine(Offset(0, s.height * k / 3), Offset(s.width, s.height * k / 3), grid);
    }
    if (band != null) {
      final top = band!.$2.isFinite ? y(band!.$2) : 0.0;
      c.drawRect(Rect.fromLTRB(0, top, s.width, y(band!.$1)), Paint()..color = t.phaseBack);
    }
    final path = Path();
    var started = false;
    for (var i = 0; i < v.length; i++) {
      if (v[i] == null) continue;
      final p = Offset(x(i), y(v[i]!));
      started ? path.lineTo(p.dx, p.dy) : path.moveTo(p.dx, p.dy);
      started = true;
    }
    c.drawPath(path, Paint()
      ..color = t.curve.withValues(alpha: 0.7)
      ..style = PaintingStyle.stroke
      ..strokeWidth = 1.4);
    for (var i = 0; i < v.length; i++) {
      if (v[i] == null) continue;
      final inBand = band == null || (v[i]! >= band!.$1 && v[i]! <= band!.$2);
      c.drawCircle(Offset(x(i), y(v[i]!)), 3.4, Paint()..color = inBand ? t.good : t.gold);
    }
    // axis labels: the band's edges
    final tp = TextPainter(textDirection: TextDirection.ltr);
    void label(double val) {
      tp.text = TextSpan(text: f2(val).replaceAll(RegExp(r'\.?0+$'), ''), style: TextStyle(fontSize: 10, color: t.muted));
      tp.layout();
      tp.paint(c, Offset(s.width - tp.width - 2, y(val) - tp.height - 1));
    }
    if (band != null) {
      label(band!.$1);
      if (band!.$2.isFinite) label(band!.$2);
    }
  }

  @override
  bool shouldRepaint(covariant _Chart o) => o.v != v || o.band != band || o.t != t;
}
