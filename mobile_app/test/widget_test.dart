import 'package:flutter_test/flutter_test.dart';

import 'package:mobicom_app/config.dart';

void main() {
  test('media URLs: relative paths get the API base, absolute ones stay', () {
    expect(AppConfig.mediaUrl('/media/a.jpg'), '${AppConfig.apiBase}/media/a.jpg');
    expect(AppConfig.mediaUrl('https://x.uz/b.png'), 'https://x.uz/b.png');
    expect(AppConfig.mediaUrl(null), '');
  });
}
