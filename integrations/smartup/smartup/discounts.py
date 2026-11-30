"""Protocol-independent monetary plan. NOT a Smartup margin serializer.

Unit order is input line order, then unit ordinal; remainder belongs to the last
units. Stock sends the first units of each line, leaving their discount behind
when units are short. Callers must supply immutable, cross-checked source totals.
"""
from decimal import Decimal
from .payload import number
from .errors import ValidationIssue


def allocate_discount(lines, final_total, precision=2):
    """lines: ordered {requested_qty, sent_qty, catalog_price} dictionaries.

    Return exact line and per-unit discount totals. payload.py serializes signed
    per-unit A margins using the captured frontend contract.
    """
    if not isinstance(precision, int) or not 0 <= precision <= 6 or not lines:
        raise ValidationIssue("discount_source_invalid")
    quantum = Decimal(1).scaleb(-precision)
    parsed = []
    for line in lines:
        qty, sent, price = (number(line[k]) for k in ("requested_qty", "sent_qty", "catalog_price"))
        if qty <= 0 or qty != int(qty) or sent != int(sent) or not 0 <= sent <= qty or price < 0:
            raise ValidationIssue("discount_source_invalid")
        if price.quantize(quantum) != price:
            raise ValidationIssue("discount_precision_unsupported")
        parsed.append((int(qty), int(sent), price))
    catalog = sum((q * p for q, _, p in parsed), Decimal(0))
    final = number(final_total)
    discount = catalog - final
    if final < 0 or discount < 0 or final.quantize(quantum) != final:
        raise ValidationIssue("discount_source_invalid")
    # Water-fill requested units, saturating cheap units first. Preserve the
    # historical equal allocation whenever feasible, including remainder order.
    caps = [max(0, int(price / quantum) - 1) for _, _, price in parsed]
    target = int(discount / quantum)
    if any(price < quantum for _, _, price in parsed) or target > sum(q*c for (q, _, _), c in zip(parsed, caps)):
        raise ValidationIssue("discount_exceeds_unit_price")
    low, high = 0, max(caps)
    while low < high:
        mid = (low + high + 1)//2
        if sum(q*min(mid,c) for (q, _, _),c in zip(parsed,caps)) <= target:
            low = mid
        else:
            high = mid-1
    bases = [min(low,c) for c in caps]
    remainder = target - sum(q*v for (q, _, _),v in zip(parsed,bases))
    extras = [0]*len(parsed)
    for i in range(len(parsed)-1,-1,-1):
        if bases[i] < caps[i]:
            extras[i] = min(parsed[i][0], remainder)
            remainder -= extras[i]
    assert remainder == 0
    result = []
    for (qty, sent, price), base, extra in zip(parsed, bases, extras):
        sent_extra = max(0, sent - (qty-extra))
        original_discount = (base * qty + extra) * quantum
        sent_discount = (base * sent + sent_extra) * quantum
        result.append({
            "unit_discount_base": base * quantum,
            "remainder_units": extra,
            "requested_qty": qty, "sent_qty": sent, "shortage_qty": qty - sent,
            "original_catalog_total": qty * price,
            "original_discount_total": original_discount,
            "original_final_total": qty * price - original_discount,
            "sent_catalog_total": sent * price,
            "sent_discount_total": sent_discount,
            "sent_final_total": sent * price - sent_discount,
            "shortage_catalog_total": (qty - sent) * price,
            "shortage_discount_total": original_discount - sent_discount,
        })
    money_keys = [k for k in result[0] if k.endswith("total")]
    totals = {k: sum((row[k] for row in result), Decimal(0)) for k in money_keys}
    assert totals["original_final_total"] == final
    assert totals["sent_discount_total"] + totals["shortage_discount_total"] == discount
    return {"policy": "capacity_requested_unit_discount_v2", "lines": result, **totals}


def allocate_sku_margins(lines, discount_total, *, precision=2, tolerance=10):
    """One per-unit amount per SKU. Exact bounded integer solution, otherwise
    the nearest representable total within tolerance (ties prefer less discount).
    All arithmetic is in the currency's permitted minor unit.
    """
    from functools import lru_cache
    from math import gcd
    quantum = Decimal(1).scaleb(-precision)
    target_decimal = number(discount_total)
    target = int(target_decimal / quantum)
    if target_decimal < 0 or target * quantum != target_decimal:
        raise ValidationIssue('discount_source_invalid')
    quantities, caps = [], []
    for line in lines:
        q = number(line['quantity'])
        price = number(line['price'])
        if q <= 0 or q != int(q) or price < 0:
            raise ValidationIssue('discount_source_invalid')
        quantities.append(int(q))
        if price < quantum or price.quantize(quantum) != price:
            raise ValidationIssue('discount_source_invalid')
        caps.append(int(price / quantum)-1 if line.get('eligible', True) else 0)
    n = len(lines)
    if not n:
        raise ValidationIssue('zero_stock')
    limit = int(number(tolerance) / quantum)
    if limit < 0:
        raise ValidationIssue('discount_source_invalid')
    suffix_cap, suffix_gcd = [0]*(n+1), [0]*(n+1)
    for i in range(n-1, -1, -1):
        suffix_cap[i] = suffix_cap[i+1] + quantities[i]*caps[i]
        suffix_gcd[i] = gcd(suffix_gcd[i+1], quantities[i] if caps[i] else 0)

    if target > suffix_cap[0]:
        raise ValidationIssue('discount_exceeds_unit_price' if suffix_cap[0] else 'discount_rounding_exceeds_tolerance')

    @lru_cache(maxsize=65536)
    def solve(i, remaining):
        if i == n:
            return () if remaining == 0 else None
        if remaining < 0 or remaining > suffix_cap[i]:
            return None
        if suffix_gcd[i] and remaining % suffix_gcd[i]:
            return None
        q = quantities[i]
        if not suffix_gcd[i+1]:
            if remaining % q == 0 and 0 <= remaining//q <= caps[i]:
                return (remaining//q,) + (0,)*(n-i-1)
            return None
        g = suffix_gcd[i+1]
        common = gcd(q, g)
        if remaining % common:
            return None
        step = g//common
        residue = (remaining//common * pow(q//common, -1, step)) % step if step > 1 else 0
        low = max(0, (remaining-suffix_cap[i+1]+q-1)//q)
        high = min(caps[i], remaining//q)
        first = low + (residue-low) % step
        if first > high:
            return None
        count = (high-first)//step
        preferred = remaining*caps[i]//max(1, suffix_cap[i])
        center = max(0, min(count, (preferred-first)//step))
        for distance in range(max(center, count-center)+1):
            choices = [center] if distance == 0 else [center-distance, center+distance]
            for k in choices:
                if 0 <= k <= count:
                    value = first+k*step
                    tail = solve(i+1, remaining-q*value)
                    if tail is not None:
                        return (value,)+tail
        return None

    g = suffix_gcd[0] or 1
    low, high = max(0,target-limit), min(suffix_cap[0],target+limit)
    first = low + (-low) % g
    totals = sorted(range(first, high+1, g), key=lambda value:(abs(value-target),value))
    for total in totals:
        margins = solve(0,total)
        if margins is not None:
            return {'unit_discounts':[Decimal(x)*quantum for x in margins],
                    'requested_discount_total':target_decimal,
                    'applied_discount_total':Decimal(total)*quantum,
                    'rounding_delta':Decimal(total-target)*quantum}
    raise ValidationIssue('discount_rounding_exceeds_tolerance', {'requested_discount_total':str(target_decimal),'rounding_tolerance':str(tolerance)})
