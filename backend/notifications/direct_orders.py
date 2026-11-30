"""Durable checkout notification jobs; no Telegram network work in checkout."""
import logging
from contextvars import ContextVar
from django.conf import settings
from django.db import transaction
from django.db.models import Exists, OuterRef
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from orders.models import Order
from notifications.models import OrderTelegramMessage, OrderNotificationJob
logger = logging.getLogger(__name__)
ACTIVE_STATUSES = ("new", "confirmed", "processing", "shipped")
_group_uncertain = ContextVar("order_group_send_uncertain", default=False)

def mark_group_send_uncertain():
    _group_uncertain.set(True)

PRIVATE_FINAL = {"sent", "skipped", "failed", "uncertain"}


def enqueue_created_notifications(order):
    # The calling checkout transaction commits this row with its order/stock changes.
    group = bool(getattr(settings, "DIRECT_ORDER_GROUP_ROUTING", False))
    job, _ = OrderNotificationJob.objects.get_or_create(order=order, defaults={
        "group_state": "pending" if group else "skipped", "private_state": "pending",
    })
    return job


def pending_orders():
    tracked = OrderTelegramMessage.objects.filter(order_id=OuterRef("pk"), order_status=OuterRef("status"), message_id__gt=0)
    return Order.objects.filter(status__in=ACTIVE_STATUSES, archived_at__isnull=True,
        created_at__gte=parse_datetime('2026-11-01T15:46:24+05:00')).annotate(
        group_delivered=Exists(tracked)).filter(group_delivered=False).order_by("pk")


def route_order(order_id):
    if not getattr(settings, "DIRECT_ORDER_GROUP_ROUTING", False): return False
    try:
        order = Order.objects.get(pk=order_id)
        if order.status not in ACTIVE_STATUSES or order.archived_at is not None: return False
        if not cleanup_transfer_message(order_id): return False
        from notifications.services import notify_sale_group_order_status
        success = bool(notify_sale_group_order_status(order))
        logger.info("direct_group_delivery order_id=%s success=%s", order_id, success)
        return success
    except Exception as exc:
        logger.warning("direct_group_delivery_failed order_id=%s error_type=%s", order_id, type(exc).__name__)
        return False


def cleanup_transfer_message(order_id):
    from orders.models import OrderReassignment
    pending=OrderReassignment.objects.filter(order_id=order_id,message_cleaned=False)
    if pending.exists():
        from notifications.services import delete_sale_group_order_message
        if not delete_sale_group_order_message(Order.objects.get(pk=order_id)):return False
        pending.update(message_cleaned=True)
    from orders.models import OrderTransfer
    moved = OrderTransfer.objects.filter(replacement_id=order_id,message_cleaned=False).select_related('original').first()
    if not moved: return True
    from notifications.services import delete_sale_group_order_message
    if not delete_sale_group_order_message(moved.original): return False
    OrderTransfer.objects.filter(pk=moved.pk).update(message_cleaned=True)
    return True


def _backoff(attempt): return min(300, 5 * 2 ** min(max(attempt - 1, 0), 6))


def _finish(job):
    job.done = job.group_state in ("sent", "skipped", "uncertain") and job.private_state in PRIVATE_FINAL
    if not job.done:
        delay = max(_backoff(job.group_attempts) if job.group_state == "pending" else 0,
                    _backoff(job.private_attempts) if job.private_state == "pending" else 0, 2)
        job.next_attempt_at = timezone.now() + timezone.timedelta(seconds=delay)
    job.save()


def process_notification_job(job_id):
    # Each stage commits independently: private-message failure cannot roll back a
    # group message ID that Telegram already returned successfully.
    with transaction.atomic():
        job = OrderNotificationJob.objects.select_for_update(skip_locked=True).filter(pk=job_id, done=False).first()
        if job is None or job.next_attempt_at > timezone.now(): return False
        order = Order.objects.select_for_update().get(pk=job.order_id)
        # Cleanup must also run if the replacement was cancelled immediately.
        if not cleanup_transfer_message(order.pk):
            job.last_error = 'TRANSFER_MESSAGE_CLEANUP_RETRY'
            job.next_attempt_at = timezone.now() + timezone.timedelta(seconds=10)
            job.save(update_fields=['last_error','next_attempt_at','updated_at'])
            return False
        if order.status == "cancelled" or order.archived_at is not None:
            if job.group_state == "pending": job.group_state = "skipped"
            if job.private_state == "pending": job.private_state = "skipped"
            _finish(job); return True
        if job.group_state == "pending":
            job.group_attempts += 1
            token = _group_uncertain.set(False)
            try:
                success = route_order(order.pk)
                unknown = _group_uncertain.get()
            finally: _group_uncertain.reset(token)
            if success:
                job.group_state = "sent"; job.group_sent_at = timezone.now(); job.last_error = ""
            elif unknown:
                job.group_state = "uncertain"; job.last_error = "GROUP_TRANSPORT_UNCERTAIN"
                logger.warning('group_order_notification_uncertain order_id=%s job_id=%s', order.pk, job.pk)
            else: job.last_error = "GROUP_DELIVERY_RETRY"
            job.save()
    with transaction.atomic():
        job = OrderNotificationJob.objects.select_for_update(skip_locked=True).filter(pk=job_id, done=False).first()
        if job is None: return True
        order = Order.objects.select_for_update().select_related('customer').get(pk=job.order_id)
        if order.status == "cancelled" or order.archived_at is not None:
            if job.group_state == "pending": job.group_state = "skipped"
            if job.private_state == "pending": job.private_state = "skipped"
            _finish(job); return True
        if job.private_state == "pending":
            from notifications.services import notify_customer_order_created
            job.private_attempts += 1
            try: result = notify_customer_order_created(order)
            except Exception: result = {"ok": False, "error": "transport"}
            result = result if isinstance(result, dict) else {}
            message_id = (result.get('result') or {}).get('message_id')
            if result.get('ok') is True and result.get('skipped') == 'authorized_load_test_private_notification':
                job.private_state = 'skipped'
            elif result.get('ok') is True and type(message_id) is int and message_id > 0:
                job.private_state = 'sent'; job.private_message_id = message_id; job.private_sent_at = timezone.now()
            elif result.get('error_code') in (400, 401, 403):
                job.private_state = 'failed'; job.last_error = 'PRIVATE_PERMANENT_REJECTION'
            elif result.get('error_code'):
                job.last_error = 'PRIVATE_API_RETRY'
            else:
                # Telegram sendMessage has no idempotency key. Unknown acceptance
                # after a transport failure is retained for review, never blindly resent.
                job.private_state = 'uncertain'; job.last_error = 'PRIVATE_TRANSPORT_UNCERTAIN'
                logger.warning('private_order_notification_uncertain order_id=%s job_id=%s', order.pk, job.pk)
        _finish(job)
    return True
