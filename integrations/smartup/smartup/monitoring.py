"""Opt-in transport seam. The default transport is local logging only."""
import logging

logger = logging.getLogger(__name__)
MESSAGES = {
    "write_started": "Smartupga yuborish boshlandi",
    "unknown_write_result": "Yuborish natijasi noma’lum; takroriy yuborish yopiq",
    "partial_quantity": "Qoldiq sabab buyurtma qisman yuboriladi",
    "zero_stock": "Yuborish uchun qoldiq yo‘q",
    "reconciliation_difference": "24 soatlik tekshiruvda farq aniqlandi",
    "manual_review": "Buyurtmani qo‘lda tekshirish kerak",

    "session_available": "Smartup sessiyasi mavjud",
    "session_expired": "Smartup sessiyasi tugagan",
    "dry_run_ready": "Payload tayyor. Sinov uchun tayyor",
    "smartup_unavailable": "Smartup ishlamayapti",
    "smartup_recovered": "Smartup qayta ishladi",
    "store_mapping_missing": "Filial mapping topilmadi",
    "customer_mapping_missing": "Mijoz mapping topilmadi",
    "product_not_found": "Mahsulot topilmadi",
    "product_ambiguous": "Mahsulot kodi bir nechta topildi",
    "insufficient_stock": "Qoldiq yetarli emas",
    "price_mismatch": "Narx mos emas",
    "waiting_smartup": "Smartup bilan aloqa kutilmoqda. Buyurtma bazada saqlangan.",
    "retry": "Buyurtmani yuborishga qayta uriniladi.",
    "blocked": "Buyurtma ma’lumotlari e’tibor talab qiladi.",
    "failed": "Buyurtmani yuborishda xatolik aniqlandi.",
    "synced": "Buyurtma Smartupga yuborildi.",
}


def notify(event, sync_id, transport=None):
    text = MESSAGES.get(event, "Smartup jarayoni holati yangilandi.")
    text = f"{text} Sinxronlash yozuvi: {int(sync_id)}."
    if event in ('store_mapping_missing','store_not_eligible','store_telegram_mapping_missing'):
        from .models import SmartupOrderSync
        from stores.models import Store
        import json
        sync=SmartupOrderSync.objects.get(pk=sync_id)
        codes=sorted(set(sync.original_items.values_list('store_code',flat=True)))
        names=list(Store.objects.filter(store_code__in=codes).values_list('store_name',flat=True))
        customer=sync.source_order.customer
        customer_name=str(getattr(customer,'full_name','') or customer)
        info={'event':event,'order':sync.mini_app_order_number,'stores':codes,'store_names':names,'customer':customer_name}
        logger.warning(json.dumps(info,ensure_ascii=False))
        text += f" Order: {sync.mini_app_order_number}. Store: {', '.join(codes)} — {', '.join(names)}. Customer: {customer_name}."
    if event == "synced":
        from .models import SmartupOrderSync
        deal_id = SmartupOrderSync.objects.filter(pk=sync_id).values_list("smartup_order_id", flat=True).first()
        if deal_id and deal_id.isascii() and deal_id.isdigit():
            text += f" Deal ID: {deal_id}."
    if transport is not None:
        # Future approved company Telegram adapter accepts only sanitized text.
        transport(text)
    else:
        logger.info("%s", text)
        from django.conf import settings
        if getattr(settings, 'SMARTUP_MONITORING_CHAT_ID', '') and getattr(settings, 'SMARTUP_CONNECTOR1_TOPIC_ID', ''):
            from .models import SmartupMonitoringMessage, SmartupOrderSync
            import hashlib
            sync = SmartupOrderSync.objects.get(pk=sync_id)
            message = f"Connector 1 | {sync.mini_app_order_number}\n{text}"
            if event == 'discount_source_mismatch':
                message += '\nKeyingi tekshiruv: 10 daqiqadan keyin.'
            key = hashlib.sha256(f'{sync_id}:{event}'.encode()).hexdigest()
            SmartupMonitoringMessage.objects.get_or_create(dedupe_key=key,
                defaults={'sync': sync, 'event': event, 'text': message})


def safe_notify(event, sync_id):
    try:
        notify(event, sync_id)
    except Exception:
        # Never print exception text: transport errors may contain tokens/URLs.
        try:
            logger.warning("Smartup monitoring xabari yuborilmadi.")
        except Exception:
            pass


def reconciliation_telegram(text, *, connector=2, new_order_control=False):
    """Production outbox transport; never logs token, URL or raw response."""
    import html
    from django.conf import settings
    from notifications.services import send_telegram_message
    chat_id = getattr(settings, 'SMARTUP_MONITORING_CHAT_ID', '')
    if not chat_id:
        raise RuntimeError('monitoring_chat_not_configured')
    topic_id = (getattr(settings, 'SMARTUP_NEW_ORDER_CONTROL_TOPIC_ID', '') if new_order_control
                else getattr(settings, f'SMARTUP_CONNECTOR{connector}_TOPIC_ID', ''))
    if not topic_id:
        raise RuntimeError('monitoring_topic_not_configured')
    result = send_telegram_message(chat_id=chat_id, text=html.escape(text), topic_id=topic_id)
    if not isinstance(result, dict) or result.get('ok') is not True:
        raise RuntimeError('monitoring_delivery_failed')


def dispatch_sender_notifications(limit=100):
    from datetime import timedelta
    from uuid import uuid4
    from django.conf import settings
    from django.db.models import Q
    from django.utils import timezone
    from .models import SmartupMonitoringMessage
    if not (getattr(settings, 'SMARTUP_MONITORING_CHAT_ID', '') and
            getattr(settings, 'SMARTUP_CONNECTOR1_TOPIC_ID', '')):
        return 0
    due = SmartupMonitoringMessage.objects.filter(pending=True).filter(
        Q(lease_until__isnull=True) | Q(lease_until__lte=timezone.now()))
    count = 0
    for message in due.order_by('pk')[:limit]:
        token = uuid4()
        if not due.filter(pk=message.pk).update(token=token, lease_until=timezone.now()+timedelta(minutes=10)):
            continue
        try:
            reconciliation_telegram(message.text, connector=1)
        except Exception:
            continue
        SmartupMonitoringMessage.objects.filter(pk=message.pk,token=token).update(
            pending=False,token=None,lease_until=None,sent_at=timezone.now())
        count += 1
    return count
