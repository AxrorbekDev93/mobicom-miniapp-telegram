import 'package:flutter/material.dart';

import '../icons.dart';
import '../api.dart';
import '../models.dart';
import '../state.dart';
import '../ui.dart';

/// List of the customer's orders.
class OrdersScreen extends StatefulWidget {
  const OrdersScreen({super.key});
  @override
  State<OrdersScreen> createState() => OrdersScreenState();
}

class OrdersScreenState extends State<OrdersScreen> {
  List<Order>? _orders;
  String? _error;

  @override
  void initState() {
    super.initState();
    reload();
  }

  Future<void> reload() async {
    try {
      final orders = await AppScope.read(context).api.orders();
      orders.sort((a, b) => (b.createdAt ?? DateTime(0)).compareTo(a.createdAt ?? DateTime(0)));
      setState(() {
        _orders = orders;
        _error = null;
      });
    } on ApiException catch (e) {
      setState(() => _error = e.message);
    }
  }

  @override
  Widget build(BuildContext context) {
    final orders = _orders;
    return Scaffold(
      appBar: AppBar(title: const Text('Buyurtmalarim')),
      body: Builder(builder: (context) {
        if (_error != null && orders == null) {
          return EmptyState(icon: AppIcons.offline, text: _error!, action: 'Qayta urinish', onAction: reload);
        }
        if (orders == null) return const Center(child: CircularProgressIndicator());
        if (orders.isEmpty) return const EmptyState(icon: AppIcons.orders, text: 'Hali buyurtmalar yo‘q');
        return RefreshIndicator(
          onRefresh: reload,
          child: ListView.separated(
            padding: const EdgeInsets.all(12),
            itemCount: orders.length,
            separatorBuilder: (_, _) => const SizedBox(height: 8),
            itemBuilder: (_, i) {
              final o = orders[i];
              return Card(
                clipBehavior: Clip.antiAlias,
                child: InkWell(
                  onTap: () => Navigator.of(context).push(MaterialPageRoute(builder: (_) => OrderScreen(number: o.number, initial: o))),
                  child: Padding(
                    padding: const EdgeInsets.all(14),
                    child: Row(children: [
                      Expanded(
                        child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                          Text(o.number, style: const TextStyle(fontWeight: FontWeight.w600, color: Brand.ink)),
                          const SizedBox(height: 3),
                          Text('${dateTime(o.createdAt)} · ${o.totalQty} dona', style: const TextStyle(color: Brand.muted, fontSize: 12.5)),
                          const SizedBox(height: 8),
                          StatusPill(o.status),
                        ]),
                      ),
                      Text(money(o.totalAmount, o.currency), style: const TextStyle(fontWeight: FontWeight.w700, color: Brand.ink)),
                      Icon(AppIcons.next, color: Brand.muted),
                    ]),
                  ),
                ),
              );
            },
          ),
        );
      }),
    );
  }
}

/// One order with its items.
class OrderScreen extends StatefulWidget {
  const OrderScreen({super.key, required this.number, this.initial, this.justCreated = false});
  final String number;
  final Order? initial;
  final bool justCreated;
  @override
  State<OrderScreen> createState() => _OrderScreenState();
}

class _OrderScreenState extends State<OrderScreen> {
  Order? _order;
  String? _error;

  @override
  void initState() {
    super.initState();
    _order = widget.initial;
    AppScope.read(context).api.order(widget.number).then((o) {
      if (mounted) setState(() => _order = o);
    }).catchError((e) {
      if (mounted) setState(() => _error = e is ApiException ? e.message : 'Xatolik');
    });
  }

  @override
  Widget build(BuildContext context) {
    final o = _order;
    return Scaffold(
      appBar: AppBar(title: Text(widget.number)),
      body: o == null
          ? (_error != null ? EmptyState(icon: AppIcons.error, text: _error!) : const Center(child: CircularProgressIndicator()))
          : ListView(padding: const EdgeInsets.all(12), children: [
              if (widget.justCreated)
                Container(
                  margin: const EdgeInsets.only(bottom: 12),
                  padding: const EdgeInsets.all(14),
                  decoration: BoxDecoration(color: Brand.green.withValues(alpha: .1), borderRadius: BorderRadius.circular(Brand.radius)),
                  child: const Row(children: [
                    Icon(AppIcons.available, color: Brand.green),
                    SizedBox(width: 10),
                    Expanded(child: Text('Buyurtma qabul qilindi! Tez orada operator tasdiqlaydi.', style: TextStyle(color: Brand.ink))),
                  ]),
                ),
              Card(
                child: Padding(
                  padding: const EdgeInsets.all(14),
                  child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                    Row(children: [
                      const Expanded(child: Text('Holat', style: TextStyle(color: Brand.muted))),
                      StatusPill(o.status),
                    ]),
                    const SizedBox(height: 10),
                    _kv('Sana', dateTime(o.createdAt)),
                    _kv('Mahsulotlar', '${o.totalQty} dona'),
                    const Divider(height: 20),
                    _kv('Jami', money(o.totalAmount, o.currency), bold: true),
                  ]),
                ),
              ),
              const SizedBox(height: 12),
              for (final it in o.items)
                Padding(
                  padding: const EdgeInsets.only(bottom: 8),
                  child: Card(
                    child: Padding(
                      padding: const EdgeInsets.all(10),
                      child: Row(children: [
                        SizedBox(width: 52, height: 52, child: NetImage(it.imageUrl)),
                        const SizedBox(width: 12),
                        Expanded(
                          child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                            Text(it.name, maxLines: 2, overflow: TextOverflow.ellipsis, style: const TextStyle(color: Brand.ink)),
                            Text('${it.quantity} × ${money(it.finalPrice, o.currency)}',
                                style: const TextStyle(color: Brand.muted, fontSize: 12.5)),
                          ]),
                        ),
                        Text(money(it.lineTotal, o.currency), style: const TextStyle(fontWeight: FontWeight.w600, color: Brand.ink)),
                      ]),
                    ),
                  ),
                ),
            ]),
    );
  }

  Widget _kv(String k, String v, {bool bold = false}) => Padding(
        padding: const EdgeInsets.symmetric(vertical: 3),
        child: Row(children: [
          Expanded(child: Text(k, style: TextStyle(color: bold ? Brand.ink : Brand.muted, fontWeight: bold ? FontWeight.w700 : FontWeight.w400))),
          Text(v, style: TextStyle(color: Brand.ink, fontWeight: bold ? FontWeight.w700 : FontWeight.w500, fontSize: bold ? 17 : 14)),
        ]),
      );
}
