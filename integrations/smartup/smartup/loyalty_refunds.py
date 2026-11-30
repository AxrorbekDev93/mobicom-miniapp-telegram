"""Production contract audited against loyalty.models and loyalty.services."""
from decimal import Decimal
from importlib import import_module
from django.apps import apps
from django.conf import settings
from django.db import connection
from django.db.models import Sum
from django.utils.module_loading import import_string


def refund_cashback(*, correction, amount, idempotency_key):
    from .currency_units import source_amount
    if not connection.in_atomic_block:
        raise RuntimeError('refund_requires_atomic_consumer')
    Account = apps.get_model('loyalty', 'LoyaltyAccount')
    Ledger = apps.get_model('loyalty', 'LoyaltyLedger')
    # Consumer holds Customer then Order, matching production checkout/settlement.
    account = Account.objects.select_for_update().get(customer_id=correction.customer_id)
    snapshot = apps.get_model('loyalty','OrderCashback').objects.filter(order_id=correction.order_id).values_list('snapshot',flat=True).first() or {}
    spend_reference = snapshot.get('spend_reference') or f'order:{correction.order_id}:spend'
    spend = Ledger.objects.get(order_id=correction.order_id, account=account,
                               reference=spend_reference, kind='SPEND')
    reference = f'smartup-refund:{idempotency_key}'
    previous = Ledger.objects.filter(reference=reference).first()
    if previous:
        if previous.account_id != account.pk or previous.order_id != correction.order_id or source_amount(previous,correction.order.currency) != amount:
            raise ValueError('refund_idempotency_conflict')
        return {'transaction_id': str(previous.pk), 'refunded_amount': source_amount(previous,correction.order.currency)}
    reversal = Ledger.objects.filter(reversal_of=spend).first()
    refunded = sum((source_amount(entry,correction.order.currency) for entry in Ledger.objects.filter(order_id=correction.order_id, account=account,
        kind='ADJUSTMENT', reference__startswith='smartup-refund:')),Decimal(0))
    remaining = Decimal(0) if reversal else max(Decimal(0),-source_amount(spend,correction.order.currency)-refunded)
    if remaining == 0:
        cover = reversal or Ledger.objects.filter(order_id=correction.order_id,
            account=account, kind='ADJUSTMENT', reference__startswith='smartup-refund:').order_by('-pk').first()
        if cover is None:
            raise ValueError('refund_coverage_missing')
        return {'transaction_id': str(cover.pk), 'refunded_amount': Decimal(0), 'covered_by_existing_refund': True}
    amount = min(amount, remaining)
    post_entry = import_string(getattr(settings, 'SMARTUP_LOYALTY_POST_ENTRY', 'loyalty.services.post_entry'))
    module_path = getattr(settings, 'SMARTUP_LOYALTY_POST_ENTRY', 'loyalty.services.post_entry').rsplit('.', 1)[0]
    if not getattr(import_module(module_path), 'SMARTUP_PARTIAL_REFUND_SAFE', False):
        raise RuntimeError('loyalty_cancellation_patch_required')
    entry = post_entry(account, 'ADJUSTMENT', amount, reference, order=correction.order,
                       description=f'SMARTUP_CASHBACK_REFUND: Smartup #{correction.reconciliation.deal_id}: {correction.correction_type}')
    return {'transaction_id': str(entry.pk), 'refunded_amount': source_amount(entry,correction.order.currency)}
