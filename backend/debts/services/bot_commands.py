from __future__ import annotations

from decimal import Decimal

from debts.models import DebtLedgerEntry, DebtLimit


def _store_name(store) -> str:
    return (
        getattr(store, "name", None)
        or getattr(store, "store_name", None)
        or getattr(store, "title", None)
        or str(getattr(store, "store_code", "Noma'lum do'kon"))
    )


def _fmt_money(value) -> str:
    try:
        return f"{Decimal(str(value)):.2f}"
    except Exception:
        return "0.00"


def _get_active_confirmed_entries(customer):
    return (
        DebtLedgerEntry.objects.select_related("store")
        .filter(customer=customer, status=DebtLedgerEntry.STATUS_CONFIRMED)
        .exclude(status=DebtLedgerEntry.STATUS_CANCELLED)
        .order_by("store_id", "tx_date", "id")
    )


def _build_remaining_debts(customer):
    entries = list(_get_active_confirmed_entries(customer))

    by_store = {}
    for entry in entries:
        by_store.setdefault(entry.store_id, {"store": entry.store, "debts": [], "payments": []})
        if entry.tx_type == DebtLedgerEntry.TX_TYPE_DEBT:
            by_store[entry.store_id]["debts"].append(entry)
        elif entry.tx_type == DebtLedgerEntry.TX_TYPE_PAYMENT:
            by_store[entry.store_id]["payments"].append(entry)

    result = []
    total_remaining = Decimal("0.00")

    for payload in by_store.values():
        payment_left = sum(Decimal(str(x.amount_usd)) for x in payload["payments"])

        for debt in payload["debts"]:
            debt_amount = Decimal(str(debt.amount_usd))

            if payment_left >= debt_amount:
                payment_left -= debt_amount
                remaining = Decimal("0.00")
            else:
                remaining = debt_amount - payment_left
                payment_left = Decimal("0.00")

            if remaining > 0:
                total_remaining += remaining
                result.append(
                    {
                        "entry": debt,
                        "remaining": remaining,
                        "store_name": _store_name(debt.store),
                    }
                )

    result.sort(key=lambda x: (x["entry"].tx_date, x["entry"].id), reverse=True)
    return result, total_remaining


def build_qarzdorliklarim_text(customer) -> str:
    debts, total_remaining = _build_remaining_debts(customer)

    if not debts:
        return "Sizda aktiv qarzdorlik mavjud emas."

    lines = [f"📌 Sizning faol qarzdorliklaringiz ({len(debts)} ta):", ""]

    for item in debts:
        entry = item["entry"]
        remaining = item["remaining"]

        lines.extend(
            [
                f"#{entry.id}",
                f"Olingan sana: {entry.tx_date.strftime('%d.%m.%Y')}",
                f"Olingan summa: {_fmt_money(entry.amount_usd)} USD",
                f"Qolgan: {_fmt_money(remaining)} USD",
                f"Do'kon: {item['store_name']}",
                f"To‘lov sanasi: {entry.due_date.strftime('%d.%m.%Y') if entry.due_date else '-'}",
                "",
            ]
        )

    lines.append(f"Jami qolgan qarz: {_fmt_money(total_remaining)} USD")
    return "\n".join(lines)


def build_limit_text(customer) -> str:
    limit_obj = (
        DebtLimit.objects.filter(customer=customer, is_active=True)
        .order_by("-id")
        .first()
    )

    limit_amount = Decimal(str(limit_obj.limit_amount_usd)) if limit_obj else Decimal("0.00")
    _, total_remaining = _build_remaining_debts(customer)

    customer_name = getattr(customer, "full_name", "") or "mijoz"

    text = (
        f"Hurmatli {customer_name}, sizga kompaniyamiz tomonidan qarzdorlik uchun "
        f"ajratilgan byudjet: {_fmt_money(limit_amount)} USD.\n"
        f"Qarzdorlik qaytarilish muddati bosh ofis tomonidan belgilanadi."
    )

    if total_remaining > limit_amount and limit_amount > 0:
        text += "\n\n⚠️ Diqqat: siz belgilangan limitdan oshgansiz."

    return text
