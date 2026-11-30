"""Retryable Telegram routing; never issues or resets a Smartup write."""
import logging
from .models import SyncStatus

logger = logging.getLogger(__name__)
MISSING_WARNING = "⚠️ Mijoz Smartupda topilmadi.\nBuyurtmani Smartupga qo‘lda urish kerak."


UNSENT_STATES = (SyncStatus.BLOCKED, SyncStatus.FAILED, SyncStatus.RETRY,
                 SyncStatus.WAITING_SMARTUP, SyncStatus.UNKNOWN_WRITE_RESULT,
                 SyncStatus.MANUAL_REVIEW)


def unsent(job):
    return job.status in UNSENT_STATES and not job.smartup_order_id


def manual_warning(job):
    if job.write_started_at or job.status == SyncStatus.UNKNOWN_WRITE_RESULT:
        return ("Smartupga yuborish natijasi hali tasdiqlanmagan. Buyurtma bekor qilinmagan.\n"
                "Qayta yuborish yoki Smartupga qo‘lda kiritishdan oldin mavjud dealni tekshiring.")
    from stores.models import Store
    codes=list(job.original_items.values_list('store_code',flat=True).distinct())
    names=list(Store.objects.filter(store_code__in=codes).values_list('store_name',flat=True))
    store=', '.join(names or codes)
    evidence=job.validation_report or {}
    if job.last_error_code=='customer_room_missing':
        return ("⚠️ Mijoz Smartupda mavjud, lekin filialga biriktirilmagan.\n\n"
            f"Mijoz: {evidence.get('customer_name') or job.source_order.customer.full_name}\nFilial: {store}\n\n"
            "Mijozni Smartupda ushbu filialga biriktirish kerak.")
    if job.last_error_code=='store_customer_mismatch':
        return (f"⚠️ Filial mos emas.\n\nMini App filiali: {store}\n"
            f"Smartup filiali: {evidence.get('smartup_room_name') or evidence.get('smartup_store') or 'Tasdiqlanmagan'}\n\n"
            "Buyurtmani tekshirib, qo‘lda hal qilish kerak.")
    if job.last_error_code == 'customer_mapping_missing':
        return MISSING_WARNING
    from .queue import ERROR_MESSAGES
    reason = ERROR_MESSAGES.get(job.last_error_code, 'Yuborishda xatolik')
    return (f"Buyurtma Smartupga yuborilmadi. Buyurtma bekor qilinmagan.\n"
            f"Sabab: {reason} ({job.last_error_code}).\n"
            "Buyurtmani tekshiring. Texnik xatoda avtomatik qayta urinish davom etishi mumkin.")


def _perform_route(job, *, missing=False):
    try:
        from orders.models import Order
        from orders.services import update_order_status
        from notifications.models import OrderTelegramMessage
        from notifications.services import get_sale_group_for_order, notify_sale_group_order_status
        job.refresh_from_db()
        if missing:
            eligible = unsent(job)
        else:
            eligible = job.status == SyncStatus.SYNCED and bool(job.smartup_order_id)
        if not eligible:
            return False
        order = Order.objects.filter(order_number=job.mini_app_order_number).first()
        from .models import SmartupReconciliationEvent
        if SmartupReconciliationEvent.objects.filter(reconciliation__contract__order_id=order.pk if order else None,
                                                      event='order_cancelled').exists():
            return False
        if order is None or order.smartup_restore_hold or order.status == "cancelled":
            return False
        from .branch_review import CODES,is_held,route_review,complete
        if missing and (job.last_error_code in CODES or is_held(job)):
            return route_review(job)
        if not missing:
            complete(job)
        group = get_sale_group_for_order(order)
        if not group:
            raise ValueError("sale_group_missing_or_ambiguous")
        if not missing and order.status == "new":
            update_order_status(order, "confirmed", smartup_origin=True)
            order.refresh_from_db()
        expected = order.status if missing else "confirmed"
        if order.status != expected:
            return False
        group = get_sale_group_for_order(order)
        if not group or not group.get_topic_id_for_status(expected):
            raise ValueError("sale_group_or_topic_missing")
        # The service serializes tracking checks and sends under the order lock.
        sent = notify_sale_group_order_status(order, warning_text=manual_warning(job) if missing else None)
        tracked = OrderTelegramMessage.objects.filter(
            order=order, order_status=expected, chat_id=str(group.group_id),
            topic_id=str(group.get_topic_id_for_status(expected)), message_id__gt=0).first()
        success = bool(sent and tracked)
        logger.log(logging.INFO if success else logging.WARNING,
                   "smartup_telegram_route sync_id=%s order=%s success=%s message_id=%s",
                   job.pk, job.mini_app_order_number, success, tracked.message_id if tracked else None)
        return success
    except Exception as exc:
        logger.warning("smartup_telegram_route_failed sync_id=%s order=%s error_type=%s",
                       job.pk, job.mini_app_order_number, type(exc).__name__)
        return False


def _route(job, *, missing=False):
    from datetime import timedelta
    from django.utils import timezone
    from .models import SmartupOrderSync, SmartupReconciliationEvent
    from orders.models import Order
    success = _perform_route(job, missing=missing)
    try:
        active = Order.objects.filter(order_number=job.mini_app_order_number, smartup_restore_hold=False,
                                      status__in=['new', 'confirmed', 'processing', 'shipped', 'completed'] if missing else ['new', 'confirmed']).exists()
        deleted = SmartupReconciliationEvent.objects.filter(
            reconciliation__contract__order_number=job.mini_app_order_number, event='order_cancelled').exists()
        current = SmartupOrderSync.objects.get(pk=job.pk)
        eligible = unsent(current) if missing else (
                    current.status == SyncStatus.SYNCED and bool(current.smartup_order_id))
        now = timezone.now()
        SmartupOrderSync.objects.filter(pk=job.pk).update(telegram_next_attempt_at=
            now.replace(second=0, microsecond=0) + timedelta(minutes=5 - now.minute % 5) if not success and active and eligible and not deleted else None)
    except Exception as exc:
        logger.warning('order_telegram_retry_schedule_failed sync_id=%s error_type=%s', job.pk, type(exc).__name__)
    return success


def route_synced_order(job):
    return _route(job)


def route_customer_missing_order(job):
    return _route(job, missing=True)


def retry_order_routes(limit=25):
    from datetime import timedelta
    from django.utils import timezone
    from .models import SmartupOrderSync
    now = timezone.now()
    due = SmartupOrderSync.objects.filter(telegram_next_attempt_at__lte=now)
    count = 0
    for job in due.order_by('telegram_next_attempt_at', 'pk')[:limit]:
        if not due.filter(pk=job.pk).update(telegram_next_attempt_at=now.replace(second=0, microsecond=0) + timedelta(minutes=5 - now.minute % 5)):
            continue
        route = route_synced_order if job.status == SyncStatus.SYNCED else route_customer_missing_order
        route(job)
        count += 1
    return count
