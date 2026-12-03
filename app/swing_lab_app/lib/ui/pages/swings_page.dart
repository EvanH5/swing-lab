// Swings: every practice day, newest first, each with its swings (as the website's Swings page).
import 'package:material_ui/material_ui.dart';

import '../../logic/days.dart';
import '../../logic/goals.dart';
import '../shell.dart';
import '../tokens.dart';
import '../widgets.dart';
import 'today_page.dart';

class SwingsPage extends StatefulWidget {
  final AppModel model;
  const SwingsPage({super.key, required this.model});
  @override
  State<SwingsPage> createState() => _SwingsPageState();
}

class _SwingsPageState extends State<SwingsPage> {
  final open = <String>{};

  @override
  Widget build(BuildContext context) {
    return ListenableBuilder(
      listenable: Listenable.merge([widget.model, widget.model.link]),
      builder: (context, _) {
        final t = SL.of(context);
        final days = byDay(widget.model.link.store);
        if (days.isNotEmpty && open.isEmpty) open.add(days.first.$1);
        final g = widget.model.prefs.goals;
        return ListView(padding: const EdgeInsets.fromLTRB(16, 20, 16, 32), children: [
          const PageHead('Swings',
              lede: 'Every practice day, newest first. Swings are numbered in the order you hit them that day.'),
          if (days.isEmpty) SLCard(child: Text('No swings on this phone yet.', style: TextStyle(color: t.muted))),
          if (days.isNotEmpty)
            SLCard(
              padding: const EdgeInsets.fromLTRB(18, 6, 18, 8),
              child: Column(children: [
                for (final (i, (day, swings)) in days.indexed) ...[
                  if (i > 0) Divider(color: t.line, height: 1),
                  InkWell(
                    onTap: () => setState(() => open.contains(day) ? open.remove(day) : open.add(day)),
                    child: Padding(
                      padding: const EdgeInsets.symmetric(vertical: 12),
                      child: Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
                        Padding(
                          padding: const EdgeInsets.only(top: 3, right: 8),
                          child: Icon(open.contains(day) ? Icons.expand_more : Icons.chevron_right, size: 20, color: t.ink),
                        ),
                        Expanded(child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                          Text(dayTitle(day), style: serif(19, t.inkStrong)),
                          Text(
                              '${swings.length} swing${swings.length == 1 ? '' : 's'} · '
                              '${swings.where((s) => onGoal(s.e, g)).length} on goal · ${swings.map((s) => s.e.club).toSet().join(', ')}',
                              style: TextStyle(fontSize: 13, color: t.muted)),
                        ])),
                      ]),
                    ),
                  ),
                  if (open.contains(day))
                    for (final s in swings) SwingListRow(model: widget.model, s: s, all: swings),
                ],
              ]),
            ),
        ]);
      },
    );
  }
}
