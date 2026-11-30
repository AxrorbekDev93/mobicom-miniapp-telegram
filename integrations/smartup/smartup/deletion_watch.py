"""Bounded exact-deal READs for active tracked messages, including terminal deals."""
from datetime import timedelta
import json
from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from notifications.models import OrderTelegramMessage
from notifications.services import delete_sale_group_order_message
from .models import SmartupReconciliation
from .archive_worker import record_deleted
from .errors import ValidationIssue


def watch_deleted_orders(client, limit=25, now=None):
    now = now or timezone.now()
    due = OrderTelegramMessage.objects.filter(order__smartup_restore_hold=False).filter(Q(deletion_check_at__lte=now) | Q(deletion_check_at__isnull=True))
    count = 0
    deal_reads = 0
    for tracked in due.select_related('order').order_by('deletion_check_at', 'pk')[:limit]:
        # Persistent compare-and-set also fences overlapping manual/timer starts.
        if not due.filter(pk=tracked.pk, message_id=tracked.message_id).update(
                deletion_check_at=now.replace(second=0, microsecond=0) + timedelta(minutes=5 - now.minute % 5)):
            continue
        count += 1
        try:
            if tracked.order.status == 'cancelled':
                delete_sale_group_order_message(tracked.order)
                continue
            records = SmartupReconciliation.objects.filter(
                Q(sync__order_id=tracked.order_id) | Q(sync__parent__order_id=tracked.order_id))
            for candidate in records:
                if candidate.events.filter(event='order_cancelled').exists():
                    # Retry a failed delete without replaying money or remote READs.
                    delete_sale_group_order_message(tracked.order)
                    break
                if deal_reads >= limit:
                    break
                deal_reads += 1
                if client.find_deleted_order_by_id(candidate.deal_id) is None:
                    continue
                detail = client.get_deleted_order_detail(candidate.deal_id)
                header = detail['deal_data']
                if (str(header.get('deal_id')) != candidate.deal_id or
                    str(header.get('person_id')) != str(candidate.contract.get('customer_smartup_id')) or
                    str(header.get('room_id')) != str(candidate.contract.get('room_id'))):
                    raise ValidationIssue('remote_order_mismatch')
                with transaction.atomic():
                    rec = SmartupReconciliation.objects.select_for_update().get(pk=candidate.pk)
                    if rec.locked_until and rec.locked_until > timezone.now():
                        continue  # Let the existing archive lease finish first.
                    if not rec.events.filter(event='order_cancelled').exists():
                        record_deleted(rec, detail, now)
                        rec.checked_at = now
                        rec.save()
                    else:
                        transaction.on_commit(lambda order=tracked.order: delete_sale_group_order_message(order), robust=True)
                print(json.dumps({'event':'tracked_smartup_deleted','order':tracked.order.order_number,
                                  'deal_id':candidate.deal_id,'reconciliation':candidate.pk}), flush=True)
                break
        except Exception as exc:
            print(json.dumps({'event':'tracked_deletion_check_failed','order':tracked.order.order_number,
                              'error_type':type(exc).__name__}), flush=True)
    return count
