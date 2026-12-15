import 'package:flutter/material.dart';

import '../state/controller.dart';

/// Fonts bundled in this package must be referenced with the package prefix.
class JFonts {
  static const display = 'packages/jarvis_core/Orbitron';
  static const body = 'packages/jarvis_core/Rajdhani';
}

class JColors {
  static const bg = Color(0xFF02050C);
  static const navy = Color(0xFF071226);
  static const panel = Color(0x1A5FD4FF);
  static const panelBorder = Color(0x3355E6FF);
  static const cyan = Color(0xFF21E6FF);
  static const electric = Color(0xFF2F7BFF);
  static const text = Color(0xFFDDF6FF);
  static const dim = Color(0xFF7FA3B8);
  static const danger = Color(0xFFFF4D6A);
  static const ok = Color(0xFF3DFFB0);
  static const amber = Color(0xFFFFC14D);

  static Color forState(AssistantState s) => switch (s) {
        AssistantState.idle => cyan,
        AssistantState.listening => ok,
        AssistantState.thinking => electric,
        AssistantState.speaking => const Color(0xFF8A7BFF),
        AssistantState.executing => amber,
        AssistantState.error => danger,
      };
}

ThemeData jarvisTheme() {
  const body = JFonts.body;
  final base = ThemeData(brightness: Brightness.dark, useMaterial3: true, fontFamily: body);
  return base.copyWith(
    scaffoldBackgroundColor: JColors.bg,
    colorScheme: const ColorScheme.dark(
      primary: JColors.cyan,
      secondary: JColors.electric,
      surface: JColors.navy,
      error: JColors.danger,
      onPrimary: Colors.black,
      onSurface: JColors.text,
    ),
    textTheme: base.textTheme.apply(bodyColor: JColors.text, displayColor: JColors.text, fontFamily: body).copyWith(
          titleLarge: const TextStyle(fontFamily: JFonts.display, fontWeight: FontWeight.w700, letterSpacing: 2, fontSize: 18),
          titleMedium: const TextStyle(fontFamily: JFonts.display, fontWeight: FontWeight.w500, letterSpacing: 1.5, fontSize: 13),
          bodyLarge: const TextStyle(fontFamily: JFonts.body, fontSize: 18, height: 1.35),
          bodyMedium: const TextStyle(fontFamily: JFonts.body, fontSize: 16.5, height: 1.35),
        ),
    inputDecorationTheme: InputDecorationTheme(
      filled: true,
      fillColor: const Color(0x14000000),
      hintStyle: const TextStyle(color: JColors.dim),
      labelStyle: const TextStyle(color: JColors.dim),
      border: OutlineInputBorder(borderRadius: BorderRadius.circular(14), borderSide: const BorderSide(color: JColors.panelBorder)),
      enabledBorder:
          OutlineInputBorder(borderRadius: BorderRadius.circular(14), borderSide: const BorderSide(color: JColors.panelBorder)),
      focusedBorder: OutlineInputBorder(borderRadius: BorderRadius.circular(14), borderSide: const BorderSide(color: JColors.cyan)),
      contentPadding: const EdgeInsets.symmetric(horizontal: 16, vertical: 14),
    ),
    filledButtonTheme: FilledButtonThemeData(
      style: FilledButton.styleFrom(
        backgroundColor: JColors.cyan,
        foregroundColor: Colors.black,
        textStyle: const TextStyle(fontFamily: JFonts.display, fontWeight: FontWeight.w700, letterSpacing: 1.5),
        shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(14)),
        padding: const EdgeInsets.symmetric(horizontal: 22, vertical: 16),
      ),
    ),
    textButtonTheme: TextButtonThemeData(style: TextButton.styleFrom(foregroundColor: JColors.cyan)),
    dialogTheme: DialogThemeData(
      backgroundColor: JColors.navy,
      shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(20), side: const BorderSide(color: JColors.panelBorder)),
    ),
    snackBarTheme: const SnackBarThemeData(backgroundColor: JColors.navy, contentTextStyle: TextStyle(color: JColors.text)),
    switchTheme: SwitchThemeData(
      thumbColor: WidgetStateProperty.resolveWith((s) => s.contains(WidgetState.selected) ? JColors.cyan : JColors.dim),
      trackColor: WidgetStateProperty.resolveWith((s) => s.contains(WidgetState.selected) ? const Color(0x5521E6FF) : const Color(0x22FFFFFF)),
    ),
    dividerColor: JColors.panelBorder,
  );
}
