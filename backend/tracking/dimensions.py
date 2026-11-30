from decimal import Decimal, ROUND_DOWN
from products.models import Category

def category_snapshot(category_id):
    path, labels, seen = [], {}, set()
    current = category_id
    while current:
        if current in seen or len(path) >= 20:
            raise ValueError('INVALID_CATEGORY_HIERARCHY')
        seen.add(current)
        row = Category.objects.filter(pk=current).values('id', 'parent_id', 'name').first()
        if row is None: break
        path.append(row['id']); labels[str(row['id'])] = row['name']; current = row['parent_id']
    return list(reversed(path)), labels


def allocate_amount(total, lines):
    """Largest remainder in integer cents; exact saved total, stable line-ID tie break."""
    if not lines:
        if total: raise ValueError('MISSING_ORDER_LINES')
        return {}
    cents = int((Decimal(total)*100).to_integral_exact())
    weights = {line.pk: max(Decimal('0'), line.line_total) for line in lines}
    base = sum(weights.values())
    if cents < 0 or (base == 0 and cents): raise ValueError('INVALID_ORDER_TOTAL')
    if base == 0: return {line.pk: Decimal('0.00') for line in lines}
    exact = {pk: Decimal(cents)*weight/base for pk,weight in weights.items()}
    result = {pk:int(value.to_integral_value(rounding=ROUND_DOWN)) for pk,value in exact.items()}
    for pk in sorted(result,key=lambda pk: (-(exact[pk]-result[pk]),pk))[:cents-sum(result.values())]: result[pk]+=1
    return {pk:Decimal(value)/100 for pk,value in result.items()}
