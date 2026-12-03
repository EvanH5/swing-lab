// Goals, goal rows and the verdict / tip: the same rules as the website (web/static/ui/goalrows.js
// and web/static/tips.js), so a swing reads the same on the phone and in Swing Lab. Tips state what
// was MEASURED against the player's goal, never technique advice, and every v2 number is an
// estimate until a reference session checks it (decided 2026-11-23).
import 'dart:convert';

import 'package:shared_preferences/shared_preferences.dart';

import '../data/swing_store.dart';

class Goals {
  double tempoRatio, tempoTolPct, faceTolDeg;
  bool tempoConfirmed;
  double? speedTargetMph;
  Goals({this.tempoRatio = 3.0, this.tempoTolPct = 8.0, this.faceTolDeg = 2.0, this.tempoConfirmed = false, this.speedTargetMph});

  Map<String, dynamic> toJson() => {
        'tempo_ratio': tempoRatio, 'tempo_tol_pct': tempoTolPct, 'face_tol_deg': faceTolDeg,
        'tempo_confirmed': tempoConfirmed, 'speed_target_mph': speedTargetMph,
      };
  static Goals fromJson(Map<String, dynamic> j) => Goals(
        tempoRatio: (j['tempo_ratio'] as num?)?.toDouble() ?? 3.0,
        tempoTolPct: (j['tempo_tol_pct'] as num?)?.toDouble() ?? 8.0,
        faceTolDeg: (j['face_tol_deg'] as num?)?.toDouble() ?? 2.0,
        tempoConfirmed: j['tempo_confirmed'] as bool? ?? false,
        speedTargetMph: (j['speed_target_mph'] as num?)?.toDouble(),
      );
}

/// The Mac's Swing Lab address, if the build was given one (`--dart-define=SWINGLAB_MAC_URL=...`, so
/// no Mac name is written into the code); otherwise the player types it in Settings.
const defaultMacUrl = String.fromEnvironment('SWINGLAB_MAC_URL');

/// Phone-only preferences: appearance (device / light / dark), the goals, and where Swing Lab runs.
class Prefs {
  String appearance;          // device | light | dark
  Goals goals;
  String macUrl;              // https://<Mac>.local:8767/ (Swing Lab › Settings › Phone access), '' = none
  Prefs({this.appearance = 'device', Goals? goals, this.macUrl = defaultMacUrl}) : goals = goals ?? Goals();

  static const _key = 'prefs_v1';
  static Future<Prefs> load() async {
    final p = await SharedPreferences.getInstance();
    final s = p.getString(_key);
    if (s == null) return Prefs();
    final j = jsonDecode(s) as Map<String, dynamic>;
    return Prefs(appearance: j['appearance'] as String? ?? 'device',
        goals: Goals.fromJson((j['goals'] as Map<String, dynamic>?) ?? {}),
        macUrl: j['mac_url'] as String? ?? defaultMacUrl);
  }

  Future<void> save() async {
    final p = await SharedPreferences.getInstance();
    await p.setString(_key, jsonEncode({'appearance': appearance, 'goals': goals.toJson(), 'mac_url': macUrl}));
  }
}

String f0(double? v) => v == null ? '–' : v.toStringAsFixed(0);
String f1(double? v) => v == null ? '–' : v.toStringAsFixed(1);
String f2(double? v) => v == null ? '–' : v.toStringAsFixed(2);
String sg1(double? v) => v == null ? '–' : '${v > 0 ? '+' : ''}${v.toStringAsFixed(1)}';
String _fmtGoal(double v) => v == v.roundToDouble() ? v.toStringAsFixed(0) : '$v';

/// One goal row's content (goalrows.js evalMetric).
class Metric {
  final String key, name, text, unit, suffix;
  final String? status;               // good | warn | null
  final List<String> context;
  final bool has, experimental;
  const Metric(this.key, this.name, this.text, this.unit, this.suffix, this.status, this.context, this.has, {this.experimental = false});
}

double? _mean(Iterable<double?> xs) {
  final v = xs.whereType<double>().toList();
  return v.isEmpty ? null : v.reduce((a, b) => a + b) / v.length;
}

Metric metric(String k, SwingEntry x, Goals g, List<SwingEntry> day) {
  switch (k) {
    case 'speed':
      final v = x.speedMph, a = _mean(day.map((d) => d.speedMph));
      final st = g.speedTargetMph != null && v != null ? (v >= g.speedTargetMph! ? 'good' : 'warn') : null;
      return Metric(k, 'Club speed', f1(v), 'mph', '', v == null ? null : st,
          [if (g.speedTargetMph != null) 'goal ${_fmtGoal(g.speedTargetMph!)} mph', if (a != null) 'day avg ${f1(a)}'], v != null);
    case 'tempo':
      final v = x.tempoRatio;
      final st = v == null ? null : ((v / g.tempoRatio - 1).abs() * 100 <= g.tempoTolPct ? 'good' : 'warn');
      return Metric(k, 'Tempo', f2(v), ': 1', '', st,
          ['goal ${_fmtGoal(g.tempoRatio)} : 1 ±${_fmtGoal(g.tempoTolPct)} %${g.tempoConfirmed ? '' : ' (unconfirmed)'}'], v != null);
    case 'face':
      final v = x.faceDeg;
      final st = v == null ? null : (v.abs() <= g.faceTolDeg ? 'good' : 'warn');
      return Metric(k, 'Face at impact', v == null ? '–' : f1(v.abs()), '°',
          v == null ? '' : (v.abs() < 0.05 ? ' square' : v > 0 ? ' closed' : ' open'), st, ['goal ±${_fmtGoal(g.faceTolDeg)}°'], v != null);
    case 'strike':
      final v = x.values['v2_ball'];
      return Metric(k, 'Strike', v == 'yes' ? 'Ball' : v == 'no' ? 'Air' : '–', '', '', v == 'yes' ? 'good' : null,
          [v == 'yes' ? 'ball struck' : v == 'no' ? 'air swing' : 'not detected'], v != null);
    case 'loft':
      return Metric(k, 'Loft at address', f1(x.num('v2_address_loft_deg')), '°', '', null, ['face from vertical'], x.num('v2_address_loft_deg') != null);
    case 'lie':
      return Metric(k, 'Lie at address', f1(x.num('v2_address_lie_deg')), '°', '', null, ['shaft from level'], x.num('v2_address_lie_deg') != null);
    case 'shaft_lean':
      return Metric(k, 'Shaft lean', sg1(x.num('v2_shaft_lean_deg')), '°', '', null, ['at impact, + forward'], x.num('v2_shaft_lean_deg') != null);
    case 'dyn_loft':
      return Metric(k, 'Dynamic loft', f1(x.num('v2_dyn_loft_deg')), '°', '', null, ['at impact'], x.num('v2_dyn_loft_deg') != null);
    case 'backswing':
      return Metric(k, 'Backswing', f0(x.backMs), 'ms', '', null, ['takeaway to top'], x.backMs != null);
    case 'downswing':
      return Metric(k, 'Downswing', f0(x.downMs), 'ms', '', null, ['top to impact'], x.downMs != null);
    default:
      return Metric(k, k, '–', '', '', null, const [], false);
  }
}

const defaultRows = ['speed', 'tempo', 'face', 'strike'];

/// Tempo (and face, when measured) inside the goals (goalrows.js onGoal).
bool onGoal(SwingEntry x, Goals g) {
  final st = [metric('tempo', x, g, const []).status, if (x.faceDeg != null) metric('face', x, g, const []).status];
  return st.every((s) => s == 'good');
}

class Verdict {
  final String verdict, tip, rule;
  final bool estimate;
  const Verdict(this.verdict, this.tip, this.rule, this.estimate);
}

String? _healthProblem(SwingEntry s) {
  if ((s.num('gyro_clip_samples') ?? 0) > 0) return 'the gyro clipped';
  if ((s.num('bus_read_failures') ?? 0) > 0 || (s.num('i2c_read_failures') ?? 0) > 0) return 'sensor read failures';
  if ((s.num('v2_sensor_resets') ?? 0) > 0) return 'a sensor restart (check its power connection)';
  if ((s.num('v2_sample_gaps') ?? 0) > 0) return 'gaps in the samples';
  final cap = s.values['v2_capture'];
  if (cap != null && !cap.startsWith('ok')) return 'a short capture';
  return null;
}

/// tips.js verdict(): the first rule that applies gives the verdict and the tip.
Verdict verdict(SwingEntry s, Goals g, List<SwingEntry> day) {
  final tempo = s.tempoRatio, face = s.faceDeg, speed = s.speedMph;
  final h = _healthProblem(s);
  if (h != null) return Verdict('Check the club before the next swing.', 'The club reported $h on this swing.', 'health', false);
  if (tempo == null) {
    return const Verdict("Tempo wasn't found on this swing.", "The swing's timing couldn't be read; try the next one.", 'no-tempo', false);
  }
  if ((tempo / g.tempoRatio - 1).abs() * 100 > g.tempoTolPct) {
    return Verdict('Tempo off your goal.',
        'Next: tempo was ${tempo.toStringAsFixed(2)} : 1, ${tempo > g.tempoRatio ? 'a longer backswing' : 'a quicker backswing'} '
            'than your ${_fmtGoal(g.tempoRatio)} : 1 goal (±${_fmtGoal(g.tempoTolPct)} %).', 'tempo', true);
  }
  if (face != null && face.abs() > g.faceTolDeg) {
    return Verdict('Face off your goal at impact.',
        'Next: face was ${face.abs().toStringAsFixed(1)}° ${face > 0 ? 'closed' : 'open'} at impact, outside your ±${_fmtGoal(g.faceTolDeg)}° goal.',
        'face', true);
  }
  final ds = day.map((d) => d.speedMph).whereType<double>().toList();
  final daySpeed = ds.isEmpty ? null : ds.reduce((a, b) => a + b) / ds.length;
  if (speed != null && daySpeed != null && ds.length >= 3 && speed < daySpeed * 0.95) {
    return Verdict('Speed down on today.',
        'Next: club speed was ${speed.toStringAsFixed(1)} mph, ${((1 - speed / daySpeed) * 100).round()} % under today\'s average of ${daySpeed.toStringAsFixed(1)}.',
        'speed-drop', true);
  }
  // every v2 input is unchecked: no praise, just what was measured
  return Verdict(face != null ? 'Tempo and face inside your goals.' : 'Tempo inside your goal.', 'Next: same again.', 'on-goal', true);
}
