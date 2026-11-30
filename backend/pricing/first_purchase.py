"""Order-level eligibility applied to canonical unit prices; never replaces promotion selection."""
from decimal import Decimal, ROUND_HALF_UP
from customers.first_purchases import progress_for, PERCENT
from core.currency import default_currency, money


def apply_first_purchase(customer, rows, *, reserved_order=None):
    progress = progress_for(customer)
    if reserved_order is not None:
        from customers.models import FirstPurchaseUsage,FirstPurchaseProgress
        if reserved_order.customer_id != customer.pk or reserved_order.status != 'new':
            raise ValueError('INVALID_RESERVED_ORDER')
        progress=dict(progress)
        record=FirstPurchaseProgress.objects.filter(customer=customer).first()
        usage=FirstPurchaseUsage.objects.filter(order=reserved_order,state='reserved').first()
        if record and reserved_order.pk <= record.cycle_after_order_id:
            progress['available_count']=0
        elif usage:
            progress['available_count']+=1
    subtotal = sum((row['line_total'] for row in rows), Decimal('0.00'))
    amount = Decimal('0.00')
    if progress['available_count'] > 0:
        for row in rows:
            pricing = row['pricing']
            price = Decimal(str(pricing['final_price']))
            if default_currency() == 'USD':
                # Round the line discount once; small unit prices keep the 3% benefit.
                gross = money(price * row['quantity'])
                line_discount = money(gross * Decimal(PERCENT) / 100)
                final_total = gross - line_discount
                unit = (final_total / row['quantity']).quantize(Decimal('.000001'),rounding=ROUND_HALF_UP)
                if money(unit * row['quantity']) != final_total:
                    raise ValueError('UNIT_PRICE_PRECISION_UNSUPPORTED')
                if line_discount:
                    pricing['before_first_purchase_price'] = price
                    pricing['first_purchase_discount_percent'] = PERCENT
                    pricing['final_price'] = unit
                    row['line_total'] = final_total
                    amount += line_discount
                continue
            # Currency rounding is per unit, so price × quantity remains exact everywhere.
            discount = (price * Decimal(PERCENT) / 100).quantize(Decimal('.01'), rounding=ROUND_HALF_UP)
            if discount <= 0:
                continue
            pricing['before_first_purchase_price'] = price
            pricing['first_purchase_discount_percent'] = PERCENT
            pricing['final_price'] = price-discount
            row['line_total'] = pricing['final_price'] * row['quantity']
            amount += discount * row['quantity']
    return {'percent': PERCENT, 'amount': amount, 'subtotal': subtotal, 'applied': amount > 0}


def checkout_breakdown(rows, promotion):
    """JSON-safe immutable money snapshot. All values originate in server pricing."""
    gross = sum((Decimal(str(row['pricing']['base_price'])) * row['quantity'] for row in rows), Decimal('0.00'))
    before = promotion['subtotal']
    money = lambda value: format(value, '.2f')
    return {
        'subtotal': money(gross),
        'existing_discount': money(gross - before),
        'amount_before_first_purchase_discount': money(before),
        'first_purchase_discount': {'percent': promotion['percent'], 'amount': money(promotion['amount'])},
        'final_total': money(before - promotion['amount']),
    }
