// Swings kept on the phone: every record the club sends is saved as it came (swing_<id>.rec, the
// same bytes the Mac's swing_record.py reads) plus a small index, BEFORE the club is told it may
// reuse the space (ack). The Mac can take them later (Swing Lab import, to come).
import 'dart:convert';
import 'dart:io';

import '../protocol/record.dart';

class SwingEntry {
  final int id;
  final DateTime? time;
  final String timeSource;          // board clock / received
  final String club;
  final Map<String, String> values; // the swing's numbers (summary)
  final String file;

  SwingEntry(this.id, this.time, this.timeSource, this.club, this.values, this.file);

  Map<String, dynamic> toJson() => {
        'id': id, 'time': time?.toIso8601String(), 'time_source': timeSource, 'club': club, 'values': values, 'file': file,
      };

  static SwingEntry fromJson(Map<String, dynamic> j) => SwingEntry(
        j['id'] as int,
        j['time'] == null ? null : DateTime.parse(j['time'] as String),
        j['time_source'] as String? ?? 'received',
        j['club'] as String? ?? '',
        Map<String, String>.from(j['values'] as Map),
        j['file'] as String,
      );

  double? num(String k) => double.tryParse(values[k] ?? '');
  double? get tempoRatio => num('v2_ratio_1ms') ?? num('tempo_ratio');
  double? get backMs => num('v2_backswing_1ms') ?? num('backswing_ms');
  double? get downMs => num('v2_downswing_1ms') ?? num('downswing_ms');
  double? get speedMph { final v = num('v2_speed_c_mps'); return v == null ? null : v * 2.23694; }
  double? get faceDeg => num('v2_face_deg');          // + closed (right-hander)
  bool? get ball => values['v2_ball'] == null ? null : values['v2_ball'] == 'yes';
  bool get dryRun => (values['fw'] ?? '').contains('dry run');
}

class SwingStore {
  final Directory dir;
  final List<SwingEntry> swings = [];

  SwingStore(this.dir);

  File get _index => File('${dir.path}/index.json');

  Future<void> load() async {
    await dir.create(recursive: true);
    swings.clear();
    if (await _index.exists()) {
      final j = jsonDecode(await _index.readAsString()) as List<dynamic>;
      swings.addAll(j.map((e) => SwingEntry.fromJson(e as Map<String, dynamic>)));
    }
  }

  bool has(int id) => swings.any((s) => s.id == id);

  /// Saves a record (file first, then the index) and returns its entry.
  Future<SwingEntry> add(SwingRecord rec, {required String club, DateTime? time, String timeSource = 'received'}) async {
    final name = 'swing_${rec.swingId}.rec';
    final f = File('${dir.path}/$name');
    await f.writeAsBytes(rec.bytes, flush: true);
    final e = SwingEntry(rec.swingId, time, timeSource, club, rec.values, name);
    swings.removeWhere((s) => s.id == rec.swingId);
    swings.add(e);
    final tmp = File('${_index.path}.part');
    await tmp.writeAsString(jsonEncode(swings.map((s) => s.toJson()).toList()), flush: true);
    await tmp.rename(_index.path);
    return e;
  }

  /// Newest first, without the board's dry runs.
  List<SwingEntry> get list => swings.where((s) => !s.dryRun).toList().reversed.toList();

  Future<SwingRecord> record(SwingEntry e) async => SwingRecord.parse(await File('${dir.path}/${e.file}').readAsBytes());
}
