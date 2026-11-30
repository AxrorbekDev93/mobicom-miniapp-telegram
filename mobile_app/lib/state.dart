import 'package:flutter/widgets.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'api.dart';
import 'models.dart';

/// App-wide session + cart badge state.
class AppState extends ChangeNotifier {
  static const _tokenKey = 'mobicom_token';

  final Api api = Api(null);
  Customer? customer;
  int cartCount = 0;
  bool ready = false;

  bool get loggedIn => api.token != null;

  Future<void> init() async {
    final prefs = await SharedPreferences.getInstance();
    api.token = prefs.getString(_tokenKey);
    if (api.token != null) {
      try {
        customer = await api.me();
        await refreshCart();
      } on ApiException catch (e) {
        if (e.status == 401) await _clear();
      }
    }
    ready = true;
    notifyListeners();
  }

  Future<void> login(String token) async {
    api.token = token;
    final prefs = await SharedPreferences.getInstance();
    await prefs.setString(_tokenKey, token);
    customer = await api.me();
    await refreshCart();
    notifyListeners();
  }

  Future<void> logout() async {
    await _clear();
    notifyListeners();
  }

  Future<void> _clear() async {
    api.token = null;
    customer = null;
    cartCount = 0;
    final prefs = await SharedPreferences.getInstance();
    await prefs.remove(_tokenKey);
  }

  Future<void> refreshCart() async {
    try {
      final cart = await api.cart();
      cartCount = cart.totalQty;
      notifyListeners();
    } catch (_) {}
  }
}

/// Gives every widget below access to [AppState] and rebuilds on change.
class AppScope extends InheritedNotifier<AppState> {
  const AppScope({super.key, required AppState state, required super.child}) : super(notifier: state);

  static AppState of(BuildContext context) => context.dependOnInheritedWidgetOfExactType<AppScope>()!.notifier!;
  static AppState read(BuildContext context) => context.getInheritedWidgetOfExactType<AppScope>()!.notifier!;
}
