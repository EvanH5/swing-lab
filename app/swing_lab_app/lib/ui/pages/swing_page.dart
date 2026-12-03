// One swing, as the website's swing page: overline, the swing curve (backswing green, downswing
// gold, impact line), the verdict card with goal rows and the tip, the details (folded), and
// previous / next swing.
import 'package:material_ui/material_ui.dart';

import '../../logic/days.dart';
import '../../logic/goals.dart';
import '../shell.dart';
import '../tokens.dart';
import '../widgets.dart';

void openSwing(BuildContext context, AppModel model, DaySwing s) =>
    Navigator.of(context).push(MaterialPageRoute(builder: (_) => SwingPage(model: model, start: s)));

class SwingPage extends StatefulWidget {
  final AppModel model;
  final DaySwing start;
  const SwingPage({super.key, required this.model, required this.start});
  @override
  State<SwingPage> createState() => _SwingPageState();
}

class _SwingPageState extends State<SwingPage> {
  late DaySwing s = widget.start;
  bool details = false;
  (List<(double, double)>, double?, double?, double?)? curve;

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    try {
      final rec = await widget.model.link.store.record(s.e);
      if (mounted) setState(() => curve = profileOf(rec.summary, s.e.values));
    } catch (_) {
      if (mounted) setState(() => curve = (const [], null, null, null));
    }
  }

  void _go(DaySwing x) {
    setState(() {
      s = x;
      curve = null;
    });
    _load();
  }

  @override
  Widget build(BuildContext context) {
    final t = SL.of(context);
    final g = widget.model.prefs.goals;
    final day = numbered(widget.model.link.store).where((x) => x.day == s.day).toList();
    final dayE = day.map((x) => x.e).toList();
    final i = day.indexWhere((x) => x.e.id == s.e.id);
    final prev = i > 0 ? day[i - 1] : null, next = i >= 0 && i < day.length - 1 ? day[i + 1] : null;
    final v = verdict(s.e, g, dayE);
    final e = s.e;
    String val(String k, [int d = 1, String unit = '']) {
      final x = e.num(k);
      return x == null ? '–' : '${x.toStringAsFixed(d)}$unit';
    }

    Widget dl(String k, String v) => Padding(
          padding: const EdgeInsets.symmetric(vertical: 5),
          child: Row(children: [
            Expanded(child: Text(k, style: TextStyle(fontSize: 14, color: t.muted))),
            Text(v, style: TextStyle(fontSize: 14, color: t.ink, fontFeatures: const [FontFeature.tabularFigures()])),
          ]),
        );
    Widget sub(String title) => Padding(
          padding: const EdgeInsets.only(top: 14, bottom: 2),
          child: Text(title, style: TextStyle(fontSize: 15, fontWeight: FontWeight.w600, color: t.inkStrong)),
        );

    return Scaffold(
      appBar: topBar(context, back: true),
      body: ListView(padding: const EdgeInsets.fromLTRB(16, 16, 16, 32), children: [
        Overline(['Swing ${s.n} of ${day.length}', shortDay(s.day), clock(e.time), e.club].where((x) => x.isNotEmpty).join(' · ')),
        const SizedBox(height: 10),
        Container(
          margin: const EdgeInsets.only(bottom: 16),
          padding: const EdgeInsets.fromLTRB(0, 12, 0, 6),
          decoration: BoxDecoration(color: t.panel2, borderRadius: BorderRadius.circular(12)),
          child: Column(children: [
            if (curve == null)
              const SizedBox(height: 110, child: Center(child: CircularProgressIndicator.adaptive()))
            else if (curve!.$1.length < 2)
              SizedBox(height: 110, child: Center(child: Text('No curve saved for this swing', style: TextStyle(color: t.muted))))
            else
              SwingCurve(pts: curve!.$1, takeaway: curve!.$2, top: curve!.$3, impact: curve!.$4, height: 110),
            Padding(
              padding: const EdgeInsets.fromLTRB(12, 6, 12, 0),
              child: Wrap(alignment: WrapAlignment.spaceBetween, spacing: 12, runSpacing: 2, children: [
                Text('takeaway', style: TextStyle(fontSize: 12, color: t.muted)),
                Text.rich(TextSpan(style: TextStyle(fontSize: 12, color: t.muted), children: [
                  const TextSpan(text: 'top · '),
                  TextSpan(text: f0(e.backMs), style: TextStyle(fontWeight: FontWeight.w700, color: t.ink)),
                  const TextSpan(text: ' ms back'),
                ])),
                Text.rich(TextSpan(style: TextStyle(fontSize: 12, color: t.muted), children: [
                  const TextSpan(text: 'impact · '),
                  TextSpan(text: f0(e.downMs), style: TextStyle(fontWeight: FontWeight.w700, color: t.ink)),
                  const TextSpan(text: ' ms down'),
                ])),
              ]),
            ),
          ]),
        ),
        SLCard(
          child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
            VerdictText(v.verdict, estimate: v.estimate),
            for (final (j, k) in defaultRows.indexed) GoalRow(metric(k, e, g, dayE), first: j == 0),
            TipBox(v.tip),
          ]),
        ),
        SLCard(
          padding: const EdgeInsets.fromLTRB(18, 6, 18, 6),
          child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
            InkWell(
              onTap: () => setState(() => details = !details),
              child: Padding(
                padding: const EdgeInsets.symmetric(vertical: 10),
                child: Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
                  Padding(
                    padding: const EdgeInsets.only(top: 2, right: 10),
                    child: Icon(details ? Icons.expand_more : Icons.chevron_right, color: t.ink, size: 20),
                  ),
                  Expanded(child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                    Text('Swing details', style: TextStyle(fontSize: 16, fontWeight: FontWeight.w600, color: t.inkStrong)),
                    Text('tempo breakdown, the three speeds, impact and address', style: TextStyle(fontSize: 13, color: t.muted)),
                  ])),
                ]),
              ),
            ),
            if (details) ...[
              sub('Tempo'),
              dl('Ratio (1 ms)', '${val('v2_ratio_1ms', 2)} : 1'),
              dl('Backswing', val('v2_backswing_1ms', 0, ' ms')),
              dl('Downswing', val('v2_downswing_1ms', 0, ' ms')),
              dl('Pause at the top', val('v2_pause_ms', 0, ' ms')),
              sub('Club speed at impact'),
              dl('(c) integrated acceleration', '${f1(e.speedMph)} mph'),
              dl('(a) rotation × hands-to-face', e.num('v2_speed_a_mps') == null ? '–' : '${(e.num('v2_speed_a_mps')! * 2.23694).toStringAsFixed(1)} mph'),
              dl('(b) centripetal', e.num('v2_speed_b_mps') == null ? '–' : '${(e.num('v2_speed_b_mps')! * 2.23694).toStringAsFixed(1)} mph'),
              sub('Impact'),
              dl('Dynamic loft', val('v2_dyn_loft_deg', 1, '°')),
              dl('Lie', val('v2_dyn_lie_deg', 1, '°')),
              dl('Shaft lean', e.num('v2_shaft_lean_deg') == null ? '–' : '${sg1(e.num('v2_shaft_lean_deg'))}°'),
              dl('Ball strike', e.ball == null ? '–' : e.ball! ? 'yes (${val('v2_impact_shock_g', 0, ' g')})' : 'air swing'),
              sub('Address'),
              dl('Loft', val('v2_address_loft_deg', 1, '°')),
              dl('Lie', val('v2_address_lie_deg', 1, '°')),
              const SizedBox(height: 8),
              Text('All estimates until a reference session checks them. Time from the ${e.timeSource}.',
                  style: TextStyle(fontSize: 12, color: t.muted)),
              const SizedBox(height: 8),
            ],
          ]),
        ),
        Row(children: [
          SLButton('‹ Previous swing', onPressed: prev == null ? null : () => _go(prev)),
          const Spacer(),
          SLButton('Next swing ›', onPressed: next == null ? null : () => _go(next)),
        ]),
      ]),
    );
  }
}
