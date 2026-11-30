"""Archive earnings: immutable calculator allocations, no policy/price inference."""
from decimal import Decimal, ROUND_HALF_UP
import hashlib
from django.apps import apps
from django.conf import settings
from django.db import connection
from django.db.models import Sum
from django.utils.module_loading import import_string
from .errors import ValidationIssue
from .payload import number

VERSION = 'archive-earn-v1'
ZERO = Decimal(0)


def money(value):
    return number(value).quantize(Decimal('.01'), rounding=ROUND_HALF_UP)


def enrich_earned(contract, source, originals):
    if source.get('earned_calculation_version') != VERSION:
        contract['earned_status'] = 'legacy_unsupported'
        return
    allocations = source.get('loyalty_items', [])
    indexed = {str(row['order_item_id']): row for row in allocations}
    if len(indexed) != len(allocations) or set(indexed) != set(originals):
        raise ValidationIssue('earned_allocation_mismatch')
    total = money(source['cashback']['cashback_to_earn'])
    if sum((money(r['cashback_earned']) for r in allocations), ZERO) != total:
        raise ValidationIssue('earned_allocation_mismatch')
    for row in contract['lines']:
        key = str(row['source_order_item_id'])
        original, allocation = originals[key], indexed[key]
        qty, amount = number(allocation['quantity']), money(allocation['cashback_earned'])
        if (qty <= 0 or qty != original.quantity or amount < 0
                or str(allocation['product_sap_id']) != str(original.product_sap_id)
                or str(allocation['store_code']) != str(original.store_code)
                or allocation['source_type'] != original.source_type
                or not 0 <= number(row['sent_qty']) <= qty
                or (amount and not allocation.get('cashback_eligible'))):
            raise ValidationIssue('earned_allocation_mismatch')
        row.update(requested_qty=str(qty), provisional_earned=str(amount),
                   earned_allocation='total_times_retained_over_requested_half_up',
                   cashback_eligible=bool(allocation.get('cashback_eligible')))
    contract.update(earned_calculation_version=VERSION,
        earned_calculation_source=source['earned_calculation_source'],
        earned_status=source['earned_state'], original_provisional_cashback_earned=str(total),
        provisional_cashback_earned=str(sum((money(r['provisional_earned']) for r in contract['lines']), ZERO)))


def calculate_earned(contract, detail, quantity_field):
    try:
        return _calculate_earned(contract, detail, quantity_field)
    except (KeyError, TypeError, ValueError, ArithmeticError):
        raise ValidationIssue('earned_allocation_invalid') from None


def _calculate_earned(contract, detail, quantity_field):
    if contract.get('earned_calculation_version') != VERSION:
        return {'status': 'legacy_unsupported', 'amount': '0', 'reason': 'legacy_earned_allocation_missing'}
    if contract.get('earned_status') != 'pending':
        raise ValidationIssue('earned_snapshot_not_pending')
    if quantity_field not in ('sold_quant', 'delivery_quant', 'return_quant'):
        raise ValidationIssue('remote_quantity_policy_unknown')
    remaining = {str(r['product_id']): number(r[quantity_field]) for r in detail['products']}
    if len(remaining) != len(detail['products']) or any(q < 0 for q in remaining.values()):
        raise ValidationIssue('earned_archive_quantity_invalid')
    lines, total, allocated = [], ZERO, ZERO
    ids = set()
    # Duplicate SKUs across original items consume the final quantity once in ID order.
    for row in sorted(contract['lines'], key=lambda r: int(r['source_order_item_id'])):
        identity = str(row['source_order_item_id'])
        if identity in ids:
            raise ValidationIssue('earned_allocation_duplicate')
        ids.add(identity)
        key = str(row['smartup_product_id'])
        requested, sent = number(row['requested_qty']), number(row['sent_qty'])
        provisional = money(row['provisional_earned'])
        if requested <= 0 or not ZERO <= sent <= requested or provisional < 0 or (provisional and not row['cashback_eligible']):
            raise ValidationIssue('earned_allocation_invalid')
        retained = min(requested, sent, remaining.get(key, ZERO))
        remaining[key] = max(ZERO, remaining.get(key, ZERO) - retained)
        earned = money(provisional * retained / requested)
        allocated += provisional
        total += earned
        lines.append({'order_item_id': identity, 'sku': row['code'], 'product_id': key,
                      'requested_qty': str(requested), 'sent_qty': str(sent),
                      'eligible_final_qty': str(retained), 'provisional_earned': str(provisional),
                      'amount': str(earned)})
    if allocated != money(contract['provisional_cashback_earned']):
        raise ValidationIssue('earned_allocation_total_mismatch')
    original_ids = {str(r['smartup_product_id']) for r in contract['lines']}
    return {'status': 'ready', 'version': VERSION, 'amount': str(total),
            'provisional_earned': str(allocated), 'eligible_original_products': lines,
            'excluded_removed_products': [r for r in lines if number(r['eligible_final_qty']) < number(r['requested_qty'])],
            'excluded_added_products': [str(r['product_id']) for r in detail['products'] if str(r['product_id']) not in original_ids]}


def add_earned_correction(job, evidence):
    from .models import SmartupCorrection
    from .archive_worker import event
    if evidence['status'] != 'ready':
        event(job, 'earn_manual_review', evidence, True)
        return
    amount = money(evidence['amount'])
    # Stable economic identity: changes to calculation versions cannot re-credit a deal.
    key = hashlib.sha256(f'{job.deal_id}:CASHBACK_EARN'.encode()).hexdigest()
    if amount > 0:
        _, created = SmartupCorrection.objects.get_or_create(idempotency_key=key, defaults={
            'reconciliation': job, 'order_id': job.contract['order_id'],
            'customer_id': job.contract['customer_id'], 'correction_type': 'CASHBACK_EARN',
            'refund_amount': amount, 'reason': dict(evidence, deal_id=job.deal_id,
                customer_smartup_id=job.contract['customer_smartup_id'])})
        if created:
            event(job, 'cashback_earn_requested', evidence, True)
    else:
        event(job, 'cashback_earn_zero', evidence)


def cancel_earned_correction(job):
    """A zero-money instruction lets Connector 1 persist cancellation atomically."""
    from .models import SmartupCorrection
    if job.contract.get('earned_calculation_version') != VERSION:
        return
    key = hashlib.sha256(f'{job.deal_id}:CASHBACK_EARN_CANCEL'.encode()).hexdigest()
    SmartupCorrection.objects.get_or_create(idempotency_key=key, defaults={
        'reconciliation': job, 'order_id': job.contract['order_id'],
        'customer_id': job.contract['customer_id'], 'correction_type': 'CASHBACK_EARN_CANCEL',
        'refund_amount': ZERO, 'reason': {'version': VERSION, 'deal_id': job.deal_id,
            'customer_smartup_id': job.contract['customer_smartup_id'], 'amount': '0', 'status': 'cancelled'}})


def cancel_pending_earned(correction):
    if not connection.in_atomic_block:
        raise RuntimeError('earn_cancel_requires_atomic_consumer')
    Record = apps.get_model('loyalty', 'OrderCashback')
    record = Record.objects.select_for_update().get(order_id=correction.order_id)
    if record.snapshot.get('earned_calculation_version') != VERSION:
        raise ValidationIssue('legacy_earn_unsupported')
    deals = dict(record.snapshot.get('earned_final_deals', {}))
    deals[correction.reconciliation.deal_id] = {'status': 'cancelled', 'amount': '0'}
    record.snapshot = dict(record.snapshot, earned_final_deals=deals)
    if not correction.reconciliation.sync.parent_id:
        record.snapshot['earned_state'] = 'cancelled'
    record.save(update_fields=['snapshot'])


def credit_earned(*, correction, amount, idempotency_key):
    from .currency_units import source_amount
    if not connection.in_atomic_block:
        raise RuntimeError('earn_requires_atomic_consumer')
    Account = apps.get_model('loyalty', 'LoyaltyAccount')
    Ledger = apps.get_model('loyalty', 'LoyaltyLedger')
    Record = apps.get_model('loyalty', 'OrderCashback')
    record = Record.objects.select_for_update().get(order_id=correction.order_id)
    c = correction.reconciliation.contract
    if (record.snapshot.get('earned_calculation_version') != VERSION
            or c.get('earned_calculation_version') != VERSION):
        raise ValidationIssue('legacy_earn_unsupported')
    reference = f'smartup-earn:{idempotency_key}'
    previous = Ledger.objects.filter(reference=reference).first()
    if previous:
        if previous.order_id != correction.order_id or previous.account.customer_id != correction.customer_id or previous.kind != 'EARN' or source_amount(previous,correction.order.currency) != amount:
            raise ValidationIssue('earn_idempotency_conflict')
        return str(previous.pk)
    if correction.order.status == 'cancelled' or record.snapshot.get('earned_state') == 'cancelled' or record.snapshot.get('earned_final_deals', {}).get(correction.reconciliation.deal_id, {}).get('status') == 'cancelled':
        raise ValidationIssue('earned_order_cancelled')
    if Ledger.objects.filter(order_id=correction.order_id, kind='EARN').exclude(reference__startswith='smartup-earn:').exists():
        raise ValidationIssue('legacy_earn_already_credited')
    # Check the frozen archive evidence again before moving any money.
    archive = correction.reconciliation.sync.archive_snapshots.order_by('-pk').first()
    if archive is None:
        raise ValidationIssue('earned_archive_missing')
    result = calculate_earned(c, {'products': archive.products}, archive.quantity_policy)
    if result['status'] != 'ready' or money(result['amount']) != amount:
        raise ValidationIssue('earned_correction_mismatch')
    credited = sum((source_amount(entry,correction.order.currency) for entry in Ledger.objects.filter(order_id=correction.order_id, kind='EARN', reference__startswith='smartup-earn:')),ZERO)
    if amount <= 0 or credited + amount > money(c['original_provisional_cashback_earned']):
        raise ValidationIssue('earned_cap_exceeded')
    account, _ = Account.objects.get_or_create(customer_id=correction.customer_id)
    post_entry = import_string(getattr(settings, 'SMARTUP_LOYALTY_POST_ENTRY', 'loyalty.services.post_entry'))
    entry = post_entry(account, 'EARN', amount, reference, order=correction.order,
                       description=f'SMARTUP_CASHBACK_EARN: Smartup #{correction.reconciliation.deal_id}')
    # Multiple store deals may settle independently; actual ledger is authoritative.
    record.snapshot = dict(record.snapshot, earned_state='credited', credited_cashback_earned=str(credited + amount))
    record.save(update_fields=['snapshot'])
    return str(entry.pk)
