// Today: the latest practice day, as the website's Today page: the club's state and the button to
// connect / arm, the last swing's verdict and goal rows, today vs goals, and the day's swings.
import 'package:material_ui/material_ui.dart';

import '../../data/club_link.dart';
import '../../data/swing_store.dart';
import '../../logic/days.dart';
import '../../logic/goals.dart';
import '../icons.dart';
import '../shell.dart';
import '../tokens.dart';
import '../widgets.dart';
import 'swing_page.dart';

class TodayPage extends StatelessWidget {
  final AppModel model;
  final ValueChanged<int> goTab;
  const TodayPage({super.key, required this.model, required this.goTab});

  @override
  Widget build(BuildContext context) {
    return ListenableBuilder(
      listenable: Listenable.merge([model, model.link]),
      builder: (context, _) {
        final t = SL.of(context);
        final link = model.link, g = model.prefs.goals;
        final days = byDay(link.store);
        final today = dayKey(DateTime.now());
        final (day, swings) = days.isEmpty ? (today, <DaySwing>[]) : days.first;
        final entries = swings.map((s) => s.e).toList();
        final onGoalN = entries.where((e) => onGoal(e, g)).length;
        final clubs = entries.map((e) => e.club).toSet().join(', ');
        return ListView(padding: const EdgeInsets.fromLTRB(16, 20, 16, 32), children: [
          PageHead(day == today ? "Today's practice" : 'Last practice · ${dayTitle(day)}',
              lede: swings.isEmpty
                  ? 'No swings yet. Connect the club, press its button at address, hold still, then swing.'
                  : '$clubs · ${swings.length} swing${swings.length == 1 ? '' : 's'} · $onGoalN on goal',
              trailing: _ClubBar(link: link)),
          if (swings.isNotEmpty) _LastSwing(model: model, s: swings.last, day: entries),
          if (swings.isNotEmpty) _VsGoals(g: g, day: entries),
          if (swings.isNotEmpty)
            SLCard(
              padding: const EdgeInsets.fromLTRB(18, 14, 18, 6),
              child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                Row(children: [
                  Expanded(child: Text('Swings', style: TextStyle(fontSize: 17, fontWeight: FontWeight.w600, color: t.inkStrong))),
                  SLLink('All swings →', onTap: () => goTab(1)),
                ]),
                const SizedBox(height: 4),
                for (final s in swings.reversed) SwingListRow(model: model, s: s, all: swings),
              ]),
            ),
        ]);
      },
    );
  }
}

/// The club's state and the main button (like the website's "● Start recording").
class _ClubBar extends StatelessWidget {
  final ClubLink link;
  const _ClubBar({required this.link});
  @override
  Widget build(BuildContext context) {
    final t = SL.of(context);
    final st = link.status;
    final text = switch (link.state) {
      LinkState.off => 'Club not connected',
      LinkState.looking => link.message,
      LinkState.connected => link.receiving != null
          ? 'Receiving ${link.receiving}…'
          : switch (st?.state) {
              'armed' => 'Armed: swing when ready',
              'swinging' => 'Swing!',
              'saving' => 'Saving the swing…',
              _ => 'Ready: press the club\'s button at address',
            },
    };
    return Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
      Wrap(spacing: 10, runSpacing: 10, crossAxisAlignment: WrapCrossAlignment.center, children: [
        if (!link.running) SLButton('Connect the club', primary: true, dot: true, onPressed: link.start),
        if (link.state == LinkState.connected)
          SLButton(link.armed ? 'Cancel arming' : 'Arm', primary: true, onPressed: () => link.armOrCancel()),
        if (link.running) SLButton(link.state == LinkState.connected ? 'Done' : 'Stop looking', onPressed: () => link.stop()),
      ]),
      const SizedBox(height: 10),
      Row(children: [
        Container(
          width: 8, height: 8, margin: const EdgeInsets.only(right: 8),
          decoration: BoxDecoration(shape: BoxShape.circle,
              color: link.state == LinkState.connected ? t.good : link.state == LinkState.looking ? t.gold : t.line),
        ),
        Expanded(child: Text(text, key: const Key('club-state'), style: TextStyle(fontSize: 14, color: t.muted))),
        if (st?.batteryPct != null)
          Text('${st!.batteryPct} %', style: TextStyle(fontSize: 13, color: st.lowBattery ? t.bad : t.muted)),
      ]),
    ]);
  }
}

class _LastSwing extends StatelessWidget {
  final AppModel model;
  final DaySwing s;
  final List<SwingEntry> day;
  const _LastSwing({required this.model, required this.s, required this.day});
  @override
  Widget build(BuildContext context) {
    final g = model.prefs.goals;
    final v = verdict(s.e, g, day);
    return SLCard(
      child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        Overline('Last swing · #${s.n} · ${clock(s.e.time)}'),
        const SizedBox(height: 6),
        VerdictText(v.verdict, estimate: v.estimate),
        GoalRow(metric('speed', s.e, g, day), first: true),
        GoalRow(metric('tempo', s.e, g, day)),
        const SizedBox(height: 4),
        SLLink('Open swing →', onTap: () => openSwing(context, model, s)),
      ]),
    );
  }
}

class _VsGoals extends StatelessWidget {
  final Goals g;
  final List<SwingEntry> day;
  const _VsGoals({required this.g, required this.day});
  @override
  Widget build(BuildContext context) {
    final t = SL.of(context);
    final es = day;
    final n = es.length;
    final tempoOn = es.where((e) => metric('tempo', e, g, const []).status == 'good').length;
    final faceN = es.where((e) => e.faceDeg != null).length;
    final faceOn = es.where((e) => metric('face', e, g, const []).status == 'good').length;
    final speeds = es.map((e) => e.speedMph).whereType<double>().toList();
    final avg = speeds.isEmpty ? null : speeds.reduce((a, b) => a + b) / speeds.length;
    final best = speeds.isEmpty ? null : speeds.reduce((a, b) => a > b ? a : b);
    Widget row(String st, String name, String ctx, String big, String small, {bool first = false}) => Container(
          padding: const EdgeInsets.symmetric(vertical: 11),
          decoration: BoxDecoration(border: first ? null : Border(top: BorderSide(color: t.line))),
          child: Row(children: [
            SizedBox(width: 22, child: StatusIcon(st)),
            const SizedBox(width: 12),
            Expanded(child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
              Text(name, style: TextStyle(fontSize: 14, fontWeight: FontWeight.w500, color: t.ink)),
              Text(ctx, style: TextStyle(fontSize: 12, color: t.muted)),
            ])),
            Text.rich(TextSpan(children: [
              TextSpan(text: big, style: serif(20, t.inkStrong)),
              TextSpan(text: small, style: TextStyle(fontSize: 13, color: t.muted)),
            ])),
          ]),
        );
    String gf(double v) => v == v.roundToDouble() ? v.toStringAsFixed(0) : '$v';
    return SLCard(
      child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        const Overline('Today vs goals'),
        const SizedBox(height: 6),
        row(tempoOn == n ? 'good' : 'warn', 'Tempo on goal', 'goal ${gf(g.tempoRatio)} : 1 ±${gf(g.tempoTolPct)} %', '$tempoOn', ' / $n', first: true),
        row(g.speedTargetMph != null && avg != null ? (avg >= g.speedTargetMph! ? 'good' : 'warn') : 'none', 'Average speed',
            best == null ? 'no speeds yet' : 'best ${best.toStringAsFixed(1)}', avg == null ? '–' : avg.toStringAsFixed(1), ' mph'),
        if (faceN > 0) row(faceOn == faceN ? 'good' : 'warn', 'Face within ${gf(g.faceTolDeg)}°', 'at impact', '$faceOn', ' / $faceN'),
        if (speeds.length >= 2) ...[
          const SizedBox(height: 8),
          Sparkline(speeds),
          Text('club speed per swing', style: TextStyle(fontSize: 12, color: t.muted)),
        ],
        const SizedBox(height: 8),
        Text('v2 numbers are estimates until a reference session checks them.', style: TextStyle(fontSize: 13, color: t.muted)),
      ]),
    );
  }
}

/// One swing in a list: status, "Swing N", time, speed, tempo (the website's swing table row).
class SwingListRow extends StatelessWidget {
  final AppModel model;
  final DaySwing s;
  final List<DaySwing> all;
  const SwingListRow({super.key, required this.model, required this.s, required this.all});
  @override
  Widget build(BuildContext context) {
    final t = SL.of(context);
    final e = s.e, g = model.prefs.goals;
    return InkWell(
      onTap: () => openSwing(context, model, s),
      child: Container(
        padding: const EdgeInsets.symmetric(vertical: 12),
        decoration: BoxDecoration(border: Border(top: BorderSide(color: t.line))),
        child: Row(children: [
          SizedBox(width: 22, child: StatusIcon(onGoal(e, g) ? 'good' : 'warn')),
          const SizedBox(width: 12),
          Expanded(
            child: Text.rich(TextSpan(children: [
              TextSpan(text: 'Swing ${s.n}', style: TextStyle(fontSize: 15, fontWeight: FontWeight.w600, color: t.ink)),
              TextSpan(text: '  ${f1(e.speedMph)} mph', style: TextStyle(fontSize: 13, color: t.muted)),
            ])),
          ),
          Text(clock(e.time), style: TextStyle(fontSize: 13, color: t.muted)),
          SizedBox(width: 64, child: Text(f2(e.tempoRatio), textAlign: TextAlign.right, style: TextStyle(fontSize: 15, color: t.ink))),
          const SizedBox(width: 6),
          SLIconView(SLIcon.chevron, color: t.muted, size: 16),
        ]),
      ),
    );
  }
}
