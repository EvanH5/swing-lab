// The real radio: universal_ble (BSD-3, iOS + Android) behind BoardTransport. Everything above this
// file (protocol, storage, screens) is radio-independent and tested against board_sim.
import 'dart:async';
import 'dart:typed_data';

import 'package:universal_ble/universal_ble.dart';

import '../protocol/board.dart';

class BleTransport implements BoardTransport {
  final String deviceId;
  final String? name;
  @override
  int mtu = 23;
  @override
  bool connected = false;
  @override
  void Function(Channel, Uint8List)? onNotify;
  final _subs = <StreamSubscription>[];
  final _lost = Completer<void>();

  BleTransport._(this.deviceId, this.name);

  /// Completes when the connection drops.
  Future<void> get lost => _lost.future;

  /// Bluetooth on and allowed? Asks for permission the first time (Android 12+ and iOS).
  static Future<String?> ready() async {
    try {
      await UniversalBle.requestPermissions(withAndroidFineLocation: false);
    } catch (_) {
      // older Android: permissions come from the manifest
    }
    final s = await UniversalBle.getBluetoothAvailabilityState();
    return switch (s) {
      AvailabilityState.poweredOn => null,
      AvailabilityState.poweredOff => 'Bluetooth is off. Turn it on to reach the club.',
      AvailabilityState.unauthorized => 'Bluetooth isn\'t allowed for Swing Lab. Allow it in Settings.',
      AvailabilityState.unsupported => 'This phone has no Bluetooth Low Energy.',
      _ => null,
    };
  }

  /// The club in range (advertises the swing service or the name "GPP Club"), or null after [timeout].
  static Future<BleDevice?> findClub({Duration timeout = const Duration(seconds: 8)}) async {
    final found = Completer<BleDevice?>();
    final sub = UniversalBle.scanStream.listen((d) {
      final svc = d.services.map((s) => s.toLowerCase());
      if (!found.isCompleted && (svc.contains(serviceUuid) || (d.name ?? '').startsWith(deviceName))) {
        found.complete(d);
      }
    });
    try {
      await UniversalBle.startScan(scanFilter: ScanFilter(withServices: [serviceUuid]), skipDuplicates: true);
      return await found.future.timeout(timeout, onTimeout: () => null);
    } finally {
      await sub.cancel();
      try {
        await UniversalBle.stopScan();
      } catch (_) {}
    }
  }

  static Future<BleTransport> connect(BleDevice d) async {
    final t = BleTransport._(d.deviceId, d.name);
    await UniversalBle.connect(d.deviceId, timeout: const Duration(seconds: 15));
    t.connected = true;
    t._subs.add(UniversalBle.connectionStream(d.deviceId).listen((up) {
      if (!up) {
        t.connected = false;
        if (!t._lost.isCompleted) t._lost.complete();
      }
    }));
    await UniversalBle.discoverServices(d.deviceId);
    try {
      t.mtu = await UniversalBle.requestMtu(d.deviceId, 247); // the board sizes its chunks to this
    } catch (_) {
      t.mtu = 23;
    }
    for (final (uuid, ch) in [(statusUuid, Channel.status), (controlUuid, Channel.control), (dataUuid, Channel.data)]) {
      t._subs.add(UniversalBle.characteristicValueStream(d.deviceId, uuid, serviceId: serviceUuid)
          .listen((v) => t.onNotify?.call(ch, v)));
      await UniversalBle.subscribeNotifications(d.deviceId, serviceUuid, uuid);
    }
    return t;
  }

  @override
  Future<void> writeControl(Uint8List bytes) async {
    if (!connected) throw DisconnectedException('not connected');
    await UniversalBle.write(deviceId, serviceUuid, controlUuid, bytes);
  }

  @override
  Future<Uint8List> readStatus() => UniversalBle.read(deviceId, serviceUuid, statusUuid);

  Future<String> readInfo() async =>
      String.fromCharCodes(await UniversalBle.read(deviceId, serviceUuid, infoUuid));

  Future<void> close() async {
    for (final s in _subs) {
      await s.cancel();
    }
    if (connected) {
      try {
        await UniversalBle.disconnect(deviceId);
      } catch (_) {}
    }
    connected = false;
  }
}
