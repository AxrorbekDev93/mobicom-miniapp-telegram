import '../icons.dart';
import 'dart:math';

import 'package:flutter/material.dart';

import '../api.dart';
import '../models.dart';
import '../state.dart';
import '../ui.dart';
import 'order_screen.dart';

class CartScreen extends StatefulWidget {
  const CartScreen({super.key});
  @override
  State<CartScreen> createState() => CartScreenState();
}

class CartScreenState extends State<CartScreen> {
  Cart? _cart;
  String? _error;
  bool _loading = true;
  bool _ordering = false;
  bool _useCashback = false;
  final _busyItems = <int>{};

  @override
  void initState() {
    super.initState();
    reload();
  }

  /// Called by the shell whenever the cart tab becomes visible.
  Future<void> reload() async {
    setState(() => _loading = _cart == null);
    final state = AppScope.read(context);
    try {
      final cart = await state.api.cart(useCashback: _useCashback);
      state.cartCount = cart.totalQty;
      state.refreshCart();
      setState(() {
        _cart = cart;
        _error = null;
      });
    } on ApiException catch (e) {
      setState(() => _error = e.message);
    } finally {
      if (mounted) setState(() => _loading = false);
    }
  }

  Future<void> _change(CartItem item, int qty) async {
    setState(() => _busyItems.add(item.id));
    final api = AppScope.read(context).api;
    try {
      if (qty < 1) {
        await api.removeCartItem(item.id);
      } else {
        await api.updateCartItem(item.id, qty);
      }
      await reload();
    } on ApiException catch (e) {
      if (mounted) toast(context, e.message, error: true);
    } finally {
      if (mounted) setState(() => _busyItems.remove(item.id));
    }
  }

  Future<void> _checkout() async {
    final cart = _cart;
    if (cart == null || cart.isEmpty) return;
    final ok = await showDialog<bool>(
      context: context,
      builder: (c) => AlertDialog(
        title: const Text('Buyurtmani tasdiqlaysizmi?'),
        content: Text('${cart.totalQty} dona mahsulot, to‘lov: ${money(cart.total, cart.currency)}'
            '${cart.cashbackSpent > 0 ? '\nKeshbekdan: ${money(cart.cashbackSpent, cart.currency)}' : ''}'),
        actions: [
          TextButton(onPressed: () => Navigator.pop(c, false), child: const Text('Bekor qilish')),
          FilledButton(onPressed: () => Navigator.pop(c, true), style: FilledButton.styleFrom(minimumSize: const Size(0, 44)), child: const Text('Tasdiqlash')),
        ],
      ),
    );
    if (ok != true || !mounted) return;
    setState(() => _ordering = true);
    final state = AppScope.read(context);
    try {
      final order = await state.api.checkout(cart.checkoutQuote, cart.currency,
          useCashback: cart.useCashback && cart.cashbackSpent > 0, idempotencyKey: _newKey());
      await state.refreshCart();
      if (!mounted) return;
      await Navigator.of(context).push(MaterialPageRoute(builder: (_) => OrderScreen(number: order.number, justCreated: true)));
      reload();
    } on ApiException catch (e) {
      if (mounted) toast(context, e.message, error: true);
      reload();
    } finally {
      if (mounted) setState(() => _ordering = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final cart = _cart;
    return Scaffold(
      appBar: AppBar(title: const Text('Savatcha')),
      body: Builder(builder: (context) {
        if (_loading) return const Center(child: CircularProgressIndicator());
        if (_error != null && cart == null) {
          return EmptyState(icon: AppIcons.offline, text: _error!, action: 'Qayta urinish', onAction: reload);
        }
        if (cart == null || cart.isEmpty) {
          return const EmptyState(icon: AppIcons.cart, text: 'Savatcha bo‘sh.\nKatalogdan mahsulot qo‘shing');
        }
        return RefreshIndicator(
          onRefresh: reload,
          child: ListView.separated(
            padding: const EdgeInsets.all(12),
            itemCount: cart.items.length + 1,
            separatorBuilder: (_, _) => const SizedBox(height: 8),
            itemBuilder: (_, i) => i == cart.items.length
                ? _CashbackCard(cart: cart, value: _useCashback, onChanged: (v) {
                    setState(() => _useCashback = v);
                    reload();
                  })
                : _CartRow(
                    item: cart.items[i],
                    currency: cart.currency,
                    busy: _busyItems.contains(cart.items[i].id),
                    onChange: (q) => _change(cart.items[i], q),
                  ),
          ),
        );
      }),
      bottomNavigationBar: (cart == null || cart.isEmpty)
          ? null
          : SafeArea(
              child: Container(
                padding: const EdgeInsets.fromLTRB(16, 12, 16, 12),
                decoration: const BoxDecoration(color: Brand.surface, border: Border(top: BorderSide(color: Brand.line))),
                child: Column(mainAxisSize: MainAxisSize.min, children: [
                  _sumRow('Mahsulotlar (${cart.totalQty} dona)', money(cart.subtotal, cart.currency)),
                  if (cart.discount > 0)
                    _sumRow(
                      cart.firstPurchasePercent > 0 ? 'Birinchi xarid chegirmasi ${cart.firstPurchasePercent}%' : 'Chegirma',
                      '−${money(cart.discount, cart.currency)}',
                      color: Brand.green,
                    ),
                  if (cart.cashbackSpent > 0)
                    _sumRow('Keshbek bilan to‘landi', '−${money(cart.cashbackSpent, cart.currency)}', color: Brand.green),
                  const Divider(height: 18),
                  _sumRow('Jami', money(cart.total, cart.currency), bold: true),
                  if (cart.cashbackToEarn > 0)
                    Padding(
                      padding: const EdgeInsets.only(top: 4),
                      child: Row(children: [
                        Icon(AppIcons.cashback, size: 16, color: Brand.green),
                        const SizedBox(width: 6),
                        Text('Bu buyurtmadan keshbek: +${money(cart.cashbackToEarn, cart.currency)}',
                            style: const TextStyle(color: Brand.green, fontSize: 12.5)),
                      ]),
                    ),
                  const SizedBox(height: 12),
                  FilledButton(
                    onPressed: _ordering ? null : _checkout,
                    child: _ordering
                        ? const SizedBox(width: 22, height: 22, child: CircularProgressIndicator(strokeWidth: 2.4, color: Colors.white))
                        : const Text('Buyurtma berish'),
                  ),
                ]),
              ),
            ),
    );
  }

  Widget _sumRow(String label, String value, {bool bold = false, Color? color}) => Padding(
        padding: const EdgeInsets.symmetric(vertical: 2),
        child: Row(children: [
          Expanded(child: Text(label, style: TextStyle(color: bold ? Brand.ink : Brand.muted, fontWeight: bold ? FontWeight.w700 : FontWeight.w400))),
          Text(value,
              style: TextStyle(
                  color: color ?? Brand.ink, fontWeight: bold ? FontWeight.w700 : FontWeight.w500, fontSize: bold ? 17 : 14)),
        ]),
      );
}

String _newKey() {
  final r = Random.secure();
  return 'mobile-${DateTime.now().millisecondsSinceEpoch}-${List.generate(12, (_) => r.nextInt(16).toRadixString(16)).join()}';
}

/// Cashback wallet inside the cart: balance, how much can be spent now, switch to pay with it.
class _CashbackCard extends StatelessWidget {
  const _CashbackCard({required this.cart, required this.value, required this.onChanged});
  final Cart cart;
  final bool value;
  final ValueChanged<bool> onChanged;

  @override
  Widget build(BuildContext context) {
    final canSpend = cart.cashbackAvailable > 0;
    return Card(
      child: Padding(
        padding: const EdgeInsets.fromLTRB(14, 12, 8, 12),
        child: Row(children: [
          Container(
            width: 38,
            height: 38,
            decoration: BoxDecoration(color: Brand.green.withValues(alpha: .12), borderRadius: BorderRadius.circular(Brand.radius)),
            child: Icon(AppIcons.cashback, color: Brand.green),
          ),
          const SizedBox(width: 12),
          Expanded(
            child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
              const Text('Keshbek bilan to‘lash', style: TextStyle(fontWeight: FontWeight.w600, color: Brand.ink)),
              const SizedBox(height: 2),
              Text(
                canSpend
                    ? 'Balans: ${money(cart.cashbackBalance, cart.currency)} · bir buyurtmada ${money(cart.cashbackLimit, cart.currency)} gacha'
                    : 'Keshbek balansi: ${money(cart.cashbackBalance, cart.currency)}',
                style: const TextStyle(color: Brand.muted, fontSize: 12.5),
              ),
            ]),
          ),
          Switch(value: value && canSpend, onChanged: canSpend ? onChanged : null, activeTrackColor: Brand.green),
        ]),
      ),
    );
  }
}

class _CartRow extends StatelessWidget {
  const _CartRow({required this.item, required this.currency, required this.busy, required this.onChange});
  final CartItem item;
  final String currency;
  final bool busy;
  final ValueChanged<int> onChange;

  @override
  Widget build(BuildContext context) => Card(
        child: Padding(
          padding: const EdgeInsets.all(10),
          child: Row(children: [
            SizedBox(width: 64, height: 64, child: NetImage(item.imageUrl)),
            const SizedBox(width: 12),
            Expanded(
              child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                Text(item.name, maxLines: 2, overflow: TextOverflow.ellipsis, style: const TextStyle(color: Brand.ink, fontSize: 14)),
                const SizedBox(height: 4),
                Text('${money(item.finalPrice, currency)} · ${item.sourceType == 'tashkent' ? 'Toshkent' : item.storeName}',
                    style: const TextStyle(color: Brand.muted, fontSize: 12.5)),
                const SizedBox(height: 6),
                Row(children: [
                  _btn(AppIcons.minus, busy ? null : () => onChange(item.quantity - 1)),
                  SizedBox(
                      width: 34,
                      child: busy
                          ? const Center(child: SizedBox(width: 14, height: 14, child: CircularProgressIndicator(strokeWidth: 2)))
                          : Text('${item.quantity}', textAlign: TextAlign.center, style: const TextStyle(fontWeight: FontWeight.w600))),
                  _btn(AppIcons.plus, busy ? null : () => onChange(item.quantity + 1)),
                  const Spacer(),
                  Text(money(item.lineTotal, currency), style: const TextStyle(fontWeight: FontWeight.w700, color: Brand.ink)),
                ]),
              ]),
            ),
            IconButton(
              tooltip: 'O‘chirish',
              onPressed: busy ? null : () => onChange(0),
              icon: Icon(AppIcons.trash, color: Brand.muted),
            ),
          ]),
        ),
      );

  Widget _btn(IconData icon, VoidCallback? onTap) => InkWell(
        onTap: onTap,
        borderRadius: BorderRadius.circular(Brand.radius),
        child: Container(
          width: 30,
          height: 30,
          decoration: BoxDecoration(border: Border.all(color: Brand.line), borderRadius: BorderRadius.circular(Brand.radius)),
          child: Icon(icon, size: 18, color: onTap == null ? Brand.muted : Brand.ink),
        ),
      );
}
