// Club: the Bluetooth connection to the club (the website's Lab › Record, phone-sized): its state,
// battery, swings stored on it, problems it reports, and the arm / done buttons.
import 'package:material_ui/material_ui.dart';

import '../../data/club_link.dart';
import '../shell.dart';
import '../tokens.dart';
import '../widgets.dart';

class ClubPage extends StatelessWidget {
  final AppModel model;
  const ClubPage({super.key, required this.model});

  @override
  Widget build(BuildContext context) {
    return ListenableBuilder(
      listenable: model.link,
      builder: (context, _) {
        final t = SL.of(context);
        final l = model.link, st = l.status;
        Widget kv(String k, String v, {Color? color, bool first = false}) => Container(
              padding: const EdgeInsets.symmetric(vertical: 10),
              decoration: BoxDecoration(border: first ? null : Border(top: BorderSide(color: t.line))),
              child: Row(children: [
                Expanded(child: Text(k, style: TextStyle(fontSize: 14, color: t.muted))),
                Text(v, style: TextStyle(fontSize: 15, fontWeight: FontWeight.w500, color: color ?? t.ink)),
              ]),
            );
        final state = switch (l.state) {
          LinkState.off => 'not connected',
          LinkState.looking => 'looking for it',
          LinkState.connected => st?.state ?? 'connected',
        };
        final problems = [
          if (st?.sensorError ?? false) 'sensor error',
          if (st?.flashError ?? false) 'flash error',
          if (st?.storeFull ?? false) 'flash full: unsent swings at risk',
          if ((st?.dropped ?? 0) > 0) '${st!.dropped} unsent swing(s) were overwritten',
        ];
        return ListView(padding: const EdgeInsets.fromLTRB(16, 20, 16, 32), children: [
          PageHead('Club',
              lede: 'The club sends every swing it stores over Bluetooth; the phone keeps it, then the club may reuse the space. '
                  'Done puts the club to sleep (its button wakes it).'),
          SLCard(
            child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
              Row(children: [
                Expanded(child: Text(l.clubs.current, style: TextStyle(fontSize: 17, fontWeight: FontWeight.w600, color: t.inkStrong))),
                Container(
                  padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 2),
                  decoration: BoxDecoration(
                      color: l.state == LinkState.connected ? t.goodBg : t.panel2, borderRadius: BorderRadius.circular(6)),
                  child: Text(l.state == LinkState.connected ? 'connected' : l.state == LinkState.looking ? 'looking' : 'off',
                      style: TextStyle(fontSize: 12, fontWeight: FontWeight.w600, color: l.state == LinkState.connected ? t.good : t.muted)),
                ),
              ]),
              const SizedBox(height: 10),
              kv('State', state, first: true),
              kv('Battery', st?.batteryPct == null ? '–' : '${st!.batteryPct} %${st.charging ? ' (charging)' : ''}',
                  color: (st?.lowBattery ?? false) ? t.bad : null),
              kv('Swings on the club', st == null ? '–' : '${st.stored} (${st.unsent} not on the phone yet)'),
              kv('Swings on this phone', '${l.store.list.length}'),
              if (st?.tempC != null) kv('Temperature', '${st!.tempC!.toStringAsFixed(1)} °C'),
              if (problems.isNotEmpty) kv('Problems', problems.join(' · '), color: t.bad),
              if (l.message.isNotEmpty && l.state != LinkState.connected) kv('Last message', l.message),
              const SizedBox(height: 14),
              Wrap(spacing: 10, runSpacing: 10, children: [
                if (!l.running) SLButton('Connect the club', primary: true, dot: true, onPressed: l.start),
                if (l.state == LinkState.connected)
                  SLButton(l.armed ? 'Cancel arming' : 'Arm', primary: true, onPressed: () => l.armOrCancel()),
                if (l.running) SLButton(l.state == LinkState.connected ? 'Done (club sleeps)' : 'Stop looking', onPressed: () => l.stop()),
              ]),
            ]),
          ),
          Text('The club in use and its measurements are in Settings (the gear, top right).',
              style: TextStyle(fontSize: 13, color: t.muted)),
        ]);
      },
    );
  }
}
