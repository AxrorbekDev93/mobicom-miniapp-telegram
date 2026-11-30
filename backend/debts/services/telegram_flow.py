from __future__ import annotations

import logging
from datetime import date, datetime
from typing import Any

import requests
from django.conf import settings
from django.core.cache import cache

from debts.models import DebtAuditLog, DebtDispute, DebtLedgerEntry

logger = logging.getLogger(__name__)

REJECT_REASON_CACHE_PREFIX = "debt_reject_reason_wait"


def _bot_token() -> str:
    return getattr(settings, "TELEGRAM_BOT_TOKEN", "") or getattr(settings, "BOT_TOKEN", "")


def _api(method: str, payload: dict[str, Any]) -> dict[str, Any]:
    token = _bot_token()
    if not token:
        raise RuntimeError("TELEGRAM_BOT_TOKEN is empty")

    url = f"https://api.telegram.org/bot{token}/{method}"
    resp = requests.post(url, json=payload, timeout=20)
    resp.raise_for_status()
    data = resp.json()
    if not data.get("ok"):
        raise RuntimeError(f"Telegram API error: {data}")
    return data


def _send_text(chat_id: int, text: str, reply_markup: dict | None = None) -> dict[str, Any]:
    payload = {
        "chat_id": int(chat_id),
        "text": text,
    }
    if reply_markup:
        payload["reply_markup"] = reply_markup
    return _api("sendMessage", payload)


def _answer_callback(callback_query_id: str, text: str) -> None:
    try:
        _api("answerCallbackQuery", {"callback_query_id": callback_query_id, "text": text})
    except Exception as exc:
        logger.warning("Debt callback answer failed: %s", exc)


def _edit_reply_markup(chat_id: int, message_id: int) -> None:
    try:
        _api(
            "editMessageReplyMarkup",
            {
                "chat_id": int(chat_id),
                "message_id": int(message_id),
                "reply_markup": {"inline_keyboard": []},
            },
        )
    except Exception as exc:
        logger.warning("Debt editMessageReplyMarkup failed: %s", exc)


def _reason_cache_key(telegram_id: int) -> str:
    return f"{REJECT_REASON_CACHE_PREFIX}:{telegram_id}"


def _fmt_date(value: Any) -> str:
    if not value:
        return "-"

    if isinstance(value, datetime):
        return value.strftime("%d.%m.%Y")

    if isinstance(value, date):
        return value.strftime("%d.%m.%Y")

    if isinstance(value, str):
        value = value.strip()
        if not value:
            return "-"
        try:
            return datetime.strptime(value[:10], "%Y-%m-%d").strftime("%d.%m.%Y")
        except Exception:
            pass
        try:
            return datetime.strptime(value[:10], "%d.%m.%Y").strftime("%d.%m.%Y")
        except Exception:
            pass
        return value

    return str(value)


def build_entry_message(entry: DebtLedgerEntry) -> str:
    customer_name = getattr(entry.customer, "full_name", "") or "mijoz"
    store_name = (
        getattr(entry.store, "name", None)
        or getattr(entry.store, "store_name", None)
        or entry.store.store_code
    )

    tx_date_text = _fmt_date(entry.tx_date)
    due_date_text = _fmt_date(entry.due_date)

    if entry.tx_type == DebtLedgerEntry.TX_TYPE_DEBT:
        return (
            f"Hurmatli {customer_name},\n\n"
            f"Siz {tx_date_text} kuni {store_name} do‘konidan "
            f"{entry.amount_usd} USD qarz oldingiz.\n\n"
            f"📅 Qaytarish muddati: {due_date_text}\n"
            f"⏳ Kun: {entry.debt_days}\n\n"
            f"Tasdiqlaysizmi?"
        )

    return (
        f"Hurmatli {customer_name},\n\n"
        f"Sizning {tx_date_text} kuni {store_name} do‘koniga "
        f"{entry.amount_usd} USD to‘lov qilganingiz tizimga kiritildi.\n\n"
        f"Tasdiqlaysizmi?"
    )


def send_debt_entry_confirmation(entry: DebtLedgerEntry) -> bool:
    telegram_id = getattr(entry.customer, "telegram_id", None)
    if not telegram_id:
        logger.warning("Debt entry %s customer has no telegram_id", entry.id)
        return False

    text = build_entry_message(entry)
    keyboard = {
        "inline_keyboard": [
            [
                {"text": "✅ Tasdiqlayman", "callback_data": f"debt:confirm:{entry.id}"},
                {"text": "❌ Inkor qilaman", "callback_data": f"debt:reject:{entry.id}"},
            ]
        ]
    }

    result = _send_text(int(telegram_id), text, reply_markup=keyboard)
    message_id = ((result or {}).get("result") or {}).get("message_id")
    if message_id:
        entry.customer_message_id = str(message_id)
        entry.save(update_fields=["customer_message_id", "updated_at"])
    return True


def handle_debt_callback_update(update: dict[str, Any]) -> bool:
    cb = update.get("callback_query") or {}
    data = cb.get("data") or ""
    if data.startswith("debtbalance:reject:"):
        from customers.models import Customer

        parts = data.split(":")
        if len(parts) != 3:
            if callback_query_id:
                _answer_callback(callback_query_id, "Noto‘g‘ri callback.")
            return True

        try:
            customer_id = int(parts[2])
        except ValueError:
            if callback_query_id:
                _answer_callback(callback_query_id, "Noto‘g‘ri customer ID.")
            return True

        customer = Customer.objects.filter(id=customer_id).first()

        if not customer:
            if callback_query_id:
                _answer_callback(callback_query_id, "Mijoz topilmadi.")
            return True

        if int(getattr(customer, "telegram_id", 0) or 0) != int(telegram_id):
            if callback_query_id:
                _answer_callback(callback_query_id, "Bu qarzdorlik sizga tegishli emas.")
            return True

        DebtLedgerEntry.objects.filter(
            customer_id=customer_id,
            status=DebtLedgerEntry.STATUS_PENDING_CUSTOMER,
        ).update(status=DebtLedgerEntry.STATUS_REJECTED)

        if callback_query_id:
            _answer_callback(callback_query_id, "Qarzdorlik inkor qilindi.")

        if message_id:
            _edit_reply_markup(chat_id, message_id)

        _send_text(
            int(chat_id),
            "Sizning qarzdorlik bo‘yicha e’tirozingiz qabul qilindi. "
            "Operatorlar siz bilan bog‘lanadi."
        )

        return True

    if not data.startswith("debt:"):
        return False

    from_user = cb.get("from") or {}
    telegram_id = from_user.get("id")
    callback_query_id = cb.get("id")
    cb_msg = cb.get("message") or {}
    chat = cb_msg.get("chat") or {}
    chat_id = chat.get("id")
    message_id = cb_msg.get("message_id")

    if not telegram_id or not chat_id:
        if callback_query_id:
            _answer_callback(callback_query_id, "Xatolik yuz berdi.")
        return True

    parts = data.split(":")
    if len(parts) != 3:
        if callback_query_id:
            _answer_callback(callback_query_id, "Noto‘g‘ri callback.")
        return True

    action = parts[1]
    try:
        entry_id = int(parts[2])
    except ValueError:
        if callback_query_id:
            _answer_callback(callback_query_id, "Noto‘g‘ri entry ID.")
        return True

    entry = DebtLedgerEntry.objects.select_related("customer", "store").filter(id=entry_id).first()
    if not entry:
        if callback_query_id:
            _answer_callback(callback_query_id, "Yozuv topilmadi.")
        return True

    if int(getattr(entry.customer, "telegram_id", 0) or 0) != int(telegram_id):
        if callback_query_id:
            _answer_callback(callback_query_id, "Bu yozuv sizga tegishli emas.")
        return True

    if action == "confirm":
        if entry.status == DebtLedgerEntry.STATUS_CONFIRMED:
            if callback_query_id:
                _answer_callback(callback_query_id, "Allaqachon tasdiqlangan.")
            return True

        entry.status = DebtLedgerEntry.STATUS_CONFIRMED
        entry.save(update_fields=["status", "updated_at"])

        DebtAuditLog.objects.create(
            ledger_entry=entry,
            action_type=DebtAuditLog.ACTION_CONFIRMED,
            old_data={},
            new_data={"status": DebtLedgerEntry.STATUS_CONFIRMED},
            performed_by=None,
        )

        if callback_query_id:
            _answer_callback(callback_query_id, "Tasdiqlandi.")
        if message_id:
            _edit_reply_markup(chat_id, message_id)
        _send_text(int(chat_id), "Rahmat. Operatsiya tasdiqlandi.")
        return True

    if action == "reject":
        cache.set(_reason_cache_key(int(telegram_id)), entry.id, timeout=60 * 30)

        if callback_query_id:
            _answer_callback(callback_query_id, "Sababni yozib yuboring.")
        _send_text(
            int(chat_id),
            "Iltimos, inkor sababini bitta xabar qilib yuboring.\n\nMasalan: Bu operatsiya meniki emas.",
        )
        return True

    if callback_query_id:
        _answer_callback(callback_query_id, "Noma’lum amal.")
    return True


def handle_debt_rejection_message(update: dict[str, Any]) -> bool:
    msg = update.get("message") or {}
    text = (msg.get("text") or "").strip()
    if not text:
        return False

    from_user = msg.get("from") or {}
    telegram_id = from_user.get("id")
    chat = msg.get("chat") or {}
    chat_id = chat.get("id")

    if not telegram_id or not chat_id:
        return False

    entry_id = cache.get(_reason_cache_key(int(telegram_id)))
    if not entry_id:
        return False

    entry = DebtLedgerEntry.objects.select_related("customer", "store").filter(id=entry_id).first()
    if not entry:
        cache.delete(_reason_cache_key(int(telegram_id)))
        _send_text(int(chat_id), "Qarzdorlik yozuvi topilmadi.")
        return True

    entry.status = DebtLedgerEntry.STATUS_REJECTED
    entry.rejection_reason = text
    entry.save(update_fields=["status", "rejection_reason", "updated_at"])

    DebtDispute.objects.update_or_create(
        ledger_entry=entry,
        defaults={
            "customer": entry.customer,
            "store": entry.store,
            "reason": text,
            "status": DebtDispute.STATUS_OPEN,
        },
    )

    DebtAuditLog.objects.create(
        ledger_entry=entry,
        action_type=DebtAuditLog.ACTION_REJECTED,
        old_data={},
        new_data={"status": DebtLedgerEntry.STATUS_REJECTED, "reason": text},
        performed_by=None,
    )

    cache.delete(_reason_cache_key(int(telegram_id)))
    _send_text(int(chat_id), "Sabab qabul qilindi. Ma’lumot debt bo‘limiga yuborildi.")
    return True


def send_customer_balance_summary(customer_id):
    from decimal import Decimal
    from django.db.models import Sum
    from django.utils import timezone

    from customers.models import Customer
    from debts.models import DebtLedgerEntry

    customer = Customer.objects.filter(id=customer_id).first()
    if not customer or not customer.telegram_id:
        return False

    debt_sum = (
        DebtLedgerEntry.objects.filter(
            customer_id=customer_id,
            tx_type=DebtLedgerEntry.TX_TYPE_DEBT,
        ).aggregate(total=Sum("amount_usd")).get("total")
        or Decimal("0")
    )

    payment_sum = (
        DebtLedgerEntry.objects.filter(
            customer_id=customer_id,
            tx_type=DebtLedgerEntry.TX_TYPE_PAYMENT,
        ).aggregate(total=Sum("amount_usd")).get("total")
        or Decimal("0")
    )

    total_balance = debt_sum - payment_sum
    today = timezone.localdate().strftime("%d.%m.%Y")

    total_text = f"{total_balance:,.2f}".replace(",", " ")

    text = (
        f"👤 Hurmatli {customer.full_name}\n\n"
        f"📅 Sana: {today}\n\n"
        f"💰 Umumiy qarzdorligingiz:\n"
        f"<b>{total_text} USD</b>\n\n"
        f"Agar qarzdorlik summasi noto‘g‘ri bo‘lsa, pastdagi “❌ Inkor” tugmasini bosing.\n\n"
        f"Agar inkor qilinmasa, ushbu qarzdorlik mijoz tomonidan qabul qilingan deb hisoblanadi."
    )

    keyboard = {
        "inline_keyboard": [
            [
                {
                    "text": "❌ Inkor",
                    "callback_data": f"debtbalance:reject:{customer.id}",
                }
            ]
        ]
    }

    _send_text(
        int(customer.telegram_id),
        text,
        reply_markup=keyboard,
    )
    return True
