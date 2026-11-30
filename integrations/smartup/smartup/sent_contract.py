"""Capture cashback separately from promotional money before any remote write."""
from decimal import Decimal, ROUND_DOWN
from .payload import number


def enrich_report(job, payload, report, source=None):
    root = job.parent if job.parent_id else job
    source = source or root.original_amounts
    spent = number(source.get('cashback', {}).get('cashback_spent', 0))
    from .catalog_pricing import catalog_price, validate_catalog_source
    source_items = list(getattr(job, '_fresh_originals', None) or root.original_items.all())
    validate_catalog_source(source_items, source)
    catalog_total = sum((catalog_price(i) * i.quantity for i in source_items), Decimal(0))
    discount = catalog_total - number(source['total_amount'])
    if spent < 0 or spent > discount:
        from .errors import ValidationIssue
        raise ValidationIssue('discount_source_mismatch')
    originals = {str(i.source_order_item_id): i for i in (getattr(job, '_fresh_originals', None) or root.original_items.all())}
    report['financial_source'] = source
    from .discounts import allocate_discount
    ordered_originals = sorted(originals.values(), key=lambda item: int(item.source_order_item_id))
    cash_plan = allocate_discount([{'requested_qty': i.quantity, 'sent_qty': i.quantity,
                                   'catalog_price': catalog_price(i)} for i in ordered_originals],
                                 catalog_total - spent, precision=2)
    original_cash = {str(i.source_order_item_id): r['original_discount_total']
                     for i, r in zip(ordered_originals, cash_plan['lines'])}
    # A fraction of the discount actually sent, never a fraction of new archive
    # products. Round down: never invent redeemed money due to SKU rounding.
    for row in report['lines']:
        item = originals.get(row['source_order_item_id'])
        indexes = row['payload_indices']
        row['product_name'] = item.product_name if item else ''
        row['smartup_product_id'] = str(payload['product_ids'][indexes[0]]) if indexes else ''
        share = min(number(row['sent_discount_total']), number(row.get('requested_sent_discount_total', row['sent_discount_total']))) * spent / discount if discount else Decimal(0)
        row['cashback_share'] = str(share.quantize(Decimal('.01'), rounding=ROUND_DOWN))
        row['original_cashback_share'] = str(original_cash[row['source_order_item_id']])
        row['other_discount_share'] = str(number(row['sent_discount_total']) - number(row['cashback_share']))
        row['sent_unit_price'] = str(number(row['sent_final_total']) / number(row['sent_qty'])) if number(row['sent_qty']) else '0'
    # Distribute minor-unit residual deterministically only when full economics
    # were sent. Partitioning is across the original order, never per child.
    if not job.parent_id and all(number(r['shortage_qty']) == 0 for r in report['lines']):
        remaining = spent - sum((number(r['cashback_share']) for r in report['lines']), Decimal(0))
        for row in report['lines']:
            add = min(max(remaining, Decimal(0)), number(row['other_discount_share']))
            row['cashback_share'] = str(number(row['cashback_share']) + add)
            row['other_discount_share'] = str(number(row['other_discount_share']) - add)
            remaining -= add
    order = job.source_order
    breakdown = source.get('discount_breakdown', {})
    other_total = number(source['base_total']) - number(source['line_total_sum'])
    unattributed = other_total if not breakdown else Decimal(0)
    promo = breakdown.get('promo_discount', breakdown.get('promo', 0))
    promo = promo.get('amount', promo.get('discount_amount', 0)) if isinstance(promo, dict) else promo
    report['sent_contract'] = {
        'version': 1, 'order_id': order.pk, 'order_number': order.order_number,
        'customer_id': order.customer_id, 'customer_smartup_id': str(payload['person_id']),
        'source_customer_smartup_id': str(getattr(order.customer, 'smartup_id', '')),
        'customer_name': order.customer.full_name,
        'customer': order.customer.full_name, 'store_code': job.store_code or next(iter(originals.values())).store_code,
        'room_id': str(payload['room_id']), 'representative_id': str(payload['user_id']),
        'currency': str(payload['payment']['currency_id']),
        'currency_code': getattr(order,'currency','UZS'),
        'catalog_total': report['sent_catalog_total'], 'total_discount': report['sent_discount_total'],
        'final_total': report['sent_final_total'], 'original_cashback_spent': str(spent),
        'cashback_spent': str(sum((original_cash[r['source_order_item_id']] for r in report['lines']), Decimal(0))),
        'sent_cashback_discount': str(sum((number(r['cashback_share']) for r in report['lines']), Decimal(0))),
        'discount_breakdown': breakdown, 'promo_discount': str(promo),
        'unattributed_discount': str(unattributed),
        'lines': [dict(r) for r in report['lines']],
    }
    from .earnings import enrich_earned
    enrich_earned(report['sent_contract'], source, originals)
    return report


def enqueue_confirmed(sync, deal_id, sent_at):
    from .models import SmartupReconciliation, SmartupSentSnapshot
    from datetime import timedelta
    sent = SmartupSentSnapshot.objects.filter(sync=sync).first()
    # Historical intent without cashback attribution must never be guessed.
    if not sent or 'sent_contract' not in sent.report:
        return None
    contract = dict(sent.report['sent_contract'], deal_id=deal_id, sent_at=sent_at.isoformat())
    return SmartupReconciliation.objects.get_or_create(sync=sync, defaults={
        'deal_id': deal_id, 'contract': contract, 'next_check_at': sent_at + timedelta(hours=3)})[0]


def seed_confirmed(limit=100):
    """Bounded DB-only handoff recovery. Legacy evidence is reviewed, not guessed."""
    from django.db import transaction
    from .models import SmartupOrderSync, SmartupReconciliation, SmartupReconciliationEvent
    candidates = SmartupOrderSync.objects.filter(synced_at__isnull=False,
        sent_snapshot__isnull=False, reconciliation__isnull=True, children__isnull=True).exclude(smartup_order_id='')
    count = 0
    for sync in candidates.select_related('sent_snapshot').order_by('pk')[:limit]:
        with transaction.atomic():
            if 'sent_contract' in sync.sent_snapshot.report:
                enqueue_confirmed(sync, sync.smartup_order_id, sync.synced_at)
            else:
                # Only existing immutable data is recorded here; no money is
                # reconstructed from the mutable source order for old sends.
                row, created = SmartupReconciliation.objects.get_or_create(sync=sync, defaults={
                    'deal_id': sync.smartup_order_id, 'state': 'MANUAL_REVIEW',
                    'next_check_at': sync.synced_at, 'last_error': 'legacy_cashback_allocation_missing',
                    'contract': {'version': 0, 'deal_id': sync.smartup_order_id,
                                 'order_number': sync.mini_app_order_number,
                                 'sent_at': sync.synced_at.isoformat(),
                                 'legacy_payload': sync.sent_snapshot.payload,
                                 'legacy_report': sync.sent_snapshot.report}})
                if created:
                    SmartupReconciliationEvent.objects.create(reconciliation=row, event='manual_review',
                        data={'reason': 'legacy_cashback_allocation_missing'})
            count += 1
    return count
