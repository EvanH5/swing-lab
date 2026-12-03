// Settings (the gear), as on the website: appearance, goals, and the club: which club the sensor is
// in, its length if it isn't standard, and how long it stays armed. Loft, lie and where the hands
// hold the grip aren't asked for: the standard values for the club are used (user, 2026-11-26), and
// the assembled club's own measurements go in once it's measured. All saved on the phone; the club's
// settings go to the club when it's connected.
import 'package:material_ui/material_ui.dart';

import '../../data/club_link.dart';
import '../../data/clubs.dart';
import '../shell.dart';
import '../tokens.dart';
import '../widgets.dart';

class SettingsPage extends StatefulWidget {
  final AppModel model;
  const SettingsPage({super.key, required this.model});
  @override
  State<SettingsPage> createState() => _SettingsPageState();
}

class _SettingsPageState extends State<SettingsPage> {
  final tempo = TextEditingController(), tempoTol = TextEditingController(), faceTol = TextEditingController(), speed = TextEditingController();
  final len = TextEditingController(), arm = TextEditingController(), mac = TextEditingController();
  String macMsg = '';
  bool confirmed = false;
  String goalsMsg = '', clubsMsg = '';

  AppModel get m => widget.model;
  Clubs get clubs => m.link.clubs;

  @override
  void initState() {
    super.initState();
    final g = m.prefs.goals;
    tempo.text = _t(g.tempoRatio);
    tempoTol.text = _t(g.tempoTolPct);
    faceTol.text = _t(g.faceTolDeg);
    speed.text = g.speedTargetMph == null ? '' : _t(g.speedTargetMph!);
    confirmed = g.tempoConfirmed;
    mac.text = m.prefs.macUrl;
    _fillClub();
  }

  String _t(double v) => v == v.roundToDouble() ? v.toStringAsFixed(0) : '$v';

  void _fillClub() {
    final o = clubs.own[clubKey(clubs.current)] ?? {};
    String t(double? x) => x == null ? '' : _t(x);
    len.text = t(o['length_in']);
    arm.text = clubs.armTimeoutS == 60 ? '' : '${clubs.armTimeoutS}';
  }

  double? _d(TextEditingController c) => double.tryParse(c.text.trim());

  Future<void> _saveGoals() async {
    final g = m.prefs.goals;
    g.tempoRatio = (_d(tempo) ?? g.tempoRatio).clamp(1, 6);
    g.tempoTolPct = (_d(tempoTol) ?? g.tempoTolPct).clamp(1, 30);
    g.faceTolDeg = (_d(faceTol) ?? g.faceTolDeg).clamp(0.5, 15);
    g.speedTargetMph = _d(speed)?.clamp(10, 150);
    g.tempoConfirmed = confirmed;
    await m.savePrefs();
    setState(() => goalsMsg = 'Saved.');
  }

  Future<void> _saveClub() async {
    final own = Map<String, double>.of(clubs.own[clubKey(clubs.current)] ?? {})..remove('length_in');
    if (_d(len) != null) own['length_in'] = _d(len)!.clamp(25, 50);
    own.isEmpty ? clubs.own.remove(clubKey(clubs.current)) : clubs.own[clubKey(clubs.current)] = own;
    clubs.armTimeoutS = (_d(arm) ?? 60).round().clamp(10, 600);
    await m.link.setClub(clubs.current);
    setState(() {
      clubsMsg = m.link.state == LinkState.connected ? 'Saved and sent to the club.' : 'Saved. Sent to the club when it connects.';
      _fillClub();
    });
  }

  @override
  Widget build(BuildContext context) {
    final t = SL.of(context);
    Widget section(String title, String where, List<Widget> body) => SLCard(
          child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
            Row(children: [
              Expanded(child: Text(title, style: TextStyle(fontSize: 17, fontWeight: FontWeight.w600, color: t.inkStrong))),
              Container(
                padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 2),
                decoration: BoxDecoration(color: t.panel2, borderRadius: BorderRadius.circular(6)),
                child: Text(where, style: TextStyle(fontSize: 12, fontWeight: FontWeight.w600, color: t.muted)),
              ),
            ]),
            const SizedBox(height: 12),
            ...body,
          ]),
        );
    Widget note(String s) => Padding(padding: const EdgeInsets.only(top: 8), child: Text(s, style: TextStyle(fontSize: 13, color: t.muted)));
    Widget field(String label, TextEditingController c, String hint, String unit) => Padding(
          padding: const EdgeInsets.only(bottom: 12),
          child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
            Text(label.toUpperCase(), style: TextStyle(fontSize: 12, fontWeight: FontWeight.w600, letterSpacing: 0.7, color: t.muted)),
            const SizedBox(height: 5),
            Row(children: [
              SizedBox(width: 110, child: TextField(controller: c, keyboardType: const TextInputType.numberWithOptions(decimal: true),
                  decoration: InputDecoration(hintText: hint))),
              const SizedBox(width: 6),
              Text(unit, style: TextStyle(fontSize: 13, color: t.muted)),
            ]),
          ]),
        );
    final typ = typicalClubs.firstWhere((c) => clubKey(c.name) == clubKey(clubs.current), orElse: () => typicalClubs[12]);
    final names = [...typicalClubs.map((c) => c.name), if (!typicalClubs.any((c) => c.name == clubs.current)) clubs.current];

    return Scaffold(
      appBar: topBar(context, back: true),
      body: ListView(padding: const EdgeInsets.fromLTRB(16, 20, 16, 32), children: [
        const PageHead('Settings', lede: 'Saved on this phone. The club\'s settings go to the club when it\'s connected.'),
        section('Swing Lab on your Mac', 'this phone', [
          Text('When the Mac can be reached, the app opens Swing Lab itself (every page, setting and Lab tool). '
              'On the Mac: Swing Lab › Settings › Phone access on. First time: trust Swing Lab\'s certificate on this phone and pair with the code from Lab › Record.',
              style: TextStyle(fontSize: 13, color: t.muted)),
          const SizedBox(height: 10),
          TextField(controller: mac, keyboardType: TextInputType.url, autocorrect: false,
              decoration: const InputDecoration(hintText: 'https://your-mac.local:8767/')),
          const SizedBox(height: 10),
          Row(children: [
            SLButton('Save', primary: true, onPressed: () async {
              m.prefs.macUrl = mac.text.trim();
              await m.savePrefs();
              setState(() => macMsg = m.prefs.macUrl.isEmpty ? 'Saved: no Mac.' : 'Saved. Go back to open Swing Lab.');
            }),
            const SizedBox(width: 12),
            Expanded(child: Text(macMsg, style: TextStyle(fontSize: 13, color: t.muted))),
          ]),
        ]),
        section('Appearance', 'this phone', [
          Seg(items: const [('device', 'Match phone'), ('light', 'Light'), ('dark', 'Dark')], value: m.prefs.appearance,
              onChanged: (v) async {
                m.prefs.appearance = v;
                await m.savePrefs();
                setState(() {});
              }),
          note('Match phone follows the phone\'s light or dark setting.'),
        ]),
        section('Goals', 'this phone', [
          Text('Your targets: the goal rows, the verdicts and the tips check each swing against these.',
              style: TextStyle(fontSize: 13, color: t.muted)),
          const SizedBox(height: 12),
          field('Tempo target', tempo, '3', ': 1'),
          field('Tempo within ±', tempoTol, '8', '%'),
          field('Face at impact within ±', faceTol, '2', '°'),
          field('Club speed target', speed, 'none', 'mph'),
          Row(children: [
            Checkbox.adaptive(value: confirmed, onChanged: (v) => setState(() => confirmed = v ?? false)),
            Expanded(child: Text('I\'ve confirmed the tempo target', style: TextStyle(fontSize: 14, color: t.ink))),
          ]),
          const SizedBox(height: 6),
          Row(children: [
            SLButton('Save goals', primary: true, onPressed: _saveGoals),
            const SizedBox(width: 12),
            Text(goalsMsg, style: TextStyle(fontSize: 13, color: t.muted)),
          ]),
        ]),
        section('Club', 'this phone', [
          Text('CLUB IN USE', style: TextStyle(fontSize: 12, fontWeight: FontWeight.w600, letterSpacing: 0.7, color: t.muted)),
          const SizedBox(height: 5),
          DropdownButtonFormField<String>(
            initialValue: clubs.current,
            items: [for (final n in names) DropdownMenuItem(value: n, child: Text(n))],
            onChanged: (v) async {
              if (v == null) return;
              await m.link.setClub(v);
              setState(_fillClub);
            },
          ),
          const SizedBox(height: 14),
          field('Length (only if not standard)', len, _t(typ.lengthIn), 'in'),
          field('Stay armed without a swing', arm, '60', 's'),
          note('Empty boxes use the standard ${clubs.current} (${_t(typ.lengthIn)} in) and 60 s. Loft and lie are the club\'s standard values.'),
          const SizedBox(height: 12),
          Row(children: [
            SLButton('Save', primary: true, onPressed: _saveClub),
            const SizedBox(width: 12),
            Expanded(child: Text(clubsMsg, style: TextStyle(fontSize: 13, color: t.muted))),
          ]),
        ]),
      ]),
    );
  }
}
