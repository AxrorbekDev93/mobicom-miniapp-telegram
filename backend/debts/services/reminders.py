from __future__ import annotations

from datetime import timedelta

from django.utils import timezone

from debts.models import DebtAuditLog, DebtLedgerEntry
from debts.services.telegram_flow import _send_text


def build_reminder_text(entry: DebtLedgerEntry) -> str:
    customer_name = getattr(entry.customer, "full_name", "") or "mijoz"
    store_name = (
        getattr(entry.store, "name", None)
        or getattr(entry.store, "store_name", None)
        or getattr(entry.store, "title", None)
        or str(getattr(entry.store, "store_code", "Noma'lum do'kon"))
    )

    if entry.tx_type == DebtLedgerEntry.TX_TYPE_DEBT:
        return (
            f"Hurmatli {customer_name},\n\n"
            f"Sizga yuborilgan qarzdorlik tasdiqlash so‘rovi hali javobsiz qoldi.\n\n"
            f"Do‘kon: {store_name}\n"
            f"Summa: {entry.amount_usd} USD\n"
            f"Sana: {entry.tx_date.strftime('%d.%m.%Y') if hasattr(entry.tx_date, 'strftime') else entry.tx_date}\n\n"
            f"Iltimos, oldingi xabardagi tugma orqali tasdiqlang yoki inkor qiling."
        )

    return (
        f"Hurmatli {customer_name},\n\n"
        f"Sizga yuborilgan to‘lov tasdiqlash so‘rovi hali javobsiz qoldi.\n\n"
        f"Do‘kon: {store_name}\n"
        f"Summa: {entry.amount_usd} USD\n"
        f"Sana: {entry.tx_date.strftime('%d.%m.%Y') if hasattr(entry.tx_date, 'strftime') else entry.tx_date}\n\n"
        f"Iltimos, oldingi xabardagi tugma orqali tasdiqlang yoki inkor qiling."
    )


def send_pending_debt_reminders(hours: int = 5) -> dict:
    threshold = timezone.now() - timedelta(hours=hours)

    qs = (
        DebtLedgerEntry.objects.select_related("customer", "store")
        .filter(
            status=DebtLedgerEntry.STATUS_PENDING_CUSTOMER,
            created_at__lte=threshold,
            reminder_count=0,
        )
        .exclude(customer__telegram_id__isnull=True)
    )

    sent = 0
    failed = 0
    skipped = 0

    for entry in qs:
        telegram_id = getattr(entry.customer, "telegram_id", None)
        if not telegram_id:
            skipped += 1
            continue

        try:
            _send_text(int(telegram_id), build_reminder_text(entry))
            entry.reminder_count += 1
            entry.last_reminder_at = timezone.now()
            entry.save(update_fields=["reminder_count", "last_reminder_at", "updated_at"])

            DebtAuditLog.objects.create(
                ledger_entry=entry,
                action_type=DebtAuditLog.ACTION_REMINDER_SENT,
                old_data={},
                new_data={
                    "reminder_count": entry.reminder_count,
                    "last_reminder_at": entry.last_reminder_at.isoformat() if entry.last_reminder_at else "",
                },
                performed_by=None,
            )
            sent += 1
        except Exception:
            failed += 1

    return {
        "sent": sent,
        "failed": failed,
        "skipped": skipped,
    }
