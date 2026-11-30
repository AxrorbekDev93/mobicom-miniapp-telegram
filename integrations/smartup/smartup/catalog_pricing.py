"""Frozen Smartup catalogue prices; outlet savings are already in its price."""
from decimal import Decimal, ROUND_HALF_UP
from .payload import number
from .errors import ValidationIssue


def catalog_price(item):
    base = number(item.base_price)
    if getattr(item, 'price_type', '') != 'outlet':
        return base
    percent = number(item.discount_percent)
    if base < 0 or not Decimal(0) <= percent <= Decimal(100):
        raise ValidationIssue('discount_source_mismatch')
    # Use the immutable checkout values, never a mutable current OutletSale.
    return (base * (Decimal(100) - percent) / 100).quantize(
        Decimal('.01'), rounding=ROUND_HALF_UP)


def validate_catalog_source(items, source):
    """Reject legacy/inconsistent outlet percentages rather than guess a price."""
    if not any(getattr(i, 'price_type', '') == 'outlet' for i in items):
        return
    breakdown = source.get('discount_breakdown', {})
    if 'existing_discount' not in breakdown:
        raise ValidationIssue('discount_source_mismatch')
    savings = sum(((number(i.base_price) - catalog_price(i)) * i.quantity
                   for i in items), Decimal(0))
    existing = number(breakdown['existing_discount'])
    if not 0 <= savings <= existing:
        raise ValidationIssue('discount_source_mismatch')
    # For outlet/regular-only carts the frozen aggregate proves the percentage
    # reconstruction agrees with the actual new_price charged at checkout.
    if all(getattr(i, 'price_type', '') in ('outlet', 'regular', '') for i in items):
        if savings != existing:
            raise ValidationIssue('discount_source_mismatch')
    if any(catalog_price(i) < number(i.final_price) for i in items):
        raise ValidationIssue('discount_source_mismatch')
