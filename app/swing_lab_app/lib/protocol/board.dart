// The club's Bluetooth protocol (version 1): a Dart port of logger/ble_logger.py's BoardClient.
// Protocol: firmware/swing_lab_v2/src/swingcore/link.h. The transport (the real radio, or
// board_sim in tests) is behind [BoardTransport], so the protocol code is the same everywhere.
import 'dart:async';
import 'dart:convert';
import 'dart:typed_data';

import 'record.dart';

// GATT UUIDs (firmware/swing_lab_v2/src/hw/ble_link.h)
const serviceUuid = '6a4e0001-8f3b-4c2a-9d7e-5b1c2f3a4d50';
const infoUuid = '6a4e0002-8f3b-4c2a-9d7e-5b1c2f3a4d50';
const statusUuid = '6a4e0003-8f3b-4c2a-9d7e-5b1c2f3a4d50';
const controlUuid = '6a4e0004-8f3b-4c2a-9d7e-5b1c2f3a4d50';
const dataUuid = '6a4e0005-8f3b-4c2a-9d7e-5b1c2f3a4d50';
const deviceName = 'GPP Club';

const payloadMax = 234, payloadMin = 54;
const _states = ['idle', 'armed', 'swinging', 'saving', 'error'];
const _errors = {
  1: 'unknown request',
  2: 'bad length',
  3: 'unknown swing',
  4: 'flash error',
  5: "chunk size doesn't fit the connection",
};
const _settingsErrors = [
  'ok', 'too short', 'unknown version', 'grip_to_face_m outside 0.3-1.3', 'grip_speed_mps outside 0-15',
  'sensor_to_face_m outside +/-0.2', 'trigger_dps outside 200-1500', 'club name longer than 15 bytes',
  'arm_timeout_s outside 10-600',
];

class BoardException implements Exception {
  final String message;
  BoardException(this.message);
  @override
  String toString() => message;
}

class DisconnectedException implements Exception {
  final String message;
  DisconnectedException(this.message);
  @override
  String toString() => message;
}

enum Channel { status, control, data }

/// What BoardClient needs from a connection.
abstract class BoardTransport {
  int get mtu;
  bool get connected;
  Future<void> writeControl(Uint8List bytes);
  Future<Uint8List> readStatus();
  /// Set by BoardClient: notifications from the board.
  void Function(Channel channel, Uint8List data)? onNotify;
}

/// Record bytes per chunk for a connection's ATT MTU (notification = MTU - 3).
int chunkPayload(int mtu) => (mtu - 3 - chunkHeader).clamp(payloadMin, payloadMax);

class BoardStatus {
  final int proto, stored, unsent, newestId, dropped;
  final String state;
  final int? batteryPct, batteryMv, uptimeMs, bootId;
  final bool charging, lowBattery, clockSynced, sensorError, flashError, storeFull;
  final double? tempC;
  final DateTime readAt;

  BoardStatus._(this.proto, this.state, this.batteryPct, this.batteryMv, this.charging, this.lowBattery,
      this.clockSynced, this.sensorError, this.flashError, this.storeFull, this.stored, this.unsent,
      this.newestId, this.dropped, this.tempC, this.uptimeMs, this.bootId, this.readAt);

  static BoardStatus parse(Uint8List b) {
    final d = ByteData.sublistView(b);
    final state = d.getUint8(1), pct = d.getUint8(2), flags = d.getUint8(3);
    final temp = d.getInt16(18, Endian.little);
    final mv = d.getUint16(4, Endian.little);
    return BoardStatus._(
      d.getUint8(0),
      state < _states.length ? _states[state] : '$state',
      pct == 255 ? null : pct,
      mv == 0 ? null : mv,
      (flags & 1) != 0, (flags & 2) != 0, (flags & 4) != 0, (flags & 8) != 0, (flags & 16) != 0, (flags & 32) != 0,
      d.getUint16(6, Endian.little), d.getUint16(8, Endian.little),
      d.getUint32(10, Endian.little), d.getUint32(14, Endian.little),
      temp == 0x7FFF ? null : temp / 10,
      b.length >= 28 ? d.getUint32(20, Endian.little) : null,
      b.length >= 28 ? d.getUint32(24, Endian.little) : null,
      DateTime.now(),
    );
  }
}

class BoardSettings {
  double gripToFaceM, gripSpeedMps, triggerDps;
  List<double> sensorToFaceM;
  String club;
  int armTimeoutS;            // how long the club stays armed without a swing (sketch 0.5.6+; 10-600 s)

  BoardSettings({this.gripToFaceM = 0.89, this.gripSpeedMps = 6.2, this.triggerDps = 600,
      List<double>? sensorToFaceM, this.club = '', this.armTimeoutS = 60})
      : sensorToFaceM = sensorToFaceM ?? [0, 0, 0];

  Uint8List encode() {
    final b = ByteData(48);
    b.setUint16(0, 1, Endian.little);
    b.setUint16(2, 48, Endian.little);
    b.setFloat32(4, gripToFaceM, Endian.little);
    b.setFloat32(8, gripSpeedMps, Endian.little);
    for (var i = 0; i < 3; i++) {
      b.setFloat32(12 + 4 * i, sensorToFaceM[i], Endian.little);
    }
    b.setFloat32(24, triggerDps, Endian.little);
    final name = utf8.encode(club);
    final n = name.length > 15 ? 15 : name.length;
    for (var i = 0; i < n; i++) {
      b.setUint8(28 + i, name[i]);
    }
    b.setUint16(44, armTimeoutS, Endian.little);
    return b.buffer.asUint8List();
  }

  static BoardSettings decode(Uint8List bytes) {
    final b = ByteData.sublistView(bytes);
    double r(int o, int places) => double.parse(b.getFloat32(o, Endian.little).toStringAsFixed(places));
    final nameBytes = bytes.sublist(28, 44);
    final end = nameBytes.indexOf(0);
    return BoardSettings(
      gripToFaceM: r(4, 4),
      gripSpeedMps: r(8, 3),
      sensorToFaceM: [r(12, 4), r(16, 4), r(20, 4)],
      triggerDps: r(24, 1),
      club: utf8.decode(end < 0 ? nameBytes : nameBytes.sublist(0, end), allowMalformed: true),
      armTimeoutS: b.getUint16(44, Endian.little) == 0 ? 60 : b.getUint16(44, Endian.little), // 0 = before 0.5.6: 60 s
    );
  }
}

class StoredSwing {
  final int id, bytes;
  final bool acked;
  StoredSwing(this.id, this.bytes, this.acked);
}

class BoardClient {
  BoardTransport t;
  BoardStatus? status;
  final List<int> newSwings = [];                  // ids announced by the board (event A0)
  final _changes = StreamController<void>.broadcast();
  StreamController<Uint8List> _resp = StreamController<Uint8List>();
  late StreamIterator<Uint8List> _respIt;
  final Map<int, (Reassembler, int)> _partial = {}; // swing id -> (chunks so far, payload); kept across reconnects
  Reassembler? _current;

  BoardClient(this.t) {
    t.onNotify = _onNotify;
    _respIt = StreamIterator(_resp.stream);
  }

  /// A new swing announced or the status changed.
  Stream<void> get changes => _changes.stream;

  /// A new connection after a drop: keeps the half-received swings.
  void attach(BoardTransport transport) {
    t = transport;
    t.onNotify = _onNotify;
    _resp.close();
    _resp = StreamController<Uint8List>();
    _respIt = StreamIterator(_resp.stream);
  }

  void _onNotify(Channel ch, Uint8List data) {
    switch (ch) {
      case Channel.status:
        status = BoardStatus.parse(data);
        _changes.add(null);
      case Channel.data:
        if (_current != null && data.length >= chunkHeader) {
          try {
            _current!.feed(data);
          } on RecordException {
            // a chunk of another swing (stale): ignore
          }
        }
      case Channel.control:
        if (data.isEmpty) return;
        if (data[0] == 0xA0) {
          newSwings.add(ByteData.sublistView(data).getUint32(1, Endian.little));
          _changes.add(null);
        } else {
          _resp.add(data);
        }
    }
  }

  Future<Uint8List?> _next(Duration wait) async {
    try {
      if (await _respIt.moveNext().timeout(wait)) return _respIt.current;
    } on TimeoutException {
      // the iterator can't be reused after a timeout: start a fresh one
      _resp.close();
      _resp = StreamController<Uint8List>();
      _respIt = StreamIterator(_resp.stream);
    }
    return null;
  }

  /// Sends a request and waits for the answer with [op] (or an error answer `FF request code`).
  Future<Uint8List> request(Uint8List payload, int op, {Duration timeout = const Duration(seconds: 5)}) async {
    _drain();
    await t.writeControl(payload);
    final end = DateTime.now().add(timeout);
    while (true) {
      final left = end.difference(DateTime.now());
      if (left <= Duration.zero || !t.connected) {
        throw DisconnectedException('no answer to request ${payload[0].toRadixString(16).padLeft(2, '0')}');
      }
      final r = await _next(left < const Duration(milliseconds: 500) ? left : const Duration(milliseconds: 500));
      if (r == null) continue;
      if (r[0] == 0xFF && r.length >= 3 && r[1] == payload[0]) {
        throw BoardException('request ${payload[0].toRadixString(16).padLeft(2, '0')}: ${_errors[r[2]] ?? r[2]}');
      }
      if (r[0] == op) return r;
    }
  }

  void _drain() {
    // answers that came in before this request belong to an earlier one: drop them
    _resp.close();
    _resp = StreamController<Uint8List>();
    _respIt = StreamIterator(_resp.stream);
  }

  static Uint8List _u8(List<int> b) => Uint8List.fromList(b);
  static Uint8List _opU32(int op, int v) {
    final b = ByteData(5)..setUint8(0, op)..setUint32(1, v, Endian.little);
    return b.buffer.asUint8List();
  }

  Future<void> syncTime([DateTime? now]) async {
    final unix = ((now ?? DateTime.now()).millisecondsSinceEpoch / 1000).floor();
    await request(_opU32(0x05, unix), 0x85);
  }

  /// Every swing on the board, oldest first.
  Future<List<StoredSwing>> listSwings() async {
    _drain();
    await t.writeControl(_u8([0x01]));
    final out = <StoredSwing>[];
    final end = DateTime.now().add(const Duration(seconds: 5));
    while (true) {
      if (DateTime.now().isAfter(end) || !t.connected) throw DisconnectedException('no answer to LIST');
      final r = await _next(const Duration(milliseconds: 500));
      if (r == null || r[0] != 0x81) continue;
      final d = ByteData.sublistView(r);
      final part = r[1], parts = r[2], k = r[3];
      for (var j = 0; j < k; j++) {
        final o = 4 + 9 * j;
        out.add(StoredSwing(d.getUint32(o, Endian.little), d.getUint32(o + 4, Endian.little), (r[o + 8] & 1) != 0));
      }
      if (part + 1 >= parts) return out;
    }
  }

  /// The swing's record, CRC-checked. Resumes a swing interrupted by a disconnect.
  Future<SwingRecord> fetch(int swingId, {int rounds = 6}) async {
    var entry = _partial[swingId] ?? (Reassembler(), chunkPayload(t.mtu));
    if (entry.$2 + 3 + chunkHeader > t.mtu) entry = (Reassembler(), chunkPayload(t.mtu)); // smaller MTU now
    _partial[swingId] = entry;
    final (r, payload) = entry;
    _current = r;
    try {
      for (var round = 0; round < rounds; round++) {
        if (r.total == null) {
          final req = ByteData(9)
            ..setUint8(0, 0x02)
            ..setUint32(1, swingId, Endian.little)
            ..setUint16(5, payload, Endian.little)
            ..setUint16(7, 0, Endian.little);
          final done = await request(req.buffer.asUint8List(), 0x82, timeout: const Duration(seconds: 45));
          final total = ByteData.sublistView(done).getUint16(5, Endian.little);
          if (r.total == null && total > 0) continue; // nothing arrived at all: ask again
        }
        final missing = r.missing();
        if (missing.isEmpty) break;
        for (var i = 0; i < missing.length; i += 100) {
          final part = missing.sublist(i, i + 100 > missing.length ? missing.length : i + 100);
          final req = ByteData(8 + 2 * part.length)
            ..setUint8(0, 0x03)
            ..setUint32(1, swingId, Endian.little)
            ..setUint16(5, payload, Endian.little)
            ..setUint8(7, part.length);
          for (var j = 0; j < part.length; j++) {
            req.setUint16(8 + 2 * j, part[j], Endian.little);
          }
          await request(req.buffer.asUint8List(), 0x83,
              timeout: Duration(milliseconds: 10000 + 50 * part.length));
        }
      }
      if (!r.complete) throw DisconnectedException('swing $swingId: ${r.missing().length} chunk(s) still missing');
      final rec = SwingRecord.parse(r.data()); // throws RecordException on a bad CRC
      _partial.remove(swingId);
      return rec;
    } on RecordException {
      _partial.remove(swingId); // damaged: fetch it from scratch next time
      rethrow;
    } finally {
      _current = null;
    }
  }

  /// How many chunks of a swing have arrived so far (after a drop).
  int partialChunks(int swingId) => _partial[swingId]?.$1.parts.length ?? 0;

  Future<void> ack(int swingId) async {
    final r = await request(_opU32(0x04, swingId), 0x84);
    if (r[5] != 0) throw BoardException('ack of swing $swingId: ${_errors[r[5]] ?? r[5]}');
  }

  Future<BoardSettings> getSettings() async => BoardSettings.decode((await request(_u8([0x07]), 0x87)).sublist(1));

  Future<BoardSettings> setSettings(BoardSettings s) async {
    final r = await request(Uint8List.fromList([0x06, ...s.encode()]), 0x86);
    if (r[1] != 0) {
      throw BoardException('settings refused: ${r[1] < _settingsErrors.length ? _settingsErrors[r[1]] : 'flash error ${r[1]}'}');
    }
    return BoardSettings.decode(r.sublist(2));
  }

  Future<bool> arm() async => (await request(_u8([0x08]), 0x88))[1] == 0;
  Future<bool> cancel() async => (await request(_u8([0x09]), 0x89))[1] == 0;

  /// The app is closing: the board goes to sleep (true) or stays on because it's on USB power (false).
  Future<bool> sleep() async => (await request(_u8([0x0C]), 0x8C))[1] == 0;

  Future<BoardStatus> refreshStatus() async {
    status = BoardStatus.parse(await t.readStatus());
    return status!;
  }
}
