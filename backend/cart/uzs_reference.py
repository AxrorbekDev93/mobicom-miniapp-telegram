"""Informational UZS checkout total; billing and cashback remain entirely USD."""
from decimal import Decimal, InvalidOperation
from django.core.exceptions import ValidationError
from core.currency import default_currency,decimal,money
from pricing.services import get_region_base_price


def checkout_uzs_total(customer,items,rows):
    if default_currency()!='USD' or not items or len(items)!=len(rows):return None
    region=str(getattr(customer,'region','') or '').lower()
    field={'tashkent':'price_tashkent_uzs','navoiy':'price_navoiy_uzs'}.get(region,'price_viloyat_uzs')
    from products.fixed_price_models import FixedProductPrice
    fixed_prices={p.product_id:p for p in FixedProductPrice.objects.filter(product_id__in=[i.product_id for i in items],is_active=True)}
    total=Decimal('0')
    try:
        for item,row in zip(items,rows):
            product=item.product
            if product.currency!='USD' or not product.dual_prices_updated_at:return None
            usd=decimal(get_region_base_price(product,customer))
            uzs=decimal(getattr(product,field))
            fixed=fixed_prices.get(product.pk)
            if fixed is not None:
                usd=fixed.sale_usd;uzs=fixed.sale_uzs
            # eligible_amount already includes every product/promo/first-order
            # discount and the redemption allocated to this line by USD quote().
            payable=decimal(row['cashback']['eligible_amount'])
            if usd<=0 or uzs<=0 or payable<0 or payable>decimal(row['line_total']):return None
            total+=payable*uzs/usd
        return money(total)
    except (ValidationError,InvalidOperation,KeyError,TypeError,ValueError,ZeroDivisionError):
        # Never present a partial cart as the complete so'm total.
        return None
