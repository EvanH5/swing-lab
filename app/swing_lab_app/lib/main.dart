// Swing Lab for the phone (iPhone and Android): connect to the club over Bluetooth, arm it, receive
// every swing (kept on the phone), and read it the way the Swing Lab website shows it. See app/README.md.
import 'dart:io';

import 'package:material_ui/material_ui.dart';
import 'package:path_provider/path_provider.dart';

import 'ble/ble_transport.dart';
import 'data/club_link.dart';
import 'data/clubs.dart';
import 'data/swing_store.dart';
import 'logic/goals.dart';
import 'protocol/record.dart';
import 'ui/shell.dart';
import 'ui/tokens.dart';
import 'web/mac_swing_lab.dart';

/// The real radio: find the club, connect, report its info.
Future<Connection?> bleConnector() async {
  final problem = await BleTransport.ready();
  if (problem != null) throw problem;
  final d = await BleTransport.findClub();
  if (d == null) return null;
  final t = await BleTransport.connect(d);
  final info = await t.readInfo();
  return (t, info, t.close, t.lost);
}

/// Developer screenshots only (`--dart-define=SWINGLAB_DEMO_DIR=<folder of .rec files>`, e.g. the
/// firmware tests' simulated swings): fills an empty phone with those swings, spread over the last hour.
const _demoDir = String.fromEnvironment('SWINGLAB_DEMO_DIR');

Future<void> _demo(SwingStore store) async {
  if (_demoDir.isEmpty || store.swings.isNotEmpty) return;
  final files = Directory(_demoDir).listSync().whereType<File>().where((f) => f.path.endsWith('.rec')).toList()
    ..sort((a, b) => a.path.compareTo(b.path));
  final now = DateTime.now();
  for (var i = 0; i < files.length; i++) {
    final rec = SwingRecord.parse(await files[i].readAsBytes());
    await store.add(rec, club: '7 Iron', time: now.subtract(Duration(minutes: (files.length - i) * 4)), timeSource: 'demo');
  }
}

Future<void> main() async {
  WidgetsFlutterBinding.ensureInitialized();
  final docs = await getApplicationDocumentsDirectory();
  final store = SwingStore(Directory('${docs.path}/swings'));
  await store.load();
  await _demo(store);
  final link = ClubLink(store: store, clubs: await Clubs.load(), connector: bleConnector);
  runApp(SwingLabApp(model: AppModel(link, await Prefs.load())));
}

class SwingLabApp extends StatefulWidget {
  final AppModel model;
  const SwingLabApp({super.key, required this.model});
  @override
  State<SwingLabApp> createState() => _SwingLabAppState();
}

class _SwingLabAppState extends State<SwingLabApp> with WidgetsBindingObserver {
  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState s) {
    // the app shutting down puts the club to sleep (user, 2026-11-26). If the phone kills the app
    // without warning, the club sleeps by itself 2 min after the connection ends.
    if (s == AppLifecycleState.detached) widget.model.link.stop();
  }

  @override
  void dispose() {
    WidgetsBinding.instance.removeObserver(this);
    widget.model.link.stop();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => ListenableBuilder(
        listenable: widget.model,
        builder: (context, _) => MaterialApp(
          title: 'Swing Lab',
          debugShowCheckedModeBanner: false,
          theme: swingTheme(Brightness.light),
          darkTheme: swingTheme(Brightness.dark),
          themeMode: switch (widget.model.prefs.appearance) {
            'light' => ThemeMode.light,
            'dark' => ThemeMode.dark,
            _ => ThemeMode.system,
          },
          home: _Home(model: widget.model),
        ),
      );
}

/// Swing Lab from the Mac when it can be reached (everything the website has, user 2026-11-26),
/// else the app's own club screens with a note saying why.
class _Home extends StatefulWidget {
  final AppModel model;
  const _Home({required this.model});
  @override
  State<_Home> createState() => _HomeState();
}

class _HomeState extends State<_Home> {
  String? why;                 // null: show the Mac's Swing Lab
  int attempt = 0;
  static const _demo = String.fromEnvironment('SWINGLAB_DEMO_PAGE');

  void _openMac() => setState(() {
        why = null;
        attempt++;
      });

  @override
  Widget build(BuildContext context) {
    final url = widget.model.prefs.macUrl.trim();
    if (url.isEmpty || _demo.isNotEmpty) {
      return Shell(model: widget.model, onOpenMac: url.isEmpty ? null : _openMac,
          notice: url.isEmpty && _demo.isEmpty ? 'Add your Mac\'s Swing Lab address in Settings to use Swing Lab here.' : null);
    }
    if (why != null) {
      return Shell(model: widget.model, onOpenMac: _openMac,
          notice: 'Swing Lab on your Mac isn\'t reachable ($why). Showing the club and the swings on this phone. '
              'On the Mac: Swing Lab running, Settings › Phone access on, same Wi-Fi.');
    }
    return MacSwingLab(key: ValueKey(attempt), url: url, onUnreachable: (w) => setState(() => why = w));
  }
}
