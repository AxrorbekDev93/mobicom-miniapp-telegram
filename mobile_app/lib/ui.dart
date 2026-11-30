import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:intl/intl.dart';

import 'icons.dart';

/// Mobicom brand palette (same as the admin / mini app).
class Brand {
  static const red = Color(0xFFE11D48);
  static const redDark = Color(0xFFBE123C);
  static const ink = Color(0xFF142435);
  static const muted = Color(0xFF738092);
  static const line = Color(0xFFE6EBF1);
  static const paper = Color(0xFFF5F7FA);
  static const surface = Colors.white;
  static const green = Color(0xFF16A34A);
  static const gradient = LinearGradient(colors: [red, redDark], begin: Alignment.topLeft, end: Alignment.bottomRight);
  static const radius = 6.0;
}

ThemeData buildTheme() {
  final base = ThemeData(useMaterial3: true, colorSchemeSeed: Brand.red, brightness: Brightness.light);
  final r = BorderRadius.circular(Brand.radius);
  return base.copyWith(
    scaffoldBackgroundColor: Brand.paper,
    colorScheme: base.colorScheme.copyWith(primary: Brand.red, surface: Brand.surface),
    // Header and status bar share the content background (no separate white bar).
    appBarTheme: const AppBarTheme(
      backgroundColor: Brand.paper,
      foregroundColor: Brand.ink,
      elevation: 0,
      scrolledUnderElevation: 0,
      surfaceTintColor: Colors.transparent,
      systemOverlayStyle: SystemUiOverlayStyle(
        statusBarColor: Colors.transparent,
        statusBarIconBrightness: Brightness.dark,
        statusBarBrightness: Brightness.light,
      ),
      centerTitle: false,
      titleTextStyle: TextStyle(color: Brand.ink, fontSize: 18, fontWeight: FontWeight.w600),
    ),
    inputDecorationTheme: InputDecorationTheme(
      filled: true,
      fillColor: Brand.surface,
      contentPadding: const EdgeInsets.symmetric(horizontal: 14, vertical: 14),
      border: OutlineInputBorder(borderRadius: r, borderSide: const BorderSide(color: Brand.line)),
      enabledBorder: OutlineInputBorder(borderRadius: r, borderSide: const BorderSide(color: Brand.line)),
      focusedBorder: OutlineInputBorder(borderRadius: r, borderSide: const BorderSide(color: Brand.red, width: 1.5)),
    ),
    filledButtonTheme: FilledButtonThemeData(
      style: FilledButton.styleFrom(
        backgroundColor: Brand.red,
        minimumSize: const Size.fromHeight(50),
        shape: RoundedRectangleBorder(borderRadius: r),
        textStyle: const TextStyle(fontSize: 15, fontWeight: FontWeight.w600),
      ),
    ),
    cardTheme: CardThemeData(
      color: Brand.surface,
      elevation: 0,
      margin: EdgeInsets.zero,
      shape: RoundedRectangleBorder(borderRadius: r, side: const BorderSide(color: Brand.line)),
    ),
    navigationBarTheme: NavigationBarThemeData(
      backgroundColor: Brand.surface,
      height: 60,
      elevation: 0,
      surfaceTintColor: Colors.transparent,
      indicatorColor: Colors.transparent,
      overlayColor: const WidgetStatePropertyAll(Colors.transparent),
      labelBehavior: NavigationDestinationLabelBehavior.alwaysShow,
      labelTextStyle: WidgetStateProperty.resolveWith((s) => TextStyle(
          fontSize: 11, height: 1.1, fontWeight: s.contains(WidgetState.selected) ? FontWeight.w600 : FontWeight.w500,
          color: s.contains(WidgetState.selected) ? Brand.red : Brand.muted)),
      iconTheme: WidgetStateProperty.resolveWith(
          (s) => IconThemeData(size: 21, color: s.contains(WidgetState.selected) ? Brand.red : Brand.muted)),
    ),
    actionIconTheme: ActionIconThemeData(backButtonIconBuilder: (_) => const Icon(AppIcons.back, size: 20)),
    dialogTheme: DialogThemeData(shape: RoundedRectangleBorder(borderRadius: r), backgroundColor: Brand.surface),
        snackBarTheme: SnackBarThemeData(behavior: SnackBarBehavior.floating, shape: RoundedRectangleBorder(borderRadius: r)),
  );
}

final _money = NumberFormat('#,##0.00', 'en_US');
String money(double v, [String currency = 'USD']) => '${_money.format(v)} $currency';

/// 2 -> "2", 2.5 -> "2.5"
String pct(double v) => v % 1 == 0 ? v.toStringAsFixed(0) : v.toStringAsFixed(1);

String dateTime(DateTime? d) => d == null ? '' : DateFormat('dd.MM.yyyy · HH:mm').format(d);

void toast(BuildContext context, String text, {bool error = false}) {
  ScaffoldMessenger.of(context)
    ..hideCurrentSnackBar()
    ..showSnackBar(SnackBar(content: Text(text), backgroundColor: error ? const Color(0xFFB91C1C) : Brand.ink));
}

/// Network image with a neutral placeholder and no crash on broken URLs.
class NetImage extends StatelessWidget {
  const NetImage(this.url, {super.key, this.fit = BoxFit.contain, this.icon = AppIcons.product, this.fallback});
  final String url;
  final BoxFit fit;
  final IconData icon;

  /// Shown instead of the icon when there is no picture or it fails to load.
  final Widget? fallback;

  @override
  Widget build(BuildContext context) {
    final placeholder = fallback ?? Center(child: Icon(icon, color: Brand.muted.withValues(alpha: .5), size: 28));
    if (url.isEmpty) return placeholder;
    return Image.network(
      url,
      fit: fit,
      errorBuilder: (_, _, _) => placeholder,
      loadingBuilder: (c, child, p) => p == null ? child : placeholder,
    );
  }
}

/// Order status label + colours shared with the admin (orders/admin.py ORDER_STATUS_COLORS).
class OrderStatus {
  static const labels = {
    'new': 'Yangi',
    'confirmed': 'Tasdiqlangan',
    'processing': 'Jarayonda',
    'shipped': 'Yuborilgan',
    'completed': 'Yakunlangan',
    'cancelled': 'Bekor qilingan',
  };
  static const colors = {
    'new': Color(0xFF2A78D6),
    'confirmed': Color(0xFF70E000),
    'processing': Color(0xFFE87BA4),
    'shipped': Color(0xFFEDA100),
    'completed': Color(0xFF008300),
    'cancelled': Color(0xFFE34948),
  };
  static const textColors = {
    'new': Color(0xFF1E5699),
    'confirmed': Color(0xFF3D7A00),
    'processing': Color(0xFFA75876),
    'shipped': Color(0xFFAA7400),
    'completed': Color(0xFF005E00),
    'cancelled': Color(0xFFA33433),
  };
}

class StatusPill extends StatelessWidget {
  const StatusPill(this.status, {super.key});
  final String status;
  @override
  Widget build(BuildContext context) {
    final c = OrderStatus.colors[status] ?? Brand.muted;
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 3),
      decoration: BoxDecoration(color: c.withValues(alpha: .14), borderRadius: BorderRadius.circular(Brand.radius)),
      child: Text(OrderStatus.labels[status] ?? status,
          style: TextStyle(fontSize: 12, color: OrderStatus.textColors[status] ?? Brand.ink)),
    );
  }
}

/// Centered message with an optional retry button.
class EmptyState extends StatelessWidget {
  const EmptyState({super.key, required this.icon, required this.text, this.action, this.onAction});
  final IconData icon;
  final String text;
  final String? action;
  final VoidCallback? onAction;
  @override
  Widget build(BuildContext context) => Center(
        child: Padding(
          padding: const EdgeInsets.all(32),
          child: Column(mainAxisSize: MainAxisSize.min, children: [
            Icon(icon, size: 52, color: Brand.muted.withValues(alpha: .45)),
            const SizedBox(height: 12),
            Text(text, textAlign: TextAlign.center, style: const TextStyle(color: Brand.muted, fontSize: 14.5)),
            if (action != null) ...[
              const SizedBox(height: 16),
              OutlinedButton(onPressed: onAction, child: Text(action!)),
            ],
          ]),
        ),
      );
}
