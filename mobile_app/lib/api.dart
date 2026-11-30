import 'dart:convert';

import 'package:http/http.dart' as http;

import 'config.dart';
import 'models.dart';

/// Error with a user-facing Uzbek message (mapped from backend error codes).
class ApiException implements Exception {
  ApiException(this.code, this.message, {this.status});
  final String code;
  final String message;
  final int? status;
  @override
  String toString() => message;
}

const _errorTexts = {
  'PHONE_REQUIRED': 'Telefon raqamini kiriting',
  'SMS_SEND_FAILED': 'SMS yuborib bo‘lmadi. Birozdan so‘ng qayta urinib ko‘ring',
  'OTP_EXPIRED_OR_NOT_FOUND': 'Kod eskirgan. Yangi kod so‘rang',
  'TOO_MANY_ATTEMPTS': 'Juda ko‘p urinish. Yangi kod so‘rang',
  'INVALID_CODE': 'Kod noto‘g‘ri',
  'CUSTOMER_NOT_FOUND': 'Bu raqam bilan mijoz topilmadi. Telegram bot orqali ro‘yxatdan o‘ting',
  'ACCOUNT_LINK_REQUIRED': 'Bu raqam bir nechta mijozga biriktirilgan. Admin bilan bog‘laning',
  'UNAUTHORIZED': 'Sessiya tugadi. Qayta kiring',
  'PRODUCT_NOT_FOUND': 'Mahsulot topilmadi',
  'CART_ITEM_NOT_FOUND': 'Savatda bunday mahsulot yo‘q',
  'INVALID_QUANTITY': 'Miqdor noto‘g‘ri',
  'ORDER_NOT_FOUND': 'Buyurtma topilmadi',
  'INSUFFICIENT_STOCK': 'Ba’zi mahsulotlar omborda yetarli emas. Savatni tekshiring',
  'PRICE_CONFIRMATION_REQUIRED': 'Narxlar yangilandi. Savatni qayta ko‘rib chiqing',
  'PRICE_CHANGED': 'Narxlar o‘zgardi. Savatni qayta ko‘rib chiqing',
  'CART_EMPTY': 'Savatcha bo‘sh',
  'LOYALTY_ACCOUNT_NOT_READY': 'Keshbek hamyoni hali ochilmagan',
};

class Api {
  Api(this.token);
  String? token;
  final _client = http.Client();

  Map<String, String> get _headers => {
        'Content-Type': 'application/json',
        'Accept': 'application/json',
        if (token != null) 'Authorization': 'Bearer $token',
      };

  Uri _u(String path, [Map<String, String>? query]) =>
      Uri.parse('${AppConfig.mobileApi}$path').replace(queryParameters: query);

  Future<dynamic> _send(Future<http.Response> Function() call) async {
    http.Response res;
    try {
      res = await call().timeout(const Duration(seconds: 25));
    } catch (_) {
      throw ApiException('NETWORK', 'Server bilan aloqa yo‘q. Internetni tekshiring');
    }
    dynamic body;
    try {
      body = res.body.isEmpty ? null : jsonDecode(utf8.decode(res.bodyBytes));
    } catch (_) {
      body = null;
    }
    if (res.statusCode >= 200 && res.statusCode < 300) return body;
    final code = (body is Map && body['error'] is String)
        ? body['error'] as String
        : (body is Map && body['detail'] is String && _errorTexts.containsKey(body['detail'])) ? body['detail'] as String : 'HTTP_${res.statusCode}';
    final detail = (body is Map && body['detail'] is String) ? body['detail'] as String : null;
    throw ApiException(code, _errorTexts[code] ?? detail ?? 'Xatolik yuz berdi (${res.statusCode})', status: res.statusCode);
  }

  Future<dynamic> _get(String path, [Map<String, String>? q]) => _send(() => _client.get(_u(path, q), headers: _headers));
  Future<dynamic> _post(String path, Object body) =>
      _send(() => _client.post(_u(path), headers: _headers, body: jsonEncode(body)));
  Future<dynamic> _patch(String path, Object body) =>
      _send(() => _client.patch(_u(path), headers: _headers, body: jsonEncode(body)));
  Future<dynamic> _delete(String path) => _send(() => _client.delete(_u(path), headers: _headers));

  // --- auth -----------------------------------------------------------------------
  Future<void> requestCode(String phone) => _post('/auth/request-code/', {'phone': phone});

  Future<String> verifyCode(String phone, String code) async {
    final data = await _post('/auth/verify-code/', {'phone': phone, 'code': code});
    return data['token'] as String;
  }

  Future<Customer> me() async => Customer.fromJson((await _get('/me/'))['customer']);

  // --- catalog --------------------------------------------------------------------
  Future<List<CategorySection>> categoryLayout() async {
    final data = await _get('/category-layout/');
    return [for (final s in (data['sections'] as List? ?? [])) CategorySection.fromJson(s)];
  }

  Future<List<Category>> categories() async {
    final data = await _get('/categories/');
    return [for (final c in (data as List)) Category.fromJson(c)];
  }

  Future<ProductPage> products({int? categoryId, String? search, int page = 1, int pageSize = 20}) async {
    final q = <String, String>{'page': '$page', 'page_size': '$pageSize'};
    if (categoryId != null) q['category_id'] = '$categoryId';
    if (search != null && search.trim().isNotEmpty) q['search'] = search.trim();
    return ProductPage.fromJson(await _get('/products/', q));
  }

  Future<ProductDetail> product(int id) async => ProductDetail.fromJson(await _get('/products/$id/'));

  // --- cart -----------------------------------------------------------------------
  Future<Cart> cart({bool useCashback = false}) async =>
      Cart.fromJson(await _get('/cart/', useCashback ? {'use_cashback': '1'} : null));

  Future<void> addToCart(String sapId, String sourceType, int quantity) =>
      _post('/cart/add/', {'sap_id': sapId, 'source_type': sourceType, 'quantity': quantity});

  Future<void> updateCartItem(int itemId, int quantity) => _patch('/cart/$itemId/', {'quantity': quantity});

  Future<void> removeCartItem(int itemId) => _delete('/cart/$itemId/remove/');

  /// [idempotencyKey] makes a retried tap safe: the server creates the order (and spends cashback) once.
  Future<Order> checkout(String checkoutQuote, String currency, {bool useCashback = false, required String idempotencyKey}) async {
    final data = await _post('/checkout/', {
      'checkout_quote': checkoutQuote,
      'currency': currency,
      'use_cashback': useCashback,
      'idempotency_key': idempotencyKey,
    });
    return Order.fromJson(data['order']);
  }

  // --- cashback -------------------------------------------------------------------
  Future<CashbackWallet> cashback() async => CashbackWallet.fromJson(await _get('/loyalty/'));

  // --- orders ---------------------------------------------------------------------
  Future<List<Order>> orders() async {
    final data = await _get('/orders/');
    return [for (final o in (data['items'] as List? ?? [])) Order.fromJson(o)];
  }

  Future<Order> order(String number) async => Order.fromJson((await _get('/orders/$number/'))['order']);
}
