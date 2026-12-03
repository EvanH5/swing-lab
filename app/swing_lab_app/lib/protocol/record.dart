// Stored swing records and their Bluetooth chunks (protocol 1): a Dart port of
// logger/swing_record.py. Format: firmware/swing_lab_v2/src/swingcore/record.h.
//
// The board stores every swing as one record in flash first, then sends it in numbered chunks;
// the app reassembles them, asks again for missing chunks, checks the CRC, saves the record and
// only then acknowledges it (the board keeps it until then).
import 'dart:convert';
import 'dart:typed_data';

const recordMagic = 'GPS2';
const chunkHeader = 10;

class RecordException implements Exception {
  final String message;
  RecordException(this.message);
  @override
  String toString() => 'RecordException: $message';
}

/// CRC-32 (zlib / IEEE 802.3), as the board and Python's zlib.crc32.
int crc32(List<int> data, [int end = -1]) {
  final n = end < 0 ? data.length : end;
  var c = 0xFFFFFFFF;
  for (var i = 0; i < n; i++) {
    c = _crcTable[(c ^ data[i]) & 0xFF] ^ (c >> 8);
  }
  return (c ^ 0xFFFFFFFF) & 0xFFFFFFFF;
}

final List<int> _crcTable = List<int>.generate(256, (n) {
  var c = n;
  for (var k = 0; k < 8; k++) {
    c = (c & 1) != 0 ? 0xEDB88320 ^ (c >> 1) : c >> 1;
  }
  return c;
});

class SwingRecord {
  final int swingId, unixTime, uptimeMs, bootId, tempRaw;
  final double odrHz, gyroMdpsPerLsb, xlMgPerLsb, hgMgPerLsb;
  final bool ball, captureShort, tempoOk;
  final String summary;           // the USB report text: SWING_BEGIN ... SWING_END
  final List<List<int>> rows;     // t_us (from 0), gx, gy, gz, ax, ay, az, hx, hy, hz (counts)
  final Uint8List bytes;

  SwingRecord._(this.bytes, this.swingId, this.unixTime, this.uptimeMs, this.bootId, this.tempRaw, this.odrHz,
      this.gyroMdpsPerLsb, this.xlMgPerLsb, this.hgMgPerLsb, this.ball, this.captureShort, this.tempoOk,
      this.summary, this.rows);

  static SwingRecord parse(Uint8List data) {
    if (data.length < 68 || ascii.decode(data.sublist(0, 4), allowInvalid: true) != recordMagic) {
      throw RecordException('not a swing record');
    }
    final b = ByteData.sublistView(data);
    final fmt = b.getUint16(4, Endian.little), hsize = b.getUint16(6, Endian.little);
    final swingId = b.getUint32(8, Endian.little), unix = b.getUint32(12, Endian.little);
    final nrows = b.getUint32(16, Endian.little), slen = b.getUint32(20, Endian.little);
    if (fmt != 1) throw RecordException('record format $fmt not supported');
    final odr = b.getFloat32(24, Endian.little), gyro = b.getFloat32(28, Endian.little);
    final xl = b.getFloat32(32, Endian.little), hg = b.getFloat32(36, Endian.little);
    final temp = b.getInt16(40, Endian.little), flags = b.getUint16(42, Endian.little);
    final uptime = b.getUint32(44, Endian.little), boot = b.getUint32(48, Endian.little);
    final need = hsize + slen + 20 * nrows + 4;
    if (data.length != need) throw RecordException('record is ${data.length} bytes, header says $need');
    if (crc32(data, need - 4) != b.getUint32(need - 4, Endian.little)) throw RecordException('CRC mismatch');
    final summary = utf8.decode(data.sublist(hsize, hsize + slen));
    final rows = <List<int>>[];
    var p = hsize + slen, t = 0;
    for (var i = 0; i < nrows; i++) {
      final dt = b.getUint16(p, Endian.little);
      t = i == 0 ? 0 : t + dt;
      rows.add([t, for (var k = 0; k < 9; k++) b.getInt16(p + 2 + 2 * k, Endian.little)]);
      p += 20;
    }
    return SwingRecord._(data, swingId, unix, uptime, boot, temp, odr, gyro, xl, hg, (flags & 1) != 0,
        (flags & 2) != 0, (flags & 4) != 0, summary, rows);
  }

  /// The swing's numbers: '# key: value' lines of the summary (session_logger.parse_summary_line).
  Map<String, String> get values => parseSummary(summary);

  /// The v2 raw swing CSV (same as raw_NN.csv on the Mac).
  String rawCsv() {
    final out = StringBuffer()
      ..writeln('# odr_hz=${_g(odrHz)} gyro_mdps_per_lsb=${gyroMdpsPerLsb.toStringAsFixed(3)} '
          'xl_mg_per_lsb=${xlMgPerLsb.toStringAsFixed(4)} hg_mg_per_lsb=${hgMgPerLsb.toStringAsFixed(4)} '
          'temp_lsb_per_c=256 temp_offset_c=25')
      ..writeln('t_us,gx,gy,gz,ax,ay,az,hx,hy,hz,temp');
    for (final r in rows) {
      out.writeln([...r, tempRaw].join(','));
    }
    return out.toString();
  }

  static String _g(double v) => v == v.roundToDouble() ? v.toStringAsFixed(0) : v.toString();
}

/// '# key: value' summary lines -> {key: value}; xyz triples become key_x / _y / _z, '(...)'
/// notes are dropped, 'cfg:' lines give `cfg_k` (as logger/session_logger.py).
Map<String, String> parseSummary(String text) {
  final out = <String, String>{};
  for (final raw in const LineSplitter().convert(text)) {
    final line = raw.trimRight();
    if (!line.startsWith('#')) continue;
    final body = line.substring(1).trim();
    if (body.startsWith('cfg:')) {
      for (final part in body.substring(4).trim().split(RegExp(r'\s+'))) {
        final i = part.indexOf('=');
        if (i > 0) out['cfg_${part.substring(0, i)}'] = part.substring(i + 1);
      }
      continue;
    }
    if (body.startsWith('tempo: not computed')) {
      final i = body.indexOf('-');
      out['tempo_note'] = i >= 0 ? body.substring(i + 1).trim() : body;
      continue;
    }
    final c = body.indexOf(':');
    if (c < 0) continue;
    var key = body.substring(0, c).replaceAll(RegExp(r'\(.*?\)'), '').trim();
    final val = body.substring(c + 1).trim().replaceAll(RegExp(r'\s*\(.*?\)\s*$'), '');
    final parts = val.split(',').map((p) => p.trim()).toList();
    if (parts.length == 3) {
      if (key.endsWith('_xyz')) key = key.substring(0, key.length - 4);
      for (var i = 0; i < 3; i++) {
        out['${key}_${'xyz'[i]}'] = parts[i];
      }
    } else {
      out[key] = val;
    }
  }
  return out;
}

/// Collects the chunks of one record; chunks may arrive out of order or twice.
class Reassembler {
  int? swingId, total;
  final Map<int, Uint8List> parts = {};

  void feed(Uint8List chunk) {
    if (chunk.length < chunkHeader || chunk[0] != 1) throw RecordException('not a record chunk');
    final b = ByteData.sublistView(chunk);
    final proto = b.getUint8(1), id = b.getUint32(2, Endian.little);
    final seq = b.getUint16(6, Endian.little), tot = b.getUint16(8, Endian.little);
    if (proto != 1) throw RecordException('protocol $proto not supported');
    if (swingId == null) {
      swingId = id;
      total = tot;
    } else if (id != swingId) {
      throw RecordException('chunk of swing $id while receiving $swingId');
    }
    parts[seq] = Uint8List.fromList(chunk.sublist(chunkHeader));
  }

  List<int> missing() => total == null ? [] : [for (var i = 0; i < total!; i++) if (!parts.containsKey(i)) i];
  bool get complete => total != null && missing().isEmpty;

  Uint8List data() {
    if (!complete) throw RecordException('${missing().length} chunk(s) missing');
    final out = BytesBuilder(copy: false);
    for (var i = 0; i < total!; i++) {
      out.add(parts[i]!);
    }
    return out.toBytes();
  }
}
