"""Source-backed amount guards, including approved zero-discount equivalence."""
from collections import Counter
from decimal import Decimal, ROUND_HALF_UP
from .payload import number
from .errors import ValidationIssue


def zero_margin_key(kind, margin):
    value = number(margin)
    return ('ZERO', value) if kind in ('P', 'A') and value == 0 else (kind, value)


def validate_margin_state(payload, observed, *, discount_total, precision=2):
    """Observed rows: product_id, quantity, price, margin_kind, margin,
    margin_enabled, final_amount. Rows are compared as a multiset, not by UI order.
    Disabled controls are valid only when their effective adjustment is zero.
    """
    try:
        if precision not in range(7):
            raise ValueError()
        quantum = Decimal(1).scaleb(-precision)
        discount = number(discount_total)
        if discount < 0:
            raise ValueError()
        fields = ("product_ids", "quants", "prices", "margin_kinds", "margins")
        if any(not isinstance(payload.get(f), list) for f in fields) or not payload["product_ids"] or len({len(payload[f]) for f in fields}) != 1:
            raise ValueError()
        expected = Counter()
        calculated_discount = Decimal(0)
        expected_final = Decimal(0)
        for pid,q,p,k,m in zip(payload['product_ids'], payload['quants'], payload['prices'],
                               payload['margin_kinds'], payload['margins']):
            q,p,m = number(q),number(p),number(m)
            if k not in ('A','P') or (m != 0 and (k != 'A' or m > 0)):
                raise ValueError()
            base = (q*p).quantize(quantum, rounding=ROUND_HALF_UP)
            adjustment = (q*m).quantize(quantum, rounding=ROUND_HALF_UP)
            calculated_discount -= adjustment
            expected_final += base + adjustment
            expected[(str(pid),q,p,*zero_margin_key(k,m),base+adjustment)] += 1
        if calculated_discount != discount or expected_final != number(payload['payment']['total_amount']):
            raise ValueError()
        actual = Counter()
        for row in observed['lines']:
            pid,q,p = str(row['product_id']),number(row['quantity']),number(row['price'])
            k,m = row['margin_kind'],number(row['margin'])
            if q <= 0 or p < 0 or k not in ('A','P'):
                raise ValueError()
            base = (q*p).quantize(quantum, rounding=ROUND_HALF_UP)
            adjustment = (q*m if k == 'A' else base*m/100).quantize(quantum, rounding=ROUND_HALF_UP)
            if discount == 0 and (m != 0 or adjustment != 0):
                raise ValueError()
            if adjustment and (k != 'A' or row['margin_enabled'] != 'Y'):
                raise ValueError()
            final = number(row['final_amount'])
            if final != base + adjustment or final < 0:
                raise ValueError()
            actual[(pid,q,p,*zero_margin_key(k,m),final)] += 1
        if actual != expected or number(observed['total']) != expected_final:
            raise ValueError()
    except (KeyError, TypeError, ValueError):
        raise ValidationIssue('finalizer_margin_mismatch') from None
    return True
