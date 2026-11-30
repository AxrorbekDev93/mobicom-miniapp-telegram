import 'package:flutter/material.dart';

import 'auth_gate.dart';
import 'icons.dart';
import 'screens/cart_screen.dart';
import 'screens/catalog_screen.dart';
import 'screens/home_screen.dart';
import 'screens/order_screen.dart';
import 'screens/profile_screen.dart';
import 'state.dart';
import 'ui.dart';

void main() {
  WidgetsFlutterBinding.ensureInitialized();
  final state = AppState()..init();
  runApp(AppScope(state: state, child: const MobicomApp()));
}

class MobicomApp extends StatelessWidget {
  const MobicomApp({super.key});

  @override
  Widget build(BuildContext context) {
    final state = AppScope.of(context);
    return MaterialApp(
      title: 'Mobicom',
      debugShowCheckedModeBanner: false,
      theme: buildTheme(),
      // Guests browse the catalogue; sign-in is asked for cart, orders and profile.
      home: !state.ready ? const _Splash() : const HomeShell(),
    );
  }
}

class _Splash extends StatelessWidget {
  const _Splash();
  @override
  Widget build(BuildContext context) => Scaffold(
    backgroundColor: Brand.red,
    body: Center(
      child: Container(
        width: 84,
        height: 84,
        decoration: BoxDecoration(color: Colors.white.withValues(alpha: .15), borderRadius: BorderRadius.circular(20)),
        child: Icon(AppIcons.storeOn, color: Colors.white, size: 44),
      ),
    ),
  );
}

/// Bottom navigation (customer app): Asosiy · Katalog · Savatcha · Buyurtmalar · Profil.
class HomeShell extends StatefulWidget {
  const HomeShell({super.key});
  @override
  State<HomeShell> createState() => _HomeShellState();
}

class _HomeShellState extends State<HomeShell> {
  int _tab = 0;
  final _cartKey = GlobalKey<CartScreenState>();
  final _ordersKey = GlobalKey<OrdersScreenState>();

  void _select(int i) {
    setState(() => _tab = i);
    if (i == 2) _cartKey.currentState?.reload();
    if (i == 3) _ordersKey.currentState?.reload();
  }

  @override
  Widget build(BuildContext context) {
    final state = AppScope.of(context);
    final count = state.cartCount;
    // Catalogue screens reload (prices appear) when the session changes.
    final session = ValueKey(state.customer?.id ?? 'guest');
    return Scaffold(
      body: IndexedStack(
        index: _tab,
        children: [
          HomeScreen(key: ValueKey(('home', session))),
          CatalogScreen(key: ValueKey(('catalog', session))),
          if (state.loggedIn)
            CartScreen(key: _cartKey)
          else
            const GuestGate(
              title: 'Savatcha',
              icon: AppIcons.cart,
              text: 'Savatchadan foydalanish va buyurtma berish uchun tizimga kiring',
            ),
          if (state.loggedIn)
            OrdersScreen(key: _ordersKey)
          else
            const GuestGate(
              title: 'Buyurtmalarim',
              icon: AppIcons.orders,
              text: 'Buyurtmalaringizni ko‘rish uchun tizimga kiring',
            ),
          if (state.loggedIn)
            const ProfileScreen()
          else
            const GuestGate(
              title: 'Profil',
              icon: AppIcons.profile,
              text: 'Narxlar, keshbek va buyurtmalar tizimga kirgandan keyin ko‘rinadi',
            ),
        ],
      ),
      bottomNavigationBar: DecoratedBox(
        decoration: const BoxDecoration(
          border: Border(top: BorderSide(color: Brand.line)),
        ),
        child: NavigationBar(
          selectedIndex: _tab,
          onDestinationSelected: _select,
          destinations: [
            NavigationDestination(icon: Icon(AppIcons.home), selectedIcon: Icon(AppIcons.homeOn), label: 'Asosiy'),
            NavigationDestination(
              icon: Icon(AppIcons.catalog),
              selectedIcon: Icon(AppIcons.catalogOn),
              label: 'Katalog',
            ),
            NavigationDestination(
              icon: Badge(isLabelVisible: count > 0, label: Text('$count'), child: Icon(AppIcons.cart)),
              selectedIcon: Badge(isLabelVisible: count > 0, label: Text('$count'), child: Icon(AppIcons.cartOn)),
              label: 'Savatcha',
            ),
            NavigationDestination(
              icon: Icon(AppIcons.orders),
              selectedIcon: Icon(AppIcons.ordersOn),
              label: 'Buyurtmalar',
            ),
            NavigationDestination(
              icon: Icon(AppIcons.profile),
              selectedIcon: Icon(AppIcons.profileOn),
              label: 'Profil',
            ),
          ],
        ),
      ),
    );
  }
}
