// The frame around every page, as on the website at phone width: green top bar (flag + "Swing
// Lab" wordmark, settings gear) and the bottom tab bar (Today, Swings, Progress, Club).
import 'package:flutter/services.dart';
import 'package:material_ui/material_ui.dart';

import '../data/club_link.dart';
import '../logic/days.dart';
import '../logic/goals.dart';
import 'icons.dart';
import 'pages/club_page.dart';
import 'pages/progress_page.dart';
import 'pages/settings_page.dart';
import 'pages/swing_page.dart';
import 'pages/swings_page.dart';
import 'pages/today_page.dart';
import 'tokens.dart';

/// What every page needs: the club link (swings, clubs) and the phone's preferences.
class AppModel extends ChangeNotifier {
  final ClubLink link;
  final Prefs prefs;
  AppModel(this.link, this.prefs);
  Future<void> savePrefs() async {
    await prefs.save();
    notifyListeners();
  }
}

PreferredSizeWidget topBar(BuildContext context, {bool back = false, VoidCallback? onGear, VoidCallback? onMac}) {
  final t = SL.of(context);
  return AppBar(
    backgroundColor: t.brand,
    foregroundColor: t.onBrand,
    systemOverlayStyle: SystemUiOverlayStyle.light,
    elevation: 0,
    scrolledUnderElevation: 0,
    automaticallyImplyLeading: back,
    titleSpacing: back ? 0 : 16,
    title: Row(children: [
      SLIconView(SLIcon.flag, color: t.gold, size: 22, filledFlag: true),
      const SizedBox(width: 8),
      Text('Swing Lab', style: serif(21, t.onBrand)),
    ]),
    actions: [
      if (onMac != null)
        IconButton(
          tooltip: 'Swing Lab on the Mac',
          onPressed: onMac,
          icon: Icon(Icons.laptop_mac_outlined, color: t.onBrand, size: 22),
        ),
      if (onGear != null)
        IconButton(
          tooltip: 'Settings',
          onPressed: onGear,
          icon: SLIconView(SLIcon.gear, color: t.onBrand, size: 22),
        ),
      const SizedBox(width: 6),
    ],
  );
}

/// The app's own screens: the club over Bluetooth and the swings on this phone. Shown when Swing Lab
/// on the Mac can't be reached ([notice] says why; [onOpenMac] tries the Mac again).
class Shell extends StatefulWidget {
  final AppModel model;
  final String? notice;
  final VoidCallback? onOpenMac;
  const Shell({super.key, required this.model, this.notice, this.onOpenMac});
  @override
  State<Shell> createState() => _ShellState();
}

/// Developer screenshots only (`--dart-define=SWINGLAB_DEMO_PAGE=today|swings|progress|club|swing|settings`).
const _demoPage = String.fromEnvironment('SWINGLAB_DEMO_PAGE');

class _ShellState extends State<Shell> {
  int tab = const {'swings': 1, 'progress': 2, 'club': 3}[_demoPage] ?? 0;

  @override
  void initState() {
    super.initState();
    if (_demoPage == 'settings') WidgetsBinding.instance.addPostFrameCallback((_) => openSettings());
    if (_demoPage == 'swing') {
      WidgetsBinding.instance.addPostFrameCallback((_) {
        final all = numbered(widget.model.link.store);
        if (all.isNotEmpty) openSwing(context, widget.model, all.last);
      });
    }
  }

  void openSettings() => Navigator.of(context).push(MaterialPageRoute(builder: (_) => SettingsPage(model: widget.model)));

  @override
  Widget build(BuildContext context) {
    final t = SL.of(context);
    final m = widget.model;
    final pages = [
      TodayPage(model: m, goTab: (i) => setState(() => tab = i)),
      SwingsPage(model: m),
      ProgressPage(model: m),
      ClubPage(model: m),
    ];
    const tabs = [(SLIcon.flag, 'Today'), (SLIcon.list, 'Swings'), (SLIcon.chart, 'Progress'), (SLIcon.club, 'Club')];
    return Scaffold(
      appBar: topBar(context, onGear: openSettings, onMac: widget.onOpenMac),
      body: Column(children: [
        if (widget.notice != null)
          Container(
            width: double.infinity,
            color: t.warnBg,
            padding: const EdgeInsets.fromLTRB(16, 10, 16, 10),
            child: Row(children: [
              Expanded(child: Text(widget.notice!, style: TextStyle(fontSize: 13, color: t.warn))),
              if (widget.onOpenMac != null)
                TextButton(onPressed: widget.onOpenMac, child: Text('Try again', style: TextStyle(color: t.link, fontWeight: FontWeight.w600))),
            ]),
          ),
        Expanded(child: pages[tab]),
      ]),
      bottomNavigationBar: Container(
        decoration: BoxDecoration(color: t.panel, border: Border(top: BorderSide(color: t.line))),
        child: SafeArea(
          top: false,
          child: SizedBox(
            height: 58,
            child: Row(children: [
              for (var i = 0; i < tabs.length; i++)
                Expanded(
                  child: InkWell(
                    onTap: () => setState(() => tab = i),
                    child: Semantics(
                      selected: tab == i,
                      button: true,
                      child: Column(mainAxisAlignment: MainAxisAlignment.center, children: [
                        SLIconView(tabs[i].$1, color: tab == i ? t.tabOn : t.muted, size: 24),
                        const SizedBox(height: 3),
                        Text(tabs[i].$2,
                            style: TextStyle(fontSize: 11, fontWeight: FontWeight.w600, color: tab == i ? t.inkStrong : t.muted)),
                      ]),
                    ),
                  ),
                ),
            ]),
          ),
        ),
      ),
    );
  }
}
