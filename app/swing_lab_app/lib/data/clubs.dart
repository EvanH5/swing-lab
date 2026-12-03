// Clubs: length, loft and lie per club, typical values until the player enters their own (the
// same table and rule as Swing Lab's Settings > Clubs, web/server.py CLUB_TYPICAL). The club's
// "hands to face" length goes to the board for its speed estimate (a): club length minus how far
// down the grip the hands are. Saved on the phone (shared_preferences).
import 'dart:convert';

import 'package:shared_preferences/shared_preferences.dart';

class ClubSpec {
  final String name;
  final double lengthIn, loftDeg, lieDeg;
  final bool yours;
  const ClubSpec(this.name, this.lengthIn, this.loftDeg, this.lieDeg, {this.yours = false});
}

const typicalClubs = <ClubSpec>[
  ClubSpec('Driver', 45.5, 10.5, 58.0), ClubSpec('3 Wood', 43.0, 15.0, 58.5), ClubSpec('5 Wood', 42.0, 18.0, 59.0),
  ClubSpec('3 Hybrid', 40.5, 19.0, 59.5), ClubSpec('4 Hybrid', 40.0, 22.0, 60.0),
  ClubSpec('4 Iron', 38.5, 21.0, 61.0), ClubSpec('5 Iron', 38.0, 24.0, 61.5), ClubSpec('6 Iron', 37.5, 27.0, 62.0),
  ClubSpec('7 Iron', 37.0, 31.0, 62.5), ClubSpec('8 Iron', 36.5, 35.0, 63.0), ClubSpec('9 Iron', 36.0, 40.0, 63.5),
  ClubSpec('Pitching Wedge', 35.75, 45.0, 64.0), ClubSpec('Approach Wedge', 35.5, 50.0, 64.0),
  ClubSpec('Sand Wedge', 35.25, 56.0, 64.0), ClubSpec('Lob Wedge', 35.0, 60.0, 64.0), ClubSpec('Putter', 34.0, 3.0, 70.0),
];
const handsDefaultIn = 4.0;

String clubKey(String c) => c.toLowerCase().replaceAll(RegExp(r'[^a-z0-9]+'), '');

class Clubs {
  final Map<String, Map<String, double>> own;   // key -> {length_in, loft_deg, lie_deg}
  double? handsIn;
  String current;
  int armTimeoutS;            // the club stays armed this long without a swing (10-600 s, default 60)

  Clubs({Map<String, Map<String, double>>? own, this.handsIn, this.current = '7 Iron', this.armTimeoutS = 60})
      : own = own ?? {};

  double get hands => handsIn ?? handsDefaultIn;

  ClubSpec spec(String club) {
    final k = clubKey(club);
    final typ = typicalClubs.firstWhere((c) => clubKey(c.name) == k, orElse: () => typicalClubs[12]);
    final o = own[k];
    if (o == null) return ClubSpec(typicalClubs.any((c) => clubKey(c.name) == k) ? typ.name : club, typ.lengthIn, typ.loftDeg, typ.lieDeg);
    return ClubSpec(club, o['length_in'] ?? typ.lengthIn, o['loft_deg'] ?? typ.loftDeg, o['lie_deg'] ?? typ.lieDeg, yours: true);
  }

  /// Hands to the face (m) for the board's speed (a), within the board's 0.3-1.3 m.
  double gripToFaceM(String club) => ((spec(club).lengthIn - hands) * 0.0254).clamp(0.3, 1.3);

  static const _key = 'clubs_v1';

  static Future<Clubs> load() async {
    final p = await SharedPreferences.getInstance();
    final s = p.getString(_key);
    if (s == null) return Clubs();
    final j = jsonDecode(s) as Map<String, dynamic>;
    return Clubs(
      own: (j['own'] as Map<String, dynamic>? ?? {}).map((k, v) =>
          MapEntry(k, (v as Map<String, dynamic>).map((a, b) => MapEntry(a, (b as num).toDouble())))),
      handsIn: (j['hands_in'] as num?)?.toDouble(),
      current: j['current'] as String? ?? '7 Iron',
      armTimeoutS: (j['arm_timeout_s'] as num?)?.toInt() ?? 60,
    );
  }

  Future<void> save() async {
    final p = await SharedPreferences.getInstance();
    await p.setString(_key, jsonEncode({'own': own, 'hands_in': handsIn, 'current': current, 'arm_timeout_s': armTimeoutS}));
  }
}
