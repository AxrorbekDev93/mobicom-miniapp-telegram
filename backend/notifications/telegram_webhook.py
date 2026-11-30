
from debts.services.bot_commands import (
    build_qarzdorliklarim_text,
    build_limit_text,
)
from debts.services.telegram_flow import _send_text


from debts.services.telegram_flow import (
    handle_debt_callback_update,
    handle_debt_rejection_message,
)


import os
import re
import requests
from django.conf import settings
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from notifications.services import (
    _answer_callback_query,
    _edit_message_reply_markup,
    notify_customer_order_status,
    notify_sale_group_order_status,
    delete_sale_group_order_message,
)
from notifications.models import OrderTelegramMessage
from orders.models import Order
from orders.services import update_order_status


from registrations.models import PendingRegistration
from registrations.deep_links import continuation_url, remember_target, normalize_target
from customers.models import Customer

PHONE_RE = re.compile(r"^\+998\d{9}$")


def send_message(chat_id: int, text: str):
    token = getattr(settings, "TELEGRAM_BOT_TOKEN", "")
    if not token:
        return

    url = f"https://api.telegram.org/bot{token}/sendMessage"
    try:
        requests.post(url, json={"chat_id": chat_id, "text": text}, timeout=20)
    except Exception:
        pass


def send_webapp_button(chat_id: int, text: str, telegram_id=None):
    token = getattr(settings, "TELEGRAM_BOT_TOKEN", "")
    webapp_url = continuation_url(telegram_id or chat_id)
    if not token:
        return

    url = f"https://api.telegram.org/bot{token}/sendMessage"
    payload = {
        "chat_id": chat_id,
        "text": text,
        "reply_markup": {
            "inline_keyboard": [[
                {
                    "text": "Mini Appni ochish",
                    "web_app": {"url": webapp_url}
                }
            ]]
        },
    }
    try:
        requests.post(url, json=payload, timeout=20)
    except Exception:
        pass


def start_registration(telegram_id: int, chat_id: int):
    reg, _ = PendingRegistration.objects.get_or_create(
        telegram_id=telegram_id,
        defaults={
            "chat_id": chat_id,
            "status": "pending",
            "current_step": "full_name",
        },
    )

    reg.chat_id = chat_id
    reg.status = "pending"
    reg.current_step = "full_name"
    reg.full_name = ""
    reg.phone = ""
    reg.shop_address = ""
    reg.admin_note = ""
    reg.assigned_store = None
    reg.assigned_region = ""
    reg.assigned_price_type = ""
    reg.sap_id = ""
    reg.save()

    send_message(
        chat_id,
        "Ro'yhatdan o'tishni davom ettiring va bot orqali 3ta buyurtmangizga 3% chegirmaga ega bo'ling!\n\n1/3 Ism familiyangizni yuboring",
    )


def process_registration_step(reg: PendingRegistration, text: str):
    chat_id = reg.chat_id or reg.telegram_id
    text = (text or "").strip()

    if reg.status in ("approved", "rejected"):
        send_message(
            chat_id,
            f"Sizning so'rovingiz holati: {reg.status}.",
        )
        return

    if not text:
        send_message(chat_id, "Iltimos, bo'sh xabar yubormang.")
        return

    if reg.current_step == "full_name":
        reg.full_name = text
        reg.current_step = "phone"
        reg.save()
        send_message(chat_id, "2/3 Telefon raqamingizni yuboring. Masalan: +998 XX XXX XX XX")
        return

    if reg.current_step == "phone":
        if not PHONE_RE.match(text):
            send_message(chat_id, "Telefon raqam noto'g'ri formatda. Masalan: +998 XX XXX XX XX")
            return
        reg.phone = text
        reg.current_step = "shop_address"
        reg.save()
        send_message(chat_id, "3/3 Do'koningiz manzilini kiriting. Masalan: Toshkent shahri, O'rikzor bozori")
        return

    if reg.current_step == "shop_address":
        reg.shop_address = text
        reg.current_step = "done"
        reg.status = "pending"
        reg.save()
        send_message(
            chat_id,
            "Ma'lumotlaringiz qabul qilindi.\n\nAdmin ko'rib chiqqach, sizga Mini App tugmasi yuboriladi.",
        )
        return

    send_message(
        chat_id,
        "So'rovingiz allaqachon qabul qilingan. Admin tasdiqlashini kuting.",
    )


def handle_start_or_app(telegram_id: int, chat_id: int, start_param=""):
    target = normalize_target(start_param)
    if target:
        try:
            remember_target(telegram_id, target)
        except OSError:
            send_message(chat_id, "Havolani saqlab bo‘lmadi. Birozdan so‘ng qayta urinib ko‘ring.")
            return
    from customers.start_messages import select_start_message
    customer = Customer.objects.filter(telegram_id=telegram_id).first()
    from core.ordering import global_ordering_enabled
    # Preserve the existing registration flow when globally open and not registered.
    if customer is not None or not global_ordering_enabled():
        text, allowed = select_start_message(customer)
        if allowed:
            send_webapp_button(chat_id, text, telegram_id=telegram_id)
        else:
            send_message(chat_id, text)
        return

    reg = PendingRegistration.objects.filter(telegram_id=telegram_id).order_by("-id").first()

    if reg:
        if reg.status == "pending":
            reg.chat_id = chat_id
            reg.save(update_fields=["chat_id"])

            if reg.current_step == "full_name" or not reg.full_name:
                reg.current_step = "full_name"
                reg.save(update_fields=["current_step"])
                send_message(
                    chat_id,
                    "Ro'yhatdan o'tishni davom ettiring va bot orqali 3ta buyurtmangizga 3% chegirmaga ega bo'ling!\n\n1/3 Ism familiyangizni yuboring",
                )
                return

            if reg.current_step == "phone" or not reg.phone:
                reg.current_step = "phone"
                reg.save(update_fields=["current_step"])
                send_message(chat_id, "2/3 Telefon raqamingizni yuboring. Masalan: +998 XX XXX XX XX")
                return

            if reg.current_step == "shop_address" or not reg.shop_address:
                reg.current_step = "shop_address"
                reg.save(update_fields=["current_step"])
                send_message(chat_id, "3/3 Do'koningiz manzilini kiriting. Masalan: Toshkent shahri, O'rikzor bozori")
                return

            send_message(
                chat_id,
                "So'rovingiz qabul qilingan va ko'rib chiqilmoqda.\n\nAdmin tasdiqlagach sizga Mini App tugmasi yuboriladi."
            )
            return

        if reg.status == "rejected":
            send_message(
                chat_id,
                "So'rovingiz tasdiqlanmadi.\n\nQayta ro'yhatdan o'tish uchun /start ni bosing."
            )
            return

    start_registration(telegram_id, chat_id)


class TelegramWebhookAPIView(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []

    def post(self, request):
        data = request.data or {}
        from notifications.sales_group_assistant import handle as sales_group_reply
        if sales_group_reply(request, data):
            return Response({'ok': True}, status=200)

        from smartup_analytics.price_consent import callback as price_callback
        if price_callback(data):
            return Response({'ok': True}, status=200)

        from smartup_analytics.branch_review import callback as branch_callback
        if branch_callback(data):
            return Response({'ok': True}, status=200)

        # ==== DEBT CALLBACK HANDLE START ====
        try:
            if handle_debt_callback_update(data):
                return JsonResponse({"ok": True})
        except Exception as exc:
            print(f"DEBT CALLBACK ERROR: {exc}")

        try:
            if handle_debt_rejection_message(data):
                return JsonResponse({"ok": True})
        except Exception as exc:
            print(f"DEBT REJECTION ERROR: {exc}")
        # ==== DEBT CALLBACK HANDLE END ====

        callback = data.get("callback_query")
        if callback:
            callback_id = callback.get("id", "")
            callback_data = callback.get("data", "")
            message = callback.get("message") or {}
            chat = message.get("chat") or {}
            message_id = message.get("message_id")

            if not callback_data.startswith("ordstatus|"):
                _answer_callback_query(callback_id, "Noma'lum amal")
                return Response({"ok": True}, status=200)

            try:
                _, order_number, new_status = callback_data.split("|", 2)

                allowed_transitions = {
                    "new": {"confirmed", "cancelled"},
                    "confirmed": {"processing"},
                    "processing": {"shipped"},
                    "shipped": {"completed"},
                    "completed": set(),
                    "cancelled": set(),
                }
            except ValueError:
                _answer_callback_query(callback_id, "Xato callback")
                return Response({"ok": True}, status=200)

            try:
                order = Order.objects.prefetch_related("items").get(order_number=order_number)
            except Order.DoesNotExist:
                _answer_callback_query(callback_id, "Buyurtma topilmadi")
                return Response({"ok": True}, status=200)

            # A stale/foreign callback must not mutate this order or another message.
            if not OrderTelegramMessage.objects.filter(order=order, chat_id=str(chat.get("id")),
                                                        message_id=message_id).exists():
                _answer_callback_query(callback_id, "Bu xabar faol buyurtmaga tegishli emas")
                return Response({"ok": True}, status=200)

            try:

                old_status = order.status
                if new_status not in allowed_transitions.get(old_status, set()):
                    _answer_callback_query(callback_id, "Bu amal hozirgi status uchun mumkin emas")
                    return Response({"ok": True}, status=200)

                order = update_order_status(order, new_status)
            except ValueError as e:
                _answer_callback_query(callback_id, str(e))
                return Response({"ok": True}, status=200)

            _answer_callback_query(callback_id, f"Status: {order.status}")

            try:
                notify_customer_order_status(order)
            except Exception:
                pass  # A customer DM failure must not block the sales-group workflow.
            if order.status == "cancelled":
                delete_sale_group_order_message(order)
            else:
                notify_sale_group_order_status(order)
            return Response({"ok": True}, status=200)

        message = data.get("message") or {}
        text = (message.get("text") or "").strip()
        from_user = message.get("from") or {}
        chat = message.get("chat") or {}

        telegram_id = from_user.get("id")
        chat_id = chat.get("id")

        if not telegram_id or not chat_id:
            return Response({"ok": True}, status=200)

        if text.split(" ", 1)[0].split("@", 1)[0] in ("/start", "/app"):
            # Only the existing private-chat flow may bind a sender destination.
            if str(chat_id) != str(telegram_id) or chat.get("type", "private") != "private":
                return Response({"ok": True}, status=200)
            parts = text.split(maxsplit=1)
            handle_start_or_app(telegram_id, chat_id, parts[1] if len(parts) == 2 else "")
            return Response({"ok": True}, status=200)

        customer = Customer.objects.filter(telegram_id=telegram_id).first()

        if text == "/qarzdorliklarim":
            if not customer:
                _send_text(chat_id, "Siz tizimda topilmadingiz.")
            else:
                _send_text(chat_id, build_qarzdorliklarim_text(customer))
            return Response({"ok": True}, status=200)

        if text == "/limit":
            if not customer:
                _send_text(chat_id, "Siz tizimda topilmadingiz.")
            else:
                _send_text(chat_id, build_limit_text(customer))
            return Response({"ok": True}, status=200)

        reg = PendingRegistration.objects.filter(telegram_id=telegram_id).first()
        if reg and reg.status == "pending" and reg.current_step != "done":
            process_registration_step(reg, text)
            return Response({"ok": True}, status=200)

        return Response({"ok": True}, status=200)

