import 'package:flutter/material.dart';

import '../icons.dart';
import '../api.dart';
import '../auth_gate.dart';
import '../models.dart';
import '../state.dart';
import '../ui.dart';
import '../widgets/product_card.dart';

class ProductScreen extends StatefulWidget {
  const ProductScreen({super.key, required this.productId, this.initial});
  final int productId;
  final Product? initial;
  @override
  State<ProductScreen> createState() => _ProductScreenState();
}

class _ProductScreenState extends State<ProductScreen> {
  ProductDetail? _detail;
  Product? _product;
  String? _error;
  String _source = 'local';
  int _qty = 1;
  bool _adding = false;

  @override
  void initState() {
    super.initState();
    _product = widget.initial;
    if (_product != null) _source = _product!.bestSource;
    _load(widget.productId);
  }

  Future<void> _load(int id) async {
    try {
      final d = await AppScope.read(context).api.product(id);
      setState(() {
        _detail = d;
        _product = d.product;
        _source = d.product.bestSource;
        _qty = 1;
        _error = null;
      });
    } on ApiException catch (e) {
      setState(() => _error = e.message);
    }
  }

  int get _stock => _product?.stockFor(_source) ?? 0;
  bool get _canOrderHere =>
      _source == 'tashkent' ? (_product?.canOrderTashkent ?? false) : (_product?.canOrderLocal ?? false);

  /// Guest: sign in, reload the product with the customer's prices / stock, then let them choose.
  Future<void> _loginToBuy() async {
    if (!await requireLogin(context) || !mounted) return;
    await _load(widget.productId);
  }

  Future<void> _add() async {
    final p = _product;
    if (p == null) return;
    setState(() => _adding = true);
    final state = AppScope.read(context);
    try {
      await state.api.addToCart(p.sapId, _source, _qty);
      await state.refreshCart();
      if (mounted) toast(context, 'Savatga qo‘shildi: $_qty dona');
    } on ApiException catch (e) {
      if (mounted) toast(context, e.message, error: true);
    } finally {
      if (mounted) setState(() => _adding = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final p = _product;
    if (p == null) {
      return Scaffold(
        appBar: AppBar(),
        body: _error != null
            ? EmptyState(icon: AppIcons.error, text: _error!)
            : const Center(child: CircularProgressIndicator()),
      );
    }
    return Scaffold(
      appBar: AppBar(title: Text(p.categoryName.isEmpty ? 'Mahsulot' : p.categoryName)),
      body: ListView(
        padding: const EdgeInsets.only(bottom: 24),
        children: [
          Container(color: Brand.surface, height: 300, padding: const EdgeInsets.all(24), child: NetImage(p.imageUrl)),
          Padding(
            padding: const EdgeInsets.fromLTRB(16, 16, 16, 0),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  p.name,
                  style: const TextStyle(fontSize: 19, fontWeight: FontWeight.w600, color: Brand.ink, height: 1.3),
                ),
                const SizedBox(height: 4),
                Text('Kod: ${p.sapId}', style: const TextStyle(color: Brand.muted, fontSize: 13)),
                const SizedBox(height: 14),
                if (p.priceHidden)
                  const Text(
                    'Narxni ko‘rish uchun tizimga kiring',
                    style: TextStyle(fontSize: 16, fontWeight: FontWeight.w600, color: Brand.muted),
                  )
                else
                  Row(
                    crossAxisAlignment: CrossAxisAlignment.end,
                    children: [
                      Text(
                        money(p.finalPrice, p.currency),
                        style: const TextStyle(fontSize: 24, fontWeight: FontWeight.w700, color: Brand.ink),
                      ),
                      if (p.isDiscounted) ...[
                        const SizedBox(width: 10),
                        Text(
                          money(p.basePrice, p.currency),
                          style: const TextStyle(color: Brand.muted, decoration: TextDecoration.lineThrough),
                        ),
                      ],
                    ],
                  ),
                if (p.cashbackPercent > 0) ...[
                  const SizedBox(height: 8),
                  Container(
                    padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 6),
                    decoration: BoxDecoration(
                      color: Brand.green.withValues(alpha: .1),
                      borderRadius: BorderRadius.circular(Brand.radius),
                    ),
                    child: Text(
                      'Keshbek ${pct(p.cashbackPercent)}%${p.cashbackAmount > 0 ? ' · +${money(p.cashbackAmount, p.currency)}' : ''}',
                      style: const TextStyle(color: Brand.green, fontWeight: FontWeight.w600, fontSize: 13),
                    ),
                  ),
                ],
                if (_detail != null && _detail!.variants.length > 1) ...[
                  const SizedBox(height: 18),
                  const Text(
                    'Variantlar',
                    style: TextStyle(fontWeight: FontWeight.w600, color: Brand.ink),
                  ),
                  const SizedBox(height: 8),
                  Wrap(
                    spacing: 8,
                    runSpacing: 8,
                    children: [
                      for (final v in _detail!.variants)
                        ChoiceChip(
                          label: Text(v.colorName.isEmpty ? v.product.name : v.colorName),
                          selected: v.product.id == p.id,
                          onSelected: (_) => _load(v.product.id),
                        ),
                    ],
                  ),
                ],
                if (p.canOrderLocal && p.canOrderTashkent) ...[
                  const SizedBox(height: 18),
                  const Text(
                    'Qayerdan olinadi',
                    style: TextStyle(fontWeight: FontWeight.w600, color: Brand.ink),
                  ),
                  const SizedBox(height: 8),
                  SegmentedButton<String>(
                    segments: const [
                      ButtonSegment(value: 'local', label: Text('Do‘kon')),
                      ButtonSegment(value: 'tashkent', label: Text('Toshkent')),
                    ],
                    selected: {_source},
                    onSelectionChanged: (s) => setState(() {
                      _source = s.first;
                      _qty = 1;
                    }),
                  ),
                ],
                const SizedBox(height: 16),
                if (p.priceHidden)
                  Row(
                    children: [
                      Icon(AppIcons.available, size: 18, color: Brand.green),
                      const SizedBox(width: 6),
                      const Text('Mavjud', style: TextStyle(color: Brand.green)),
                    ],
                  )
                else
                  Row(
                    children: [
                      Icon(
                        _canOrderHere ? AppIcons.available : AppIcons.unavailable,
                        size: 18,
                        color: _canOrderHere ? Brand.green : Brand.muted,
                      ),
                      const SizedBox(width: 6),
                      Text(
                        _canOrderHere ? 'Mavjud: $_stock dona' : 'Hozircha mavjud emas',
                        style: TextStyle(color: _canOrderHere ? Brand.green : Brand.muted),
                      ),
                    ],
                  ),
                if (p.warrantyPeriod.isNotEmpty) ...[
                  const SizedBox(height: 16),
                  Container(
                    padding: const EdgeInsets.all(12),
                    decoration: BoxDecoration(
                      color: Brand.surface,
                      border: Border.all(color: Brand.line),
                      borderRadius: BorderRadius.circular(Brand.radius),
                    ),
                    child: Row(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        Icon(AppIcons.warranty, color: Brand.red, size: 20),
                        const SizedBox(width: 10),
                        Expanded(
                          child: Text(
                            'Kafolat: ${p.warrantyPeriod}\n${p.warrantyNote}',
                            style: const TextStyle(fontSize: 13, color: Brand.ink, height: 1.4),
                          ),
                        ),
                      ],
                    ),
                  ),
                ],
                if (p.description.isNotEmpty) ...[
                  const SizedBox(height: 16),
                  Text(p.description, style: const TextStyle(color: Brand.ink, height: 1.45)),
                ],
              ],
            ),
          ),
          if (_detail != null && _detail!.similar.isNotEmpty) ...[
            const Padding(
              padding: EdgeInsets.fromLTRB(16, 24, 16, 10),
              child: Text(
                'O‘xshash mahsulotlar',
                style: TextStyle(fontSize: 17, fontWeight: FontWeight.w700, color: Brand.ink),
              ),
            ),
            SizedBox(
              height: 270,
              child: ListView.separated(
                padding: const EdgeInsets.symmetric(horizontal: 16),
                scrollDirection: Axis.horizontal,
                itemCount: _detail!.similar.length,
                separatorBuilder: (_, _) => const SizedBox(width: 10),
                itemBuilder: (_, i) => SizedBox(width: 160, child: ProductCard(_detail!.similar[i])),
              ),
            ),
          ],
        ],
      ),
      bottomNavigationBar: SafeArea(
        child: Container(
          padding: const EdgeInsets.fromLTRB(16, 10, 16, 10),
          decoration: const BoxDecoration(
            color: Brand.surface,
            border: Border(top: BorderSide(color: Brand.line)),
          ),
          child: p.priceHidden
              ? FilledButton.icon(
                  onPressed: _loginToBuy,
                  icon: Icon(AppIcons.profile, size: 18),
                  label: const Text('Kirish va savatga qo‘shish'),
                )
              : Row(
                  children: [
                    _QtyStepper(
                      value: _qty,
                      max: _stock < 1 ? 1 : _stock,
                      onChanged: _canOrderHere ? (v) => setState(() => _qty = v) : null,
                    ),
                    const SizedBox(width: 12),
                    Expanded(
                      child: FilledButton.icon(
                        onPressed: (_canOrderHere && !_adding) ? _add : null,
                        icon: _adding
                            ? const SizedBox(
                                width: 18,
                                height: 18,
                                child: CircularProgressIndicator(strokeWidth: 2, color: Colors.white),
                              )
                            : Icon(AppIcons.addToCart),
                        label: const Text('Savatga'),
                      ),
                    ),
                  ],
                ),
        ),
      ),
    );
  }
}

class _QtyStepper extends StatelessWidget {
  const _QtyStepper({required this.value, required this.max, required this.onChanged});
  final int value, max;
  final ValueChanged<int>? onChanged;
  @override
  Widget build(BuildContext context) => Container(
    height: 50,
    decoration: BoxDecoration(
      border: Border.all(color: Brand.line),
      borderRadius: BorderRadius.circular(Brand.radius),
    ),
    child: Row(
      children: [
        IconButton(
          onPressed: onChanged == null || value <= 1 ? null : () => onChanged!(value - 1),
          icon: Icon(AppIcons.minus),
        ),
        SizedBox(
          width: 28,
          child: Text(
            '$value',
            textAlign: TextAlign.center,
            style: const TextStyle(fontWeight: FontWeight.w600),
          ),
        ),
        IconButton(
          onPressed: onChanged == null || value >= max ? null : () => onChanged!(value + 1),
          icon: Icon(AppIcons.plus),
        ),
      ],
    ),
  );
}
