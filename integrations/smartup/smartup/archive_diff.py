"""Pure SENT vs FINAL comparison. Combined margins are not cashback evidence."""
from decimal import Decimal, ROUND_DOWN, ROUND_HALF_UP
from .payload import number
from .errors import ValidationIssue


def compare_contract(contract, detail, quantity_field):
    if quantity_field not in ('sold_quant', 'delivery_quant', 'return_quant'):
        raise ValidationIssue('remote_quantity_policy_unknown')
    if detail.get('services_present') or str(detail['deal_data'].get('deal_id')) != contract['deal_id']:
        raise ValidationIssue('remote_order_mismatch')
    header = detail['deal_data']
    for field, key in [('person_id', 'customer_smartup_id'), ('room_id', 'room_id')]:
        if field in header and str(header[field]) != str(contract.get(key)):
            raise ValidationIssue('remote_order_mismatch')
    original, remote = {}, {}
    for row in contract['lines']:
        if number(row['sent_qty']) <= 0:
            continue
        key = row['smartup_product_id']
        target = original.setdefault(key, {'qty': Decimal(0), 'cashback': Decimal(0), 'discount': Decimal(0),
                                          'catalog': Decimal(0), 'sku': row['code']})
        for field, source in [('qty', 'sent_qty'), ('cashback', 'cashback_share'),
                              ('discount', 'sent_discount_total'), ('catalog', 'sent_catalog_total')]:
            target[field] += number(row[source])
    for row in detail['products']:
        key = str(row['product_id'])
        if quantity_field not in row or key in remote:
            raise ValidationIssue('remote_order_mismatch')
        qty, price, margin = number(row[quantity_field]), number(row['price']), number(row.get('margin') or 0)
        if qty < 0 or price < 0 or row.get('margin_kind') not in ('A', 'P', ''):
            raise ValidationIssue('remote_order_mismatch')
        discount = max(Decimal(0), -(margin * qty if row['margin_kind'] == 'A' else margin * qty * price / 100))
        remote[key] = {'qty': qty, 'price': price, 'discount': discount}
    events, corrections, ambiguous = [], [], False
    for key in sorted(original.keys() | remote.keys()):
        old, new = original.get(key), remote.get(key)
        if old is None:
            events.append({'type': 'PRODUCT_ADDED', 'product_id': key})
            continue
        new = new or {'qty': Decimal(0), 'price': Decimal(0), 'discount': Decimal(0)}
        retained = min(old['qty'], new['qty'])
        removed = old['qty'] - retained
        proportional_left = (old['cashback'] * retained / old['qty']).quantize(Decimal('.01'), rounding=ROUND_HALF_UP)
        loss = old['cashback'] - proportional_left
        if old['discount'] == old['cashback']:
            actual = new['discount'] * retained / new['qty'] if new['qty'] else Decimal(0)
            actual_left = min(old['cashback'], actual.quantize(Decimal('.01'), rounding=ROUND_HALF_UP))
            # Attribute a single economic loss across audit events, not twice.
            loss = min(loss, old['cashback'] - actual_left)
        kind = ('PRODUCT_REMOVED' if not new['qty'] else 'QUANTITY_REDUCED' if removed else
                'QUANTITY_INCREASED' if new['qty'] > old['qty'] else 'UNCHANGED')
        events.append({'type': kind, 'product_id': key, 'sent_qty': str(old['qty']), 'final_qty': str(new['qty'])})
        if removed:
            corrections.append({'type': kind, 'product_id': key, 'sku': old['sku'], 'qty_delta': str(-removed), 'amount': str(loss)})
        if retained:
            if old['catalog'] / old['qty'] != new['price']:
                events.append({'type': 'PRICE_CHANGED', 'product_id': key})
            expected_discount = old['discount'] * retained / old['qty']
            # Extra quantities cannot preserve an original unit's lost discount.
            actual_discount = new['discount'] * retained / new['qty']
            if actual_discount != expected_discount:
                events.append({'type': 'DISCOUNT_CHANGED', 'product_id': key})
            cashback_left = old['cashback'] - loss
            if actual_discount < expected_discount and cashback_left:
                other = (old['discount'] - old['cashback']) * retained / old['qty']
                if actual_discount == 0:
                    missing = cashback_left
                elif other == 0:
                    missing = max(Decimal(0), cashback_left - actual_discount.quantize(Decimal('.01'), rounding=ROUND_HALF_UP))
                else:
                    # Smartup stores ONE combined margin. Inferring which part
                    # an operator removed would refund promo money as cashback.
                    ambiguous = True
                    continue
                if missing:
                    corrections.append({'type': 'CASHBACK_DISCOUNT_REMOVED', 'product_id': key,
                                        'sku': old['sku'], 'amount': str(missing.quantize(Decimal('.01'), rounding=ROUND_DOWN))})
    return {'events': events, 'corrections': corrections, 'manual_review': ambiguous}
