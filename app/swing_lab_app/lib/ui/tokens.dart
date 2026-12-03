// Swing Lab's design tokens, the same values as web/static/style.css (light and dark), so the app
// looks like the website: deep green top bar, cream page, serif numbers, gold accents.
import 'package:flutter/foundation.dart' show defaultTargetPlatform;
import 'package:material_ui/material_ui.dart';

@immutable
class SL extends ThemeExtension<SL> {
  final Color brand, brand2, onBrand, bg, panel, panel2, line, grid, ink, inkStrong, muted;
  final Color gold, goldInk, goldBg, good, goodBg, warn, warnBg, bad, badBg, link, btn, btnInk;
  final Color tipBg, tipInk, tabOn, phaseBack, phaseDown, curve, playhead, backInk, downInk;

  const SL({
    required this.brand, required this.brand2, required this.onBrand, required this.bg, required this.panel,
    required this.panel2, required this.line, required this.grid, required this.ink, required this.inkStrong,
    required this.muted, required this.gold, required this.goldInk, required this.goldBg, required this.good,
    required this.goodBg, required this.warn, required this.warnBg, required this.bad, required this.badBg,
    required this.link, required this.btn, required this.btnInk, required this.tipBg, required this.tipInk,
    required this.tabOn, required this.phaseBack, required this.phaseDown, required this.curve,
    required this.playhead, required this.backInk, required this.downInk,
  });

  static const light = SL(
    brand: Color(0xFF163A2B), brand2: Color(0xFF1F4A37), onBrand: Color(0xFFF7F3E8), bg: Color(0xFFF7F3E8),
    panel: Color(0xFFFFFDF7), panel2: Color(0xFFF1ECDF), line: Color(0xFFE2DCCB), grid: Color(0xFFECE6D6),
    ink: Color(0xFF1D241F), inkStrong: Color(0xFF163A2B), muted: Color(0xFF6B6A5E), gold: Color(0xFFC9A54A),
    goldInk: Color(0xFF7A5D14), goldBg: Color(0xFFF6ECD1), good: Color(0xFF276B47), goodBg: Color(0xFFE3EFE6),
    warn: Color(0xFF845511), warnBg: Color(0xFFF7EBD2), bad: Color(0xFFA0302A), badBg: Color(0xFFF6E1DD),
    link: Color(0xFF1F6A48), btn: Color(0xFF163A2B), btnInk: Color(0xFFFFFDF7), tipBg: Color(0xFFF3EAD2),
    tipInk: Color(0xFF5A430D), tabOn: Color(0xFF9C7A22), phaseBack: Color(0xFFDFE9E0), phaseDown: Color(0xFFF1E3BD),
    curve: Color(0xFF163A2B), playhead: Color(0xFFC0352B), backInk: Color(0xFF2F6B4F), downInk: Color(0xFF9A7420),
  );

  static const dark = SL(
    brand: Color(0xFF0F2A1F), brand2: Color(0xFF1A3D2D), onBrand: Color(0xFFF3ECD8), bg: Color(0xFF121714),
    panel: Color(0xFF1A201C), panel2: Color(0xFF222A25), line: Color(0xFF2C342F), grid: Color(0xFF252D28),
    ink: Color(0xFFECE8DC), inkStrong: Color(0xFFF3ECD8), muted: Color(0xFF9AA096), gold: Color(0xFFD6B45E),
    goldInk: Color(0xFFE2C477), goldBg: Color(0xFF3A3220), good: Color(0xFF7FC79B), goodBg: Color(0xFF1C3226),
    warn: Color(0xFFE3B35C), warnBg: Color(0xFF3A2E17), bad: Color(0xFFF08C80), badBg: Color(0xFF3D211E),
    link: Color(0xFF93D0AA), btn: Color(0xFF2C5C45), btnInk: Color(0xFFF3ECD8), tipBg: Color(0xFF3A3220),
    tipInk: Color(0xFFECD398), tabOn: Color(0xFFD6B45E), phaseBack: Color(0x247FC79B), phaseDown: Color(0x2BD6B45E),
    curve: Color(0xFFF3ECD8), playhead: Color(0xFFFF6B5E), backInk: Color(0xFF8FD0A8), downInk: Color(0xFFE0BF6A),
  );

  static SL of(BuildContext c) => Theme.of(c).extension<SL>()!;

  @override
  SL copyWith() => this;
  @override
  SL lerp(SL? other, double t) => t < 0.5 || other == null ? this : other;
}

/// The website's serif (ui-serif = New York on Apple devices; Georgia where that isn't reachable).
const serifFamily = 'New York';
const serifFallback = ['Georgia', 'Noto Serif', 'serif'];

TextStyle serif(double size, Color color, {FontWeight weight = FontWeight.w600, double? height}) => TextStyle(
      fontFamily: serifFamily, fontFamilyFallback: serifFallback, fontSize: size, fontWeight: weight, color: color, height: height);

ThemeData swingTheme(Brightness b) {
  final t = b == Brightness.dark ? SL.dark : SL.light;
  final scheme = ColorScheme.fromSeed(seedColor: SL.light.brand, brightness: b).copyWith(
    primary: t.btn, onPrimary: t.btnInk, secondary: t.gold, surface: t.bg, onSurface: t.ink, outline: t.line,
  );
  return ThemeData(
    colorScheme: scheme,
    useMaterial3: true,
    scaffoldBackgroundColor: t.bg,
    extensions: [t],
    dividerColor: t.line,
    textTheme: Typography.material2021(platform: defaultTargetPlatform).black.apply(bodyColor: t.ink, displayColor: t.ink)
        .copyWith(bodyMedium: TextStyle(fontSize: 15, height: 1.5, color: t.ink)),
    inputDecorationTheme: InputDecorationTheme(
      isDense: true,
      filled: true,
      fillColor: t.panel,
      border: OutlineInputBorder(borderRadius: BorderRadius.circular(8), borderSide: BorderSide(color: t.line)),
      enabledBorder: OutlineInputBorder(borderRadius: BorderRadius.circular(8), borderSide: BorderSide(color: t.line)),
      focusedBorder: OutlineInputBorder(borderRadius: BorderRadius.circular(8), borderSide: BorderSide(color: t.link, width: 1.6)),
      hintStyle: TextStyle(color: t.muted.withValues(alpha: 0.6)),
    ),
  );
}
