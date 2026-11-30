"""Connector 2: exact READs outside transactions, fenced atomic audit commits."""
from datetime import timedelta
from decimal import Decimal
from uuid import uuid4
import hashlib
import json
from django.conf import settings
from django.db import transaction
from django.db.models import Q, Sum
from django.utils import timezone
from .models import SmartupReconciliation, SmartupReconciliationEvent, SmartupCorrection
from .payload import number
from .errors import ValidationIssue
from .archive_diff import compare_contract

INTERVAL = timedelta(hours=3)
TERMINAL = ['RECONCILED', 'CORRECTION_PENDING', 'CORRECTION_COMPLETE', 'MANUAL_REVIEW']


def event(job, name, data=None, notify=False):
    return SmartupReconciliationEvent.objects.create(reconciliation=job, event=name,
        data=data or {}, notification_pending=notify)


def add_corrections(job, rows):
    # Reservations include pending refunds, not just successful transactions.
    reserved = job.corrections.exclude(correction_type='CASHBACK_EARN').aggregate(total=Sum('refund_amount'))['total'] or Decimal(0)
    available = max(Decimal(0), number(job.contract['cashback_spent']) - reserved)
    for row in rows:
        amount = min(available, number(row['amount']))
        if amount <= 0:
            continue
        key = hashlib.sha256(json.dumps([job.deal_id, row], sort_keys=True).encode()).hexdigest()
        _, created = SmartupCorrection.objects.get_or_create(idempotency_key=key, defaults={
            'reconciliation': job, 'order_id': job.contract['order_id'],
            'customer_id': job.contract['customer_id'], 'correction_type': row['type'],
            'product_sap_id': row.get('sku', ''), 'smartup_product_id': row.get('product_id', ''),
            'qty_delta': row.get('qty_delta'), 'refund_amount': amount, 'reason': row})
        if created:
            available -= amount
            if row['type'] == 'CASHBACK_DISCOUNT_REMOVED':
                event(job, 'cashback_removed', row, notify=True)
            event(job, 'cashback_refund_requested', {'amount': str(amount), 'correction_type': row['type']}, True)



def record_deleted(job, detail, now):
    from orders.models import Order
    if Order.objects.filter(pk=job.contract.get('order_id'), smartup_restore_hold=True).exists():
        return
    event(job, 'order_cancelled', detail, notify=True)
    # Telegram is independent of the committed financial correction.
    from .deleted_order_telegram import cleanup_deleted_order_message
    transaction.on_commit(lambda job=job: cleanup_deleted_order_message(job), robust=True)
    from .earnings import cancel_earned_correction
    credited = job.corrections.filter(correction_type='CASHBACK_EARN', status='SUCCESS', refund_amount__gt=0).exists()
    if not credited:
        cancel_earned_correction(job)
    add_corrections(job, [{'type': 'ORDER_CANCELLED', 'amount': job.contract['cashback_spent']}])
    job.state = 'CORRECTION_PENDING' if job.corrections.exclude(status='SUCCESS').exists() else 'RECONCILED'
    if credited:
        job.state, job.last_error = 'MANUAL_REVIEW', 'late_delete_after_earned_credit'
        event(job, 'manual_review', {'reason': job.last_error}, True)
    job.completed_at = now


def run_archive_once(client, now=None, lease_seconds=180):
    now = now or timezone.now()
    if lease_seconds < 1:
        raise ValueError('Lease must be positive')
    candidates = SmartupReconciliation.objects.filter(
        Q(sync__order__smartup_restore_hold=False) | Q(sync__parent__order__smartup_restore_hold=False),
        next_check_at__lte=now).exclude(state__in=TERMINAL).filter(
        Q(locked_until__isnull=True) | Q(locked_until__lte=now))
    pk = candidates.order_by('next_check_at', 'pk').values_list('pk', flat=True).first()
    if pk is None:
        return False
    token = uuid4()
    if not candidates.filter(pk=pk).update(lock_token=token, locked_until=now + timedelta(seconds=lease_seconds)):
        return False
    job = SmartupReconciliation.objects.get(pk=pk)
    result, error = {}, ''
    try:
        if client.find_archive_order_by_id(job.deal_id) is not None:
            detail = client.get_order_detail(job.deal_id)
            from .earnings import calculate_earned
            result = {'state': 'ARCHIVED', 'detail': detail,
                      'earned': calculate_earned(job.contract, detail, getattr(settings, 'SMARTUP_RECONCILIATION_QUANTITY_FIELD', '')),
                      'diff': compare_contract(job.contract, detail,
                          getattr(settings, 'SMARTUP_RECONCILIATION_QUANTITY_FIELD', ''))}
        elif job.archive_check_attempt == 0:
            result = {'state': 'ARCHIVE_CHECK_1_MISSED'}
        elif client.find_live_order_by_id(job.deal_id) is not None:
            detail = client.get_order_detail(job.deal_id)
            if str(detail['deal_data'].get('deal_id')) != job.deal_id:
                raise ValidationIssue('remote_order_mismatch')
            result = {'state': 'STILL_NEW' if detail['deal_data'].get('state') == 'N' else 'WAITING_FOR_ARCHIVE'}
        elif client.find_deleted_order_by_id(job.deal_id) is not None:
            detail = client.get_deleted_order_detail(job.deal_id)
            header = detail['deal_data']
            if str(header.get('deal_id')) != job.deal_id:
                raise ValidationIssue('remote_order_mismatch')
            for field, key in [('person_id', 'customer_smartup_id'), ('room_id', 'room_id')]:
                if field in header and str(header[field]) != str(job.contract.get(key)):
                    raise ValidationIssue('remote_order_mismatch')
            result = {'state': 'CANCELLED', 'detail': detail}
        else:
            result = {'state': 'MANUAL_REVIEW'}
            error = 'deal_not_found'
    except ValidationIssue as exc:
        result, error = {'state': 'MANUAL_REVIEW'}, exc.code
    except Exception:
        error = 'archive_read_failed'
    with transaction.atomic():
        from orders.models import Order
        from customers.models import Customer
        source = Order.objects.get(pk=job.contract['order_id'])
        Customer.objects.select_for_update().get(pk=source.customer_id)
        source = Order.objects.select_for_update().get(pk=source.pk)
        job = SmartupReconciliation.objects.select_for_update().get(pk=pk)
        if source.smartup_restore_hold:
            job.state, job.last_error = 'MANUAL_REVIEW', 'order_restore_hold'
            job.lock_token, job.locked_until = None, None
            job.save(update_fields=['state', 'last_error', 'lock_token', 'locked_until'])
            return True
        if job.lock_token != token or job.locked_until <= timezone.now():
            return True
        job.checked_at, job.next_check_at = now, now + INTERVAL
        job.lock_token, job.locked_until, job.last_error = None, None, error
        if result:
            job.archive_check_attempt += 1
            job.state = result['state']
            event(job, job.state.lower(), {'error_code': error})
            if job.state == 'ARCHIVE_CHECK_1_MISSED':
                event(job, 'archive_check_missed')
            elif job.state == 'STILL_NEW' and job.new_state_notified_at is None:
                event(job, 'still_new', notify=True)
                job.new_state_notified_at = now
            elif job.state == 'CANCELLED':
                record_deleted(job, result.get("detail", {}), now)
            elif job.state == 'ARCHIVED':
                from .models import SmartupArchiveSnapshot
                detail, diff = result['detail'], result['diff']
                SmartupArchiveSnapshot.objects.create(sync=job.sync, smartup_order_id=job.deal_id,
                    products=detail['products'], deal_data=detail['deal_data'],
                    quantity_policy=getattr(settings, 'SMARTUP_RECONCILIATION_QUANTITY_FIELD', ''))
                event(job, 'reconciling')
                for row in diff['events']:
                    event(job, row['type'].lower(), row, notify=row['type'] != 'UNCHANGED')
                from .earnings import add_earned_correction
                add_earned_correction(job, result['earned'])
                if diff['manual_review']:
                    job.state, job.last_error = 'MANUAL_REVIEW', 'cashback_attribution_ambiguous'
                    event(job, 'manual_review', {'reason': job.last_error}, True)
                else:
                    add_corrections(job, diff['corrections'])
                    job.state = 'CORRECTION_PENDING' if job.corrections.exclude(status='SUCCESS').exists() else 'RECONCILED'
                    job.completed_at = now
                    event(job, 'reconciled', notify=True)
            elif job.state == 'MANUAL_REVIEW':
                event(job, 'manual_review', {'reason': error}, True)
        job.save()
    return True


def dispatch_notifications(limit=100):
    """Outbox retries cannot roll back reconciliation. Transport accepts text."""
    from django.utils.module_loading import import_string
    path = getattr(settings, 'SMARTUP_RECONCILIATION_NOTIFY', '')
    if not path:
        return 0
    transport, count = import_string(path), 0
    due = SmartupReconciliationEvent.objects.filter(notification_pending=True).filter(
        Q(notification_lease_until__isnull=True) | Q(notification_lease_until__lte=timezone.now()))
    for row in due.select_related('reconciliation').order_by('pk')[:limit]:
        token = uuid4()
        if not due.filter(pk=row.pk).update(notification_token=token,
                notification_lease_until=timezone.now() + timedelta(minutes=10)):
            continue
        c = row.reconciliation.contract
        # Old v1 `customer` was Customer.__str__ (store/SAP display), not a
        # verified customer name. Never rewrite immutable evidence or fall back
        # to a mutable customer/Smartup operator record for notification labels.
        customer = c.get('customer_name') or f"Customer ID={c.get('customer_id', 'unknown')} (ism snapshotda yo‘q)"
        smartup_id = c.get('source_customer_smartup_id') or c.get('customer_smartup_id', 'unknown')
        question = {'still_new': 'Holat: hali ham Новый\nKlient bilan aloqaga chiqildimi?',
                    'order_cancelled': "Bekor qilingan/o‘chirilgan. Nega order otmen qilindi?"}.get(row.event, row.event)
        title = '⚠️ Yangi zakaz nazorati' if row.event == 'still_new' else 'Connector 2' if row.event != 'cashback_refund_completed' else 'Connector 1'
        text = (f"{title}\nOrder: {c['order_number']}\nSmartup: #{c['deal_id']}\n"
                f"Mijoz: {customer}; Customer ID={c.get('customer_id', 'unknown')}; smartup_id={smartup_id}\n"
                f"Filial: {c.get('store_code', 'unknown')}\nYuborilgan vaqt: {c['sent_at']}\n{question}\n"
                f"Total: {c.get('final_total', 'unknown')}; Cashback: {c.get('cashback_spent', 'unknown')}; "
                f"Elapsed: {timezone.now() - timezone.datetime.fromisoformat(c['sent_at'])}")
        if row.event in ('cashback_earn_requested', 'cashback_earn_completed'):
            completed = row.event == 'cashback_earn_completed'
            title = '🎁 Xarid uchun cashback berildi' if completed else '🎁 Xarid uchun cashback hisoblandi'
            text = (f"{title}\nBuyurtma: {c['order_number']}\nMijoz: {customer}\nSmartup ID: {c['deal_id']}\n")
            if completed:
                text += f"Berildi: {row.data['amount']} so'm cashback"
            else:
                text += (f"Mini Appdagi cashback: {row.data['provisional_earned']} so'm\n"
                         f"Yakuniy beriladigan cashback: {row.data['amount']} so'm\n"
                         "Cashbackni berish Connector 1 ga yuborildi.")
                for item in row.data.get('excluded_removed_products', [])[:10]:
                    text += f"\n{item['sku']}: {item['requested_qty']} → {item['eligible_final_qty']}; cashback {item['amount']}"
        elif 'amount' in row.data:
            text += f"\nRefund: {row.data['amount']}"
        if 'reason' in row.data:
            text += f"\nReason: {row.data['reason']}"
        try:
            if path == 'smartup.monitoring.reconciliation_telegram':
                transport(text, connector=1 if row.event in ('cashback_refund_completed', 'cashback_earn_completed') else 2,
                          new_order_control=row.event == 'still_new')
            else:
                transport(text)
        except Exception:
            continue
        SmartupReconciliationEvent.objects.filter(pk=row.pk, notification_pending=True, notification_token=token).update(
            notification_pending=False, notified_at=timezone.now(), notification_token=None, notification_lease_until=None)
        count += 1
    return count
