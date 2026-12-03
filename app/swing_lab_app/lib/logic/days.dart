// Practice days, as on the website: swings grouped by the day they were made and numbered 1, 2, 3…
// in time order within that day ("Swing 3" is the third swing hit that day).
import '../data/swing_store.dart';

class DaySwing {
  final SwingEntry e;
  final int n;                 // number within the day
  final String day;            // yyyy-mm-dd (local)
  const DaySwing(this.e, this.n, this.day);
}

String dayKey(DateTime t) => '${t.year}-${t.month.toString().padLeft(2, '0')}-${t.day.toString().padLeft(2, '0')}';

/// Every swing (no dry runs) in time order with its day and number.
List<DaySwing> numbered(SwingStore store) {
  final list = store.swings.where((s) => !s.dryRun).toList()
    ..sort((a, b) => (a.time ?? DateTime(0)).compareTo(b.time ?? DateTime(0)));
  final out = <DaySwing>[];
  String? day;
  var n = 0;
  for (final e in list) {
    final d = dayKey(e.time ?? DateTime.now());
    n = d == day ? n + 1 : 1;
    day = d;
    out.add(DaySwing(e, n, d));
  }
  return out;
}

/// Days, newest first: (day, its swings in time order).
List<(String, List<DaySwing>)> byDay(SwingStore store) {
  final m = <String, List<DaySwing>>{};
  for (final s in numbered(store)) {
    (m[s.day] ??= []).add(s);
  }
  final keys = m.keys.toList()..sort((a, b) => b.compareTo(a));
  return [for (final k in keys) (k, m[k]!)];
}

const _wd = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'];
const _mo = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];

String dayTitle(String day) {
  final t = DateTime.parse(day);
  return '${_wd[t.weekday - 1]}, ${_mo[t.month - 1]} ${t.day}';
}

String shortDay(String day) {
  final t = DateTime.parse(day);
  return '${_mo[t.month - 1]} ${t.day}';
}

String clock(DateTime? t) {
  if (t == null) return '';
  final h = t.hour % 12 == 0 ? 12 : t.hour % 12;
  return '$h:${t.minute.toString().padLeft(2, '0')} ${t.hour < 12 ? 'AM' : 'PM'}';
}

/// The rate profile of a swing's report (t_ms,rate_dps rows) and its tempo events, for the curve.
(List<(double, double)>, double?, double?, double?) profileOf(String summary, Map<String, String> v) {
  final pts = <(double, double)>[];
  var on = false;
  for (final line in summary.split('\n')) {
    final l = line.trim();
    if (l.startsWith('t_ms,')) {
      on = true;
      continue;
    }
    if (!on) continue;
    if (l == 'SWING_END' || l.isEmpty || l.startsWith('#')) break;
    final p = l.split(',');
    if (p.length >= 2) {
      final a = double.tryParse(p[0]), b = double.tryParse(p[1]);
      if (a != null && b != null) pts.add((a, b));
    }
  }
  double? n(String k) => double.tryParse(v[k] ?? '');
  return (pts, n('tempo_start_ms'), n('tempo_top_ms'), n('tempo_peak_ms'));
}
