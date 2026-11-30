from core.currency import convert, label, money, price_value, price_display
from loyalty.presentation import format_money
from customers.models import Customer
from .models import BroadcastMessage, BroadcastLog, OrderTelegramMessage
import logging
from .models import SaleGroup
from .loadtest_identity import is_loadtest_order
from openpyxl import Workbook
from tempfile import NamedTemporaryFile
from pathlib import Path
import requests
from django.utils import timezone
from django.conf import settings


def send_telegram_message(chat_id: str, text: str, topic_id: str = ""):
    token = settings.TELEGRAM_BOT_TOKEN
    if not token:
        return {"ok": False, "error": "TELEGRAM_BOT_TOKEN is empty"}

    url = f"https://api.telegram.org/bot{token}/sendMessage"

    payload = {
        "chat_id": chat_id,
        "text": text,
        "parse_mode": "HTML",
    }

    if topic_id:
        try:
            payload["message_thread_id"] = int(topic_id)
        except ValueError:
            pass

    try:
        response = requests.post(url, json=payload, timeout=10)
        return response.json()
    except Exception as e:
        return {"ok": False, "error": str(e)}


def build_company_order_message(order):
    customer = order.customer
    lines = [
        "🛒 <b>Yangi buyurtma</b>",
        f"Buyurtma: <b>{order.order_number}</b>",
        f"Do'kon: <b>{customer.store_name}</b>",
        f"SAP ID: <b>{customer.sap_id}</b>",
        f"Telefon: <b>{customer.phone}</b>",
        f"Viloyat: <b>{customer.region}</b>",
        f"Jami soni: <b>{order.total_qty}</b>",
        f"Jami summa: <b>{format_money(convert(order.total_amount,order.currency))} {label()}</b>",
        "",
        "<b>Mahsulotlar:</b>",
    ]

    for item in order.items.all():
        lines.append(
            f"• {item.product_name} | {item.quantity} dona | {item.source_type} | {price_display(item.final_price,order.currency)} {label()}"
        )

    return "\n".join(lines)


def build_customer_order_created_message(order):
    return (
        f"✅ Buyurtmangiz qabul qilindi.\n"
        f"Buyurtma raqami: {order.order_number}\n"
        f"Jami mahsulot: {order.total_qty}\n"
        f"Jami summa: {format_money(convert(order.total_amount,order.currency))} {label()}\n"
        f"Holati: {order.status}"
    )


def build_customer_status_message(order):
    status_map = {
        "new": "Yangi",
        "confirmed": "Tasdiqlandi",
        "processing": "Tayyorlanmoqda",
        "shipped": "Jo'natildi",
        "completed": "Yakunlandi",
        "cancelled": "Bekor qilindi",
    }

    human_status = status_map.get(order.status, order.status)

    return (
        f"📦 Buyurtma holati yangilandi.\n"
        f"Buyurtma raqami: {order.order_number}\n"
        f"Yangi holat: {human_status}"
    )


def notify_company_new_order(order):
    chat_id = settings.COMPANY_TELEGRAM_CHAT_ID
    topic_id = settings.COMPANY_TELEGRAM_TOPIC_ID
    if not chat_id:
        return {"ok": False, "error": "COMPANY_TELEGRAM_CHAT_ID is empty"}

    text = build_company_order_message(order)
    return send_telegram_message(chat_id=chat_id, text=text, topic_id=topic_id)


def notify_customer_order_created(order):
    if is_loadtest_order(order):
        return {"ok": True, "skipped": "authorized_load_test_private_notification"}
    telegram_id = str(order.customer.telegram_id)
    text = build_customer_order_created_message(order)
    return send_telegram_message(chat_id=telegram_id, text=text)


def notify_customer_order_status(order):
    if is_loadtest_order(order):
        return {"ok": True, "skipped": "authorized_load_test_private_notification"}
    telegram_id = str(order.customer.telegram_id)
    text = build_customer_status_message(order)
    return send_telegram_message(chat_id=telegram_id, text=text)



def get_sale_group_for_order(order):
    codes = {str(code or "").strip() for code in order.items.values_list("store_code", flat=True)}
    if len(codes) != 1 or not next(iter(codes), ""):
        logger.warning("order_telegram_store_ambiguous order=%s stores=%s", order.order_number, sorted(codes))
        return None
    store_code = codes.pop()

    try:
        return SaleGroup.objects.select_related("store").get(
            store__store_code=store_code,
            is_active=True,
        )
    except SaleGroup.DoesNotExist:
        return None


def build_order_excel(order):
    wb = Workbook()
    ws = wb.active
    ws.title = "Order"

    headers = [
        "Order Number",
        "Customer",
        "Phone",
        "Store Code",
        "SAP ID",
        "Product Name",
        "Quantity",
        "Price",
        "Line Total",
    ]
    ws.append(headers)

    customer = order.customer
    customer_name = getattr(customer, "full_name", "") or getattr(customer, "store_name", "")
    customer_phone = getattr(customer, "phone", "")
    store_code = getattr(customer, "store_code", "")

    for item in order.items.all():
        quantity = int(getattr(item, "quantity", 0) or 0)
        price = getattr(item, "final_price", None)

        if price is None:
            price = getattr(item, "price", 0) or 0

        try:
            price = price_value(price,order.currency)
            line_total = convert(item.line_total,order.currency)
        except Exception:
            line_total = 0

        ws.append([
            order.order_number,
            customer_name,
            customer_phone,
            store_code,
            item.product_sap_id,
            item.product_name,
            quantity,
            price,
            line_total,
        ])

    for col in ws.columns:
        max_len = 0
        col_letter = col[0].column_letter
        for cell in col:
            value = "" if cell.value is None else str(cell.value)
            if len(value) > max_len:
                max_len = len(value)
        ws.column_dimensions[col_letter].width = min(max_len + 2, 45)

    tmp = NamedTemporaryFile(delete=False, suffix=".xlsx")
    wb.save(tmp.name)
    tmp.close()
    return tmp.name


def build_customer_order_text(order):
    lines = ["Siz quyidagi mahsulotlarni buyurtma qildingiz:", ""]
    for item in order.items.all():
        lines.append(f"- {item.product_name} — {item.quantity} dona")

    lines.append("")
    lines.append(f"Buyurtma raqami: {order.order_number}")
    return "\n".join(lines)



logger = logging.getLogger(__name__)












def _build_webapp_reply_markup(webapp_url=None):
    webapp_url = webapp_url if webapp_url is not None else (getattr(settings, "WEBAPP_URL", "") or "")
    if not webapp_url:
        return None
    return {
        "inline_keyboard": [[
            {
                "text": "Buyurtma berish",
                "web_app": {"url": webapp_url}
            }
        ]]
    }

def _send_telegram_photo(chat_id: str, image_path: str, caption: str = "", message_thread_id: str = "", reply_markup=None, parse_mode=None):
    token = _get_bot_token()
    if not token:
        logger.warning("TELEGRAM_BOT_TOKEN topilmadi")
        return False
    if not chat_id or not image_path:
        return False

    url = f"https://api.telegram.org/bot{token}/sendPhoto"
    data = {"chat_id": chat_id, "caption": caption or ""}
    if parse_mode:
        data["parse_mode"] = parse_mode

    if message_thread_id:
        data["message_thread_id"] = message_thread_id

    if reply_markup:
        data["reply_markup"] = json.dumps(reply_markup)

    try:
        with open(image_path, "rb") as f:
            response = requests.post(url, data=data, files={"photo": f}, timeout=30)
        return bool(response.ok and response.json().get("ok"))
    except Exception:
        logger.exception("Telegram photo yuborishda xatolik")
        return False


def _send_telegram_photo_or_message(image_path=None, *, chat_id=None, text="", message_thread_id=None, reply_markup=None):
    if image_path:
        return _send_telegram_photo(
            chat_id=chat_id,
            image_path=image_path,
            caption=text,
            message_thread_id=message_thread_id,
            reply_markup=reply_markup,
        )
    return _send_telegram_message(
        chat_id=chat_id,
        text=text,
        message_thread_id=message_thread_id,
        reply_markup=reply_markup,
    )


import json
import requests
from django.conf import settings

STATUS_LABELS = {
    "new": "Yangi",
    "confirmed": "Tasdiqlandi",
    "processing": "Yig'ilmoqda",
    "shipped": "Yetkazishda",
    "completed": "Yakunlandi",
    "cancelled": "Bekor qilindi",
}

STATUS_BUTTONS = [
    ("✅ Tasdiqlash", "confirmed"),
    ("📦 Yig'ilmoqda", "processing"),
    ("🚚 Yetkazishda", "shipped"),
    ("✔️ Yakunlandi", "completed"),
    ("❌ Bekor qilish", "cancelled"),
]


def _get_bot_token():
    return getattr(settings, "SALE_GROUP_TELEGRAM_BOT_TOKEN",
                   getattr(settings, "TELEGRAM_BOT_TOKEN", "")) or ""


def _build_order_status_keyboard(order):
    if is_loadtest_order(order):
        return None
    current_status = getattr(order, "status", "") or ""
    order_number = getattr(order, "order_number", "")

    transitions = {
        "new": [
            ("✅ Tasdiqlash", "confirmed"),
            ("❌ Bekor qilish", "cancelled"),
        ],
        "confirmed": [
            ("📦 Yig\'ilmoqda", "processing"),
        ],
        "processing": [
            ("🚚 Yetkazishda", "shipped"),
        ],
        "shipped": [
            ("✅ Yakunlandi", "completed"),
        ],
        "completed": [],
        "cancelled": [],
    }

    rows = []
    for label, next_status in transitions.get(current_status, []):
        rows.append([{
            "text": label,
            "callback_data": f"ordstatus|{order_number}|{next_status}",
        }])

    if not rows:
        return None

    return {"inline_keyboard": rows}

def _answer_callback_query(callback_query_id: str, text: str = ""):
    token = _get_bot_token()
    if not token:
        return False
    url = f"https://api.telegram.org/bot{token}/answerCallbackQuery"
    payload = {
        "callback_query_id": callback_query_id,
        "text": text[:180],
        "show_alert": False,
    }
    try:
        resp = requests.post(url, json=payload, timeout=20)
        return resp.ok
    except Exception:
        return False


def _edit_message_reply_markup(chat_id: str, message_id: int, reply_markup=None):
    token = _get_bot_token()
    if not token:
        return False
    url = f"https://api.telegram.org/bot{token}/editMessageReplyMarkup"
    payload = {
        "chat_id": str(chat_id),
        "message_id": message_id,
        "reply_markup": reply_markup or {"inline_keyboard": []},
    }
    try:
        resp = requests.post(url, json=payload, timeout=20)
        return resp.ok
    except Exception:
        return False


def _send_telegram_message(chat_id: str, text: str, message_thread_id: str = "", reply_markup=None):
    token = _get_bot_token()
    if not token:
        logger.warning("TELEGRAM_BOT_TOKEN topilmadi")
        return False

    url = f"https://api.telegram.org/bot{token}/sendMessage"
    payload = {
        "chat_id": str(chat_id),
        "text": text,
    }
    if message_thread_id:
        payload["message_thread_id"] = int(message_thread_id)
    if reply_markup:
        payload["reply_markup"] = reply_markup

    try:
        resp = requests.post(url, json=payload, timeout=20)
        logger.info("sendMessage status=%s body=%s", resp.status_code, resp.text)
        return resp.ok
    except Exception as e:
        logger.exception("Telegram sendMessage error: %s", e)
        return False


def _send_telegram_document(chat_id: str, file_path: str, caption: str = "", message_thread_id: str = "", reply_markup=None, routing_context=None):
    token = _get_bot_token()
    if not token:
        return None
    data = {"chat_id": str(chat_id), "caption": caption}
    if message_thread_id:
        data["message_thread_id"] = int(message_thread_id)
    if reply_markup:
        data["reply_markup"] = json.dumps(reply_markup)
    import hashlib, os, sys
    from urllib.parse import urlsplit
    fingerprint = hashlib.sha256(token.encode()).hexdigest()[:12]
    proxies = {}
    for key, value in os.environ.items():
        if key.lower() not in ("http_proxy", "https_proxy", "all_proxy", "no_proxy"):
            continue
        if key.lower() == "no_proxy":
            proxies[key] = value
        else:
            parsed = urlsplit(value)
            proxies[key] = f"{parsed.scheme}://{parsed.hostname}:{parsed.port}" if parsed.hostname else "configured"
    routing_module = sys.modules.get("smartup.order_routing")
    audit = dict(routing_context or {}, event="order_telegram_request", pid=os.getpid(),
        python=sys.executable, cwd=os.getcwd(), settings=os.environ.get("DJANGO_SETTINGS_MODULE"),
        notifications_services=__file__, order_routing=getattr(routing_module, "__file__", None),
        api_url="https://api.telegram.org/bot<REDACTED>/sendDocument", token_hash=fingerprint,
        token_length=len(token), chat_id=repr(chat_id), chat_type=type(chat_id).__name__,
        topic_id=repr(message_thread_id), topic_type=type(message_thread_id).__name__,
        caption_length=len(caption), document_path=str(file_path), document_size=os.path.getsize(file_path),
        reply_markup_length=len(data.get("reply_markup", "")), proxy=proxies,
        request_encoding="multipart/form-data")
    print(json.dumps(audit, ensure_ascii=False), flush=True)
    try:
        with open(file_path, "rb") as document:
            response = requests.post(
                f"https://api.telegram.org/bot{token}/sendDocument",
                data=data, files={"document": document}, timeout=60)
        body = response.json()
        message_id = (body.get("result") or {}).get("message_id")
        print(json.dumps(dict(routing_context or {}, event="order_telegram_response", pid=os.getpid(),
              status=response.status_code, description=str(body.get("description", "")).replace(token, "<REDACTED>"),
              ok=body.get("ok"), message_id=message_id), ensure_ascii=False), flush=True)
        if response.ok and body.get("ok") is True and type(message_id) is int and message_id > 0:
            logger.info("order_telegram_sent chat_id=%s topic_id=%s message_id=%s",
                        chat_id, message_thread_id, message_id)
            return message_id
        if body.get("ok") is True:
            from notifications.direct_orders import mark_group_send_uncertain
            mark_group_send_uncertain()
        logger.warning(
            "order_telegram_send_failed http_status=%s telegram_error=%s chat_id=%r topic_id=%r chat_type=%s topic_type=%s",
            response.status_code,
            body.get("description", "unknown"),
            chat_id,
            message_thread_id,
            type(chat_id).__name__,
            type(message_thread_id).__name__,
        )
    except Exception as exc:
        # Unknown Telegram acceptance cannot safely be retried automatically.
        from notifications.direct_orders import mark_group_send_uncertain
        mark_group_send_uncertain()
        # Request exceptions can contain the bot token in their URL.
        logger.warning("order_telegram_send_failed error_type=%s", type(exc).__name__)
    return None


def notify_sale_group_order_status(order, warning_text=None):
    """Serialize dispatch with cancellation and persist only actual Telegram IDs."""
    from django.db import transaction
    from orders.models import Order
    try:
        with transaction.atomic():
            fresh = Order.objects.select_for_update().get(pk=order.pk)
            if fresh.status == "cancelled":
                return delete_sale_group_order_message(fresh)
            from smartup_analytics.branch_review import held
            if not getattr(settings, "DIRECT_ORDER_GROUP_ROUTING", False) and held(fresh.pk):
                return False
            # Do not route stale callers to a later, unrelated workflow stage.
            if fresh.status != order.status:
                return False
            return _notify_sale_group_order_status_locked(fresh, warning_text)
    except Exception as exc:
        logger.warning("order_telegram_route_failed order=%s error_type=%s",
                       order.order_number, type(exc).__name__)
        return False


def _notify_sale_group_order_status_locked(order, warning_text=None):
    sale_group = get_sale_group_for_order(order)
    if not sale_group:
        logger.warning("SaleGroup topilmadi order=%s", getattr(order, "order_number", ""))
        return False

    if not sale_group.is_active:
        logger.warning("SaleGroup inactive order=%s", getattr(order, "order_number", ""))
        return False

    topic_id = sale_group.get_topic_id_for_status(order.status)
    if not topic_id:
        logger.warning("order_telegram_topic_missing order=%s status=%s", order.order_number, order.status)
        return False
    tracked = OrderTelegramMessage.objects.filter(order=order).first()
    if tracked:
        if (tracked.order_status == order.status and tracked.chat_id == str(sale_group.group_id)
                and tracked.topic_id == str(topic_id) and tracked.message_id > 0):
            return True
        if not delete_sale_group_order_message(order):
            return False
    excel_path = build_order_excel(order)
    keyboard = _build_order_status_keyboard(order)

    customer_name = getattr(order.customer, "full_name", "") or getattr(order.customer, "store_name", "") or getattr(order.customer, "name", "")

    # Display the persisted payable total; never recalculate money using floats.
    order_total_text = format_money(convert(order.total_amount,order.currency))

    caption = (
        f"Buyurtma: {order.order_number}\n"
        f"Status: {STATUS_LABELS.get(order.status, order.status)}\n"
        f"Mijoz: {customer_name}\n"
        f"Xarid summasi: {order_total_text} {label()}"
    )

    if is_loadtest_order(order):
        caption = "🧪 TEST — 50 SESSIYA YUKLAMA SINOVI\n⛔ BAJARMANG: haqiqiy mijoz buyurtmasi emas. Xabar avtomatik o‘chiriladi.\n\n" + caption

    if warning_text:
        caption += f"\n\n⚠️ {warning_text}"

    try:
        message_id = _send_telegram_document(
            chat_id=sale_group.group_id, file_path=excel_path, caption=caption,
            message_thread_id=topic_id, reply_markup=keyboard,
            routing_context={"order_number": order.order_number, "sale_group_id": sale_group.pk,
                             "store_code": sale_group.store.store_code})
        if type(message_id) is not int or message_id <= 0:
            return False
        OrderTelegramMessage.objects.update_or_create(
            order=order, defaults={"chat_id": str(sale_group.group_id),
            "topic_id": str(topic_id), "message_id": message_id, "order_status": order.status})
        return True
    finally:
        try:
            Path(excel_path).unlink(missing_ok=True)
        except OSError:
            logger.warning("order_telegram_excel_cleanup_failed order=%s", order.order_number)



def _tg_send_message(chat_id: int, text: str, include_webapp_button: bool = False, webapp_url=None):
    token = getattr(settings, "TELEGRAM_BOT_TOKEN", "")
    webapp_url = webapp_url if webapp_url is not None else getattr(settings, "WEBAPP_URL", "https://mobicomloyalty.uz")

    if not token:
        raise RuntimeError("TELEGRAM_BOT_TOKEN is empty")

    url = f"https://api.telegram.org/bot{token}/sendMessage"

    payload = {
        "chat_id": chat_id,
        "text": text,
    }

    if include_webapp_button:
        payload["reply_markup"] = {
            "inline_keyboard": [[
                {
                    "text": "Mini Appni ochish",
                    "web_app": {"url": webapp_url}
                }
            ]]
        }

    response = requests.post(url, json=payload, timeout=20)
    response.raise_for_status()
    data = response.json()

    if not data.get("ok"):
        raise RuntimeError(str(data))

    return data


def _get_broadcast_customers(broadcast):
    from .audience import select_customers
    return select_customers(broadcast)


def send_broadcast_message(broadcast):
    from .broadcast_jobs import delivery_lock
    with delivery_lock(broadcast.pk) as held:
        if not held:return False
        broadcast=BroadcastMessage.objects.get(pk=broadcast.pk)
        if broadcast.status == 'sent':return False
        return _send_broadcast_locked(broadcast)


def _send_broadcast_locked(broadcast):
    from .marketing_links import campaign_url
    customers = _get_broadcast_customers(broadcast)

    broadcast.status = "sending"
    broadcast.sent_at = None
    broadcast.save(update_fields=["status", "sent_at"])

    sent_any = False
    failed_any = False

    sent_telegram_ids = set()

    for customer in customers:
        telegram_id = getattr(customer, "telegram_id", None)
        if not telegram_id:
            continue

        telegram_id = str(telegram_id).strip()
        if telegram_id in sent_telegram_ids:
            continue

        if BroadcastLog.objects.filter(broadcast=broadcast, telegram_id=telegram_id, status='sent').exists():
            continue

        # A cart can change after the recipient query was evaluated. Recheck at delivery.
        if not _get_broadcast_customers(broadcast).filter(pk=customer.pk).exists():
            continue
        sent_telegram_ids.add(telegram_id)
        if not telegram_id:
            continue

        try:
            launch_url = campaign_url("broadcast", broadcast, customer) if broadcast.include_webapp_button else None
            if getattr(broadcast, "image", None):
                photo_ok = _send_telegram_photo(
                    chat_id=str(telegram_id),
                    image_path=broadcast.image.path,
                    caption=broadcast.message or "",
                    reply_markup=_build_webapp_reply_markup(launch_url) if bool(broadcast.include_webapp_button) else None,
                )
                if not photo_ok:raise ValueError("Rasmli xabar yuborilmadi")
            else:
                _tg_send_message(
                    chat_id=int(telegram_id),
                    text=broadcast.message,
                    include_webapp_button=bool(broadcast.include_webapp_button),
                    webapp_url=launch_url,
                )

            BroadcastLog.objects.create(
                broadcast=broadcast,
                telegram_id=int(telegram_id),
                status="sent",
            )
            sent_any = True
        except Exception as e:
            BroadcastLog.objects.create(
                broadcast=broadcast,
                telegram_id=int(telegram_id),
                status="failed",
                error=str(e),
            )
            failed_any = True

    broadcast.sent_at = timezone.now()
    if failed_any and not sent_any:
        broadcast.status = "failed"
    else:
        broadcast.status = "sent"
    broadcast.save(update_fields=["status", "sent_at"])


def send_direct_message(obj):
    from django.utils import timezone
    from .marketing_links import campaign_url

    if not obj.customer:
        return False

    telegram_id = str(obj.customer.telegram_id)
    text = obj.message or ""

    include_button = getattr(obj, "include_webapp_button", False)
    launch_url = campaign_url("direct", obj, obj.customer) if include_button else None

    if getattr(obj, "image", None):
        ok = _send_telegram_photo(
            chat_id=telegram_id,
            image_path=obj.image.path,
            caption=text,
            reply_markup=_build_webapp_reply_markup(launch_url) if include_button else None,
        )
        if not ok:
            raise ValueError("Rasmli xabar yuborilmadi")
    else:
        webapp_url = launch_url or ""

        if include_button and webapp_url:
            bot_token = getattr(settings, "TELEGRAM_BOT_TOKEN", "") or getattr(settings, "BOT_TOKEN", "")
            if not bot_token:
                raise ValueError("Bot token topilmadi")
            payload = {
                "chat_id": telegram_id,
                "text": text,
                "reply_markup": {
                    "inline_keyboard": [[
                        {
                            "text": "Buyurtma berish",
                            "web_app": {"url": webapp_url}
                        }
                    ]]
                }
            }
            r = requests.post(
                f"https://api.telegram.org/bot{bot_token}/sendMessage",
                json=payload,
                timeout=20
            )
            r.raise_for_status()
            if not r.json().get("ok"):raise ValueError("Telegram xabarni qabul qilmadi")
        else:
            result = send_telegram_message(chat_id=telegram_id, text=text)
            if not result.get("ok"):raise ValueError("Telegram xabarni qabul qilmadi")

    obj.status = "sent"
    obj.sent_at = timezone.now()
    obj.save(update_fields=["status", "sent_at"])

    return True


def delete_sale_group_order_message(order):
    """Keep failed deletions tracked, so cancellation can retry independently."""
    from django.db import transaction
    from orders.models import Order
    try:
        with transaction.atomic():
            Order.objects.select_for_update().get(pk=order.pk)
            tracked = OrderTelegramMessage.objects.filter(order=order).first()
            if not tracked:
                return True
            token = _get_bot_token()
            if not token:
                return False
            response = requests.post(
                f"https://api.telegram.org/bot{token}/deleteMessage",
                json={"chat_id": tracked.chat_id, "message_id": tracked.message_id}, timeout=20)
            body = response.json()
            print(json.dumps({"event": "order_telegram_delete_response", "order": order.order_number,
                  "chat_id": tracked.chat_id, "message_id": tracked.message_id,
                  "http_status": response.status_code, "ok": body.get("ok"),
                  "result": body.get("result"),
                  "description": str(body.get("description", "")).replace(token, "<REDACTED>")},
                  ensure_ascii=False), flush=True)
            deleted = response.ok and body.get("ok") is True and body.get("result") is True
            already_gone = (body.get("error_code") == 400 and
                            "message to delete not found" in body.get("description", "").lower())
            if deleted or already_gone:
                logger.info("order_telegram_deleted order=%s chat_id=%s message_id=%s",
                            order.order_number, tracked.chat_id, tracked.message_id)
                tracked.delete()
                return True
            logger.warning("order_telegram_delete_failed order=%s http_status=%s",
                           order.order_number, response.status_code)
    except Exception as exc:
        logger.warning("order_telegram_delete_failed order=%s error_type=%s",
                       order.order_number, type(exc).__name__)
    return False


def repair_missing_order_message(order):
    """Re-send only after Telegram positively proves the tracked message absent."""
    from django.db import transaction
    from orders.models import Order
    try:
        with transaction.atomic():
            order = Order.objects.select_for_update().get(pk=order.pk)
            tracked = OrderTelegramMessage.objects.filter(order=order).first()
            if order.status == "cancelled":
                return delete_sale_group_order_message(order)
            if not tracked:
                return False  # No evidence authorizing a new send here.
            token = _get_bot_token()
            if not token:
                return False
            response = requests.post(f"https://api.telegram.org/bot{token}/editMessageReplyMarkup",
                json={"chat_id": tracked.chat_id, "message_id": tracked.message_id,
                      "reply_markup": _build_order_status_keyboard(order)}, timeout=20)
            body = response.json()
            description = str(body.get("description", "")).lower()
            if (response.ok and body.get("ok") is True) or (body.get("error_code") == 400 and "message is not modified" in description):
                return True
            if body.get("error_code") != 400 or "message to edit not found" not in description:
                return False
            tracked.delete()
            # Preserve the current status, formatter and SaleGroup resolver.
            warning = "Mijoz Smartupda topilmadi.\nBuyurtmani Smartupga qo‘lda urish kerak." if tracked.order_status == "new" else None
            return _notify_sale_group_order_status_locked(order, warning_text=warning)
    except Exception as exc:
        logger.warning("order_telegram_repair_failed order=%s error_type=%s", order.order_number, type(exc).__name__)
        return False


def send_customer_validation_message(order,text):
    """Use the existing order/customer bot, distinguishing explicit rejection from uncertainty."""
    token=_get_bot_token()
    telegram_id=str(order.customer.telegram_id or '')
    if not token or not telegram_id:return {'outcome':'FAILED'}
    try:
        response=requests.post(f'https://api.telegram.org/bot{token}/sendMessage',
            json={'chat_id':telegram_id,'text':text},timeout=20)
        body=response.json()
    except Exception:
        # Never log an exception containing a credential-bearing URL.
        return {'outcome':'UNKNOWN'}
    message_id=body.get('result',{}).get('message_id') if isinstance(body,dict) else None
    if isinstance(body,dict) and body.get('ok') is True and type(message_id) is int and message_id>0:
        return {'outcome':'SENT','message_id':message_id}
    if isinstance(body,dict) and body.get('ok') is False and type(body.get('error_code')) is int:
        return {'outcome':'FAILED'}
    return {'outcome':'UNKNOWN'}
