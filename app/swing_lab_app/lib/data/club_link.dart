// The connection to the club, for the screens: finds and connects (and reconnects after a drop),
// sets the club's clock and its settings (club name, hands-to-face length), fetches every swing it
// stored (saved on the phone, then acknowledged), follows its state (armed, swinging), arms /
// cancels, and when the player is done tells it to sleep (user, 2026-11-26: the program closing
// puts the club to sleep; its button wakes it). Same steps as the Mac's logger/ble_logger.py and
// web/blerec.py. The connector is swappable: the real radio (ble_transport.dart) or board_sim (tests).
import 'dart:async';

import 'package:flutter/foundation.dart';

import '../protocol/board.dart';
import '../protocol/record.dart';
import 'clubs.dart';
import 'swing_store.dart';

/// A connection: (transport, the board's info text, close, completes when the link drops), or null
/// when no club is in range.
typedef Connection = (BoardTransport, String, Future<void> Function(), Future<void>);
typedef Connector = Future<Connection?> Function();

enum LinkState { off, looking, connected }

class ClubLink extends ChangeNotifier {
  final SwingStore store;
  final Clubs clubs;
  final Connector connector;
  final Duration retry;

  LinkState state = LinkState.off;
  String message = '';
  BoardStatus? status;
  BoardClient? _board;
  SwingEntry? latest;
  String? receiving;           // "swing 12" while it comes in
  bool? slept;                 // after stop(): true asleep, false stays on (USB)
  bool _settingsDue = true;
  Completer<void>? _stop;
  Future<void>? _loop;

  ClubLink({required this.store, required this.clubs, required this.connector, this.retry = const Duration(seconds: 3)});

  bool get running => _loop != null;
  bool get armed => status?.state == 'armed' || status?.state == 'swinging';

  void _say(String m) {
    message = m;
    notifyListeners();
  }

  /// Start looking for the club and keep the connection up until [stop].
  void start() {
    if (_loop != null) return;
    _stop = Completer<void>();
    slept = null;
    _loop = _run().whenComplete(() {
      _loop = null;
      state = LinkState.off;
      notifyListeners();
    });
  }

  /// Done: tell the club to sleep (unless [sleep] is false) and disconnect.
  Future<void> stop({bool sleep = true}) async {
    if (_loop == null) return;
    _sleepOnStop = sleep;
    if (!_stop!.isCompleted) _stop!.complete();
    await _loop;
  }

  bool _sleepOnStop = true;

  Future<void> _run() async {
    var first = true;
    while (!_stop!.isCompleted) {
      state = LinkState.looking;
      _say(first ? 'Looking for the club…' : 'Reconnecting to the club…');
      first = false;
      Connection? conn;
      try {
        conn = await connector();
      } catch (e) {
        _say('$e');
      }
      if (conn == null) {
        await Future.any([_stop!.future, Future.delayed(retry)]);
        continue;
      }
      final (t, info, close, lost) = conn;
      try {
        await _session(t, info, lost);
      } on DisconnectedException catch (e) {
        _say('Connection lost ($e). Reconnecting…');
      } on BoardException catch (e) {
        _say('Club: $e');
      } catch (e) {
        _say('Connection lost ($e). Reconnecting…');
      } finally {
        await close();
      }
    }
  }

  Future<void> _session(BoardTransport t, String info, Future<void> lost) async {
    final b = _board == null ? BoardClient(t) : (_board!..attach(t));
    _board = b;
    state = LinkState.connected;
    _say('Connected');
    await b.syncTime();
    await _sendSettings();
    status = await b.refreshStatus();
    notifyListeners();
    await _sync();
    var dropped = false;
    unawaited(lost.then((_) => dropped = true));
    while (!_stop!.isCompleted && t.connected && !dropped) {
      if (b.newSwings.isNotEmpty) {
        b.newSwings.clear();
        await _sync();
        continue;
      }
      if (_settingsDue) await _sendSettings();
      if (!identical(status, b.status)) {
        status = b.status;
        notifyListeners();
      }
      await Future.any([b.changes.first, _stop!.future, lost, Future.delayed(const Duration(seconds: 1))]);
    }
    if (_stop!.isCompleted && t.connected && !dropped) {
      if (_sleepOnStop) {
        try {
          slept = await b.sleep();
          _say(slept! ? 'The club is going to sleep (press its button to wake it).' : 'The club stays on (it\'s on USB power).');
        } catch (_) {
          _say('The club sleeps by itself 2 min after the connection ends.');
        }
      }
    }
  }

  /// The club in use changed (or its specs, or the arm timeout): send the settings now or at the
  /// next connection.
  Future<void> setClub(String club) async {
    clubs.current = club;
    await clubs.save();
    _settingsDue = true;
    notifyListeners();
  }

  Future<void> _sendSettings() async {
    final b = _board;
    if (b == null) return;
    _settingsDue = false;
    try {
      final s = await b.getSettings();
      s
        ..club = clubs.current.length > 15 ? clubs.current.substring(0, 15) : clubs.current
        ..gripToFaceM = clubs.gripToFaceM(clubs.current)
        ..armTimeoutS = clubs.armTimeoutS.clamp(10, 600);
      await b.setSettings(s);
    } on BoardException catch (e) {
      _say('The club refused its settings: $e');
    }
  }

  Future<void> _sync() async {
    final b = _board!;
    final st = await b.refreshStatus();
    status = st;
    for (final s in await b.listSwings()) {
      if (s.acked) continue;
      if (store.has(s.id)) {
        await b.ack(s.id);                    // saved last time, the ack was lost
        continue;
      }
      receiving = 'swing ${s.id}';
      notifyListeners();
      final rec = await b.fetch(s.id);
      final (time, source) = swingTime(rec, st);
      latest = await store.add(rec, club: clubs.current, time: time, timeSource: source);
      await b.ack(s.id);
      receiving = null;
      notifyListeners();
    }
  }

  /// Arm (like the club's button), or cancel when armed.
  Future<String> armOrCancel() async {
    final b = _board;
    if (b == null || state != LinkState.connected) return 'The club isn\'t connected.';
    try {
      final st = await b.refreshStatus();
      status = st;
      notifyListeners();
      if (st.state == 'armed' || st.state == 'swinging') return await b.cancel() ? 'Cancelled.' : 'Nothing to cancel.';
      return await b.arm() ? 'Hold still…' : 'The club can\'t arm now.';
    } catch (e) {
      return 'No answer from the club ($e).';
    }
  }
}

/// When the swing was made: the club's clock once set, else from its uptime when it hasn't restarted
/// since (ble_logger.swing_time).
(DateTime?, String) swingTime(SwingRecord rec, BoardStatus? st) {
  if (rec.unixTime != 0) return (DateTime.fromMillisecondsSinceEpoch(rec.unixTime * 1000), 'club clock');
  if (st != null && st.bootId == rec.bootId && st.uptimeMs != null && st.uptimeMs! >= rec.uptimeMs) {
    return (st.readAt.subtract(Duration(milliseconds: st.uptimeMs! - rec.uptimeMs)), 'club uptime');
  }
  return (DateTime.now(), 'received');
}
