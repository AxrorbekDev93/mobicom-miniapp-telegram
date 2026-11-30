from decimal import Decimal

from debts.models import DebtDispute, DebtLedgerEntry, DebtLimit


def _money(value) -> Decimal:
    try:
        return Decimal(str(value or 0))
    except Exception:
        return Decimal("0")


def calculate_customer_debt(customer):
    entries = DebtLedgerEntry.objects.filter(
        customer=customer,
        status=DebtLedgerEntry.STATUS_CONFIRMED,
    ).exclude(status=DebtLedgerEntry.STATUS_CANCELLED)

    debt = Decimal("0")
    payment = Decimal("0")

    for entry in entries:
        if entry.tx_type == DebtLedgerEntry.TX_TYPE_DEBT:
            debt += _money(entry.amount_usd)
        elif entry.tx_type == DebtLedgerEntry.TX_TYPE_PAYMENT:
            payment += _money(entry.amount_usd)

    result = debt - payment
    return result if result > 0 else Decimal("0")


def get_customer_limit(customer):
    limit = (
        DebtLimit.objects.filter(customer=customer, is_active=True)
        .order_by("-id")
        .first()
    )
    return _money(limit.limit_amount_usd) if limit else Decimal("0")


def has_open_dispute(customer):
    return DebtDispute.objects.filter(
        customer=customer,
        status__in=[
            DebtDispute.STATUS_OPEN,
            DebtDispute.STATUS_REVIEWING,
        ],
    ).exists()


def get_customer_debt_status_key(customer):
    debt = calculate_customer_debt(customer)
    limit = get_customer_limit(customer)

    if has_open_dispute(customer):
        return "blocked_dispute"

    if limit > 0 and debt > limit:
        return "blocked_limit"

    return "allowed"


def get_customer_debt_status_short(customer):
    key = get_customer_debt_status_key(customer)

    if key == "blocked_dispute":
        return "❌ Blok"
    if key == "blocked_limit":
        return "❌ Blok"
    return "✅ Mumkin"


def get_customer_debt_status_full(customer):
    key = get_customer_debt_status_key(customer)

    if key == "blocked_dispute":
        return "❌ Qarzdorlik berish mumkin emas (dispute bor)"
    if key == "blocked_limit":
        return "❌ Qarzdorlik berish mumkin emas (limitdan oshgan)"
    return "✅ Qarzdorlik berish mumkin"


def get_customer_debt_transactions(customer, limit=10):
    return (
        DebtLedgerEntry.objects.select_related("store")
        .filter(customer=customer)
        .exclude(status=DebtLedgerEntry.STATUS_CANCELLED)
        .order_by("-created_at")[:limit]
    )
