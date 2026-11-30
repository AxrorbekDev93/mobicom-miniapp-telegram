import 'dart:io' show Platform;

/// Backend base URL.
///
/// Override at build time:  flutter run --dart-define=API_BASE=https://mobicomloyalty.uz
/// Defaults point at the local Django dev server:
///   - Android emulator reaches the host computer through 10.0.2.2
///   - iOS simulator shares the host network, so 127.0.0.1 works
class AppConfig {
  static const String _fromEnv = String.fromEnvironment('API_BASE');

  static String get apiBase {
    if (_fromEnv.isNotEmpty) return _fromEnv.replaceAll(RegExp(r'/+$'), '');
    if (Platform.isAndroid) return 'http://10.0.2.2:8000';
    return 'http://127.0.0.1:8000';
  }

  static String get mobileApi => '$apiBase/api/mobile/v1';

  /// Turns relative media paths ("/media/x.jpg") into absolute URLs.
  static String mediaUrl(String? url) {
    if (url == null || url.isEmpty) return '';
    if (url.startsWith('http://') || url.startsWith('https://')) return url;
    return '$apiBase${url.startsWith('/') ? '' : '/'}$url';
  }
}
