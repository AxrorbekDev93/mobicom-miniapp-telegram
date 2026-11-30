"""Canonical pricing; preserve existing Product promotion scope and precedence."""
from decimal import Decimal
from django.utils import timezone
from sales.models import PersonalSale, OutletSale, GlobalSale


def get_region_base_price(product, customer):
    region = str(getattr(customer, "region", "") or "").lower()
    field = {"tashkent": "price_tashkent", "navoiy": "price_navoiy"}.get(region, "price_viloyat")
    return Decimal(str(getattr(product, field)))


def build_price_maps(product_ids, customer):
    now = timezone.now()
    scope = dict(product_id__in=product_ids, is_active=True)
    dated = dict(scope, starts_at__lte=now, ends_at__gte=now)
    queries = {
        "outlet": OutletSale.objects.filter(**scope).order_by("product_id", "-created_at", "-id"),
        # Store scope is deliberately unchanged until its business rule is confirmed.
        "global": GlobalSale.objects.filter(**dated).order_by("product_id", "-created_at", "-id"),
        "personal": PersonalSale.objects.filter(customer=customer, **dated).order_by("product_id", "-created_at", "-id") if customer and customer.pk else [],
    }
    from products.fixed_price_models import FixedProductPrice
    maps = {"fixed": {row.product_id: row for row in FixedProductPrice.objects.filter(product_id__in=product_ids, is_active=True)}}
    for kind, rows in queries.items():
        maps[kind] = {}
        for sale in rows:
            maps[kind].setdefault(sale.product_id, sale)
    return maps


def calculate_final_price(product, customer, *, price_maps=None):
    from core.currency import default_currency
    from cart.services import CartValidationError
    if product.currency != default_currency():
        raise CartValidationError("PRICE_CURRENCY_MISMATCH")
    maps = price_maps if price_maps is not None else build_price_maps([product.pk], customer)
    fixed = maps.get('fixed', {}).get(product.pk)
    if fixed is not None:
        # One authoritative workbook price. No second outlet/personal/global
        # discount, and no automatic exposure in the generic global-sale shelf.
        return dict(currency='USD', price_type='fixed', base_price=fixed.regular_usd,
                    final_price=fixed.sale_usd, discount_percent=fixed.percent,
                    old_price=fixed.regular_usd, new_price=fixed.sale_usd, percent=fixed.percent)
    kind, base, final, percent = "regular", get_region_base_price(product, customer), None, Decimal("0")
    final = base
    for candidate in ("outlet", "personal", "global"):
        sale = maps[candidate].get(product.pk)
        if sale and sale.currency == product.currency:
            kind = candidate
            base, final, percent = map(lambda value: Decimal(str(value)), (sale.old_price, sale.new_price, sale.percent))
            break
    return dict(currency=product.currency, price_type=kind, base_price=base, final_price=final,
                discount_percent=percent, old_price=base, new_price=final, percent=percent)
