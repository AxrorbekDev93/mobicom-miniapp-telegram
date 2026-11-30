"""Connector 1 earned-cashback and refund consumer. The adapter MUST use the same DB transaction.

SMARTUP_LOYALTY_REFUND_ADAPTER(correction, amount, idempotency_key) must return
an existing/new unique ledger ID and persist the real balance + ledger atomically
on the default database. External HTTP refunds are not supported by this contract.
"""
from decimal import Decimal
from datetime import timedelta
from django.conf import settings
from django.db import transaction
from django.db.models import Sum, Q
from django.utils import timezone
from django.utils.module_loading import import_string
from orders.models import Order
from customers.models import Customer
from .models import SmartupCorrection, SmartupReconciliation
from .payload import number


def consume_correction_once(adapter=None):
    path = getattr(settings, 'SMARTUP_LOYALTY_REFUND_ADAPTER', '')
    if adapter is None and not path:
        return False
    adapter = adapter or import_string(path)
    pk = SmartupCorrection.objects.filter(Q(next_attempt_at__isnull=True) | Q(next_attempt_at__lte=timezone.now()), status='PENDING').order_by('pk').values_list('pk', flat=True).first()
    if pk is None:
        return False
    try:
        with transaction.atomic():
            candidate = SmartupCorrection.objects.get(pk=pk)
            # One order lock also serializes corrections from different stores.
            Customer.objects.select_for_update().get(pk=candidate.customer_id)
            order = Order.objects.select_for_update().get(pk=candidate.order_id)
            correction = SmartupCorrection.objects.select_for_update().select_related('reconciliation').get(pk=pk)
            if order.smartup_restore_hold:
                correction.status, correction.failure_code = 'MANUAL_REVIEW', 'order_restore_hold'
                correction.save(update_fields=['status', 'failure_code'])
                return True
            if correction.status != 'PENDING' or (correction.next_attempt_at and correction.next_attempt_at > timezone.now()):
                return True
            is_earn = correction.correction_type == 'CASHBACK_EARN'
            correction.order = order
            if correction.correction_type == 'CASHBACK_EARN_CANCEL':
                from .earnings import cancel_pending_earned
                cancel_pending_earned(correction)
                correction.status, correction.processed_at = 'SUCCESS', timezone.now()
                correction.save(update_fields=['status', 'processed_at'])
                from .archive_worker import event
                event(correction.reconciliation, 'cashback_earn_cancelled', {'amount': '0'})
                if not correction.reconciliation.corrections.exclude(status='SUCCESS').exists():
                    SmartupReconciliation.objects.filter(pk=correction.reconciliation_id).exclude(state='MANUAL_REVIEW').update(state='CORRECTION_COMPLETE')
                return True
            if is_earn:
                from .earnings import credit_earned
                from .errors import ValidationIssue
                try:
                    ledger_id = credit_earned(correction=correction, amount=correction.refund_amount,
                                               idempotency_key=correction.idempotency_key)
                except ValidationIssue as exc:
                    correction.status, correction.failure_code = 'MANUAL_REVIEW', exc.code
                    correction.save(update_fields=['status', 'failure_code'])
                    from .archive_worker import event
                    event(correction.reconciliation, 'earn_manual_review', {'reason': exc.code}, True)
                    SmartupReconciliation.objects.filter(pk=correction.reconciliation_id).update(state='MANUAL_REVIEW')
                    return True
            else:
                original = number(correction.reconciliation.contract['original_cashback_spent'])
                refunded = SmartupCorrection.objects.filter(order_id=correction.order_id, status='SUCCESS').exclude(
                    correction_type='CASHBACK_EARN').aggregate(total=Sum('refund_amount'))['total'] or Decimal(0)
                if correction.refund_amount < 0 or refunded + correction.refund_amount > original:
                    correction.status, correction.failure_code = 'MANUAL_REVIEW', 'refund_cap_exceeded'
                    correction.save(update_fields=['status', 'failure_code'])
                    return True
                ledger_id = adapter(correction=correction, amount=correction.refund_amount,
                                    idempotency_key=correction.idempotency_key)
            if isinstance(ledger_id, dict):
                result = ledger_id
                applied = number(result['refunded_amount'])
                if not 0 <= applied <= correction.refund_amount:
                    raise ValueError('Invalid actual refund amount')
                correction.reason = dict(correction.reason, requested_refund=str(correction.refund_amount),
                                         covered_by_existing_refund=bool(result.get('covered_by_existing_refund')))
                correction.refund_amount = applied
                ledger_id = result['transaction_id']
            if not ledger_id or len(str(ledger_id)) > 255:
                raise ValueError('Missing persistent ledger link')
            correction.loyalty_transaction_id = str(ledger_id)
            correction.status, correction.processed_at, correction.failure_code = 'SUCCESS', timezone.now(), ''
            correction.save()
            from .archive_worker import event
            event(correction.reconciliation, 'cashback_earn_completed' if is_earn else 'cashback_refund_completed', {'correction_id': str(correction.correction_id), 'amount': str(correction.refund_amount), 'ledger_id': correction.loyalty_transaction_id}, True)
            if not correction.reconciliation.corrections.exclude(status='SUCCESS').exists():
                SmartupReconciliation.objects.filter(pk=correction.reconciliation_id).exclude(state='MANUAL_REVIEW').update(state='CORRECTION_COMPLETE')
    except Exception:
        SmartupCorrection.objects.filter(pk=pk, status='PENDING').update(failure_code='correction_transaction_failed', next_attempt_at=timezone.now() + timedelta(minutes=10))
    return True
