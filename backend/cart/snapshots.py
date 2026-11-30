from decimal import Decimal
from pricing.services import build_price_maps
from .serializers import CartItemSerializer
from .quotes import make_quote


def cart_snapshot(customer, items, use_cashback=False, *, promo_code=None, strict_promo=False):
    items = list(items)
    maps = build_price_maps([item.product_id for item in items], customer)
    rows = CartItemSerializer(items, many=True, context={"customer": customer, "price_maps": maps}).data
    from core.currency import default_currency
    if default_currency() == 'USD':
        from .services import CartValidationError
        for row in rows:
            pricing=row['pricing'];price=Decimal(str(pricing['final_price']))
            if Decimal(str(pricing['base_price'])) <= 0 or price < 0 or (price == 0 and pricing['price_type']=='regular'):
                raise CartValidationError('PRICE_UNAVAILABLE',[{'sap_id':row['sap_id']}])
            if price > 0 and Decimal(str(row['line_total'])) <= 0:
                raise CartValidationError('MINIMUM_LINE_AMOUNT',[{'sap_id':row['sap_id']}])
    from pricing.first_purchase import apply_first_purchase, checkout_breakdown
    promotion = apply_first_purchase(customer, rows)
    from .models import Cart
    from sales.promo import apply
    if promo_code is None:
        promo_code = Cart.objects.filter(customer=customer).values_list("promo_code", flat=True).first() or ""
    breakdown = checkout_breakdown(rows, promotion)
    promo = apply(customer, items, rows, promo_code, strict=strict_promo)
    if promo:
        breakdown["promo"] = promo
        breakdown["final_total"] = format(sum((Decimal(str(r["line_total"])) for r in rows), Decimal("0.00")), ".2f")
    from loyalty.services import quote
    loyalty = quote(customer, items, rows, use_cashback)
    if promo:
        loyalty["promo"] = promo  # Signed quote also binds identity and applicability, not just amount.
    from .uzs_reference import checkout_uzs_total
    uzs_total=checkout_uzs_total(customer,items,rows)
    return {"currency":default_currency(), "promo":promo, "loyalty":loyalty, "discount_breakdown": breakdown, "first_purchase_discount": promotion, "items": rows, "total_qty": sum(row["quantity"] for row in rows),
            "uzs_total_amount":format(uzs_total,'.2f') if uzs_total is not None else None,
            "total_amount": Decimal(loyalty["final_payable"]),
            "checkout_quote": make_quote(customer, rows, loyalty)}
