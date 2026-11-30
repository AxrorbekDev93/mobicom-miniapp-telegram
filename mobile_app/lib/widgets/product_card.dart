import 'package:flutter/material.dart';

import '../api.dart';
import '../auth_gate.dart';
import '../icons.dart';
import '../models.dart';
import '../screens/product_screen.dart';
import '../state.dart';
import '../ui.dart';

/// Product tile used in feeds and lists: soft image well with badges, two-line name,
/// price block (old price, cashback) and a quick "add to cart" button.
class ProductCard extends StatefulWidget {
  const ProductCard(this.product, {super.key});
  final Product product;

  @override
  State<ProductCard> createState() => _ProductCardState();
}

class _ProductCardState extends State<ProductCard> {
  bool _adding = false;

  Future<void> _add() async {
    var p = widget.product;
    final state = AppScope.read(context);
    // Guest: sign in first, then add right away with the customer's own store / stock.
    if (!await requireLogin(context) || !mounted) return;
    setState(() => _adding = true);
    try {
      if (p.priceHidden) {
        p = (await state.api.product(p.id)).product;
        if (!p.canOrder) {
          if (mounted) toast(context, 'Bu mahsulot do‘koningizda mavjud emas', error: true);
          return;
        }
      }
      await state.api.addToCart(p.sapId, p.bestSource, 1);
      await state.refreshCart();
      if (mounted) toast(context, 'Savatchaga qo‘shildi');
    } on ApiException catch (e) {
      if (mounted) toast(context, e.message, error: true);
    } catch (_) {
      if (mounted) toast(context, 'Qo‘shib bo‘lmadi', error: true);
    } finally {
      if (mounted) setState(() => _adding = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final p = widget.product;
    return Material(
      color: Brand.surface,
      clipBehavior: Clip.antiAlias,
      shape: RoundedRectangleBorder(
        borderRadius: BorderRadius.circular(14),
        side: const BorderSide(color: Brand.line),
      ),
      child: InkWell(
        onTap: () => Navigator.of(context).push(
          MaterialPageRoute(
            builder: (_) => ProductScreen(productId: p.id, initial: p),
          ),
        ),
        child: Padding(
          padding: const EdgeInsets.only(bottom: 8),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              // photo fills the top of the card edge to edge (clipped by the card's rounded corners)
              Expanded(
                child: ColoredBox(
                  color: Colors.white,
                  child: Stack(
                    children: [
                      Positioned.fill(
                        child: Opacity(
                          opacity: p.available ? 1 : .45,
                          child: NetImage(p.imageUrl, fit: BoxFit.cover),
                        ),
                      ),
                      Positioned(
                        left: 8,
                        top: 8,
                        child: Wrap(
                          spacing: 4,
                          runSpacing: 4,
                          children: [
                            if (p.isDiscounted) _Badge('−${p.discountPercent.round()}%', Brand.red),
                            if (p.isNew) const _Badge('Yangi', Brand.ink),
                          ],
                        ),
                      ),
                      if (p.cashbackPercent > 0)
                        Positioned(
                          left: 8,
                          bottom: 8,
                          child: _Badge(
                            '${pct(p.cashbackPercent)}% keshbek',
                            Brand.green,
                            icon: AppIcons.cashback,
                            soft: true,
                          ),
                        ),
                    ],
                  ),
                ),
              ),
              Padding(
                padding: const EdgeInsets.fromLTRB(10, 8, 8, 0),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    SizedBox(
                      height: 34,
                      child: Text(
                        p.name,
                        maxLines: 2,
                        overflow: TextOverflow.ellipsis,
                        style: const TextStyle(fontSize: 13, color: Brand.ink, height: 1.3),
                      ),
                    ),
                    const SizedBox(height: 6),
                    Row(
                      crossAxisAlignment: CrossAxisAlignment.end,
                      children: [
                        Expanded(
                          child: Column(
                            crossAxisAlignment: CrossAxisAlignment.start,
                            children: [
                              if (p.priceHidden) ...[
                                const SizedBox(height: 14),
                                const Row(
                                  children: [
                                    Icon(AppIcons.lock, size: 13, color: Brand.muted),
                                    SizedBox(width: 5),
                                    Flexible(
                                      child: Text(
                                        'Narxni ko‘rish',
                                        maxLines: 1,
                                        overflow: TextOverflow.ellipsis,
                                        style: TextStyle(
                                          fontSize: 12.5,
                                          color: Brand.muted,
                                          fontWeight: FontWeight.w500,
                                        ),
                                      ),
                                    ),
                                  ],
                                ),
                                const SizedBox(height: 4),
                                const Text('Mavjud', style: TextStyle(fontSize: 11.5, color: Brand.green)),
                              ] else ...[
                                SizedBox(
                                  height: 14,
                                  child: p.isDiscounted
                                      ? Text(
                                          money(p.basePrice, p.currency),
                                          style: const TextStyle(
                                            fontSize: 11,
                                            color: Brand.muted,
                                            decoration: TextDecoration.lineThrough,
                                          ),
                                        )
                                      : null,
                                ),
                                FittedBox(
                                  fit: BoxFit.scaleDown,
                                  alignment: Alignment.centerLeft,
                                  child: Text(
                                    money(p.finalPrice, p.currency),
                                    style: TextStyle(
                                      fontSize: 16,
                                      fontWeight: FontWeight.w700,
                                      letterSpacing: -.2,
                                      color: p.isDiscounted ? Brand.red : Brand.ink,
                                    ),
                                  ),
                                ),
                                const SizedBox(height: 2),
                                Text(
                                  p.canOrder ? 'Mavjud: ${p.stockFor(p.bestSource)} dona' : 'Mavjud emas',
                                  maxLines: 1,
                                  overflow: TextOverflow.ellipsis,
                                  style: TextStyle(fontSize: 11.5, color: p.canOrder ? Brand.green : Brand.muted),
                                ),
                              ],
                            ],
                          ),
                        ),
                        const SizedBox(width: 6),
                        _CartButton(enabled: p.available && !_adding, busy: _adding, onTap: _add),
                      ],
                    ),
                  ],
                ),
              ),
            ],
          ),
        ),
      ),
    );
  }
}

class _Badge extends StatelessWidget {
  const _Badge(this.text, this.color, {this.icon, this.soft = false});
  final String text;
  final Color color;
  final IconData? icon;
  final bool soft;

  @override
  Widget build(BuildContext context) {
    final fg = soft ? color : Colors.white;
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 7, vertical: 3),
      decoration: BoxDecoration(
        color: soft ? Colors.white : color,
        borderRadius: BorderRadius.circular(20),
        border: soft ? Border.all(color: color.withValues(alpha: .25)) : null,
      ),
      child: Row(
        mainAxisSize: MainAxisSize.min,
        children: [
          if (icon != null) ...[Icon(icon, size: 11, color: fg), const SizedBox(width: 4)],
          Text(
            text,
            style: TextStyle(color: fg, fontSize: 10.5, fontWeight: FontWeight.w600, height: 1.1),
          ),
        ],
      ),
    );
  }
}

class _CartButton extends StatelessWidget {
  const _CartButton({required this.enabled, required this.busy, required this.onTap});
  final bool enabled, busy;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) => Material(
    color: enabled || busy ? Brand.red : Brand.line,
    borderRadius: BorderRadius.circular(10),
    child: InkWell(
      borderRadius: BorderRadius.circular(10),
      onTap: enabled ? onTap : null,
      child: SizedBox(
        width: 36,
        height: 36,
        child: Center(
          child: busy
              ? const SizedBox(
                  width: 16,
                  height: 16,
                  child: CircularProgressIndicator(strokeWidth: 2, color: Colors.white),
                )
              : Icon(AppIcons.addToCart, size: 17, color: enabled ? Colors.white : Brand.muted),
        ),
      ),
    ),
  );
}
