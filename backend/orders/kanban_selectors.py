from core.currency import amount_expr, convert, display, default_currency
from decimal import Decimal
from django.db.models import Sum, Count, Q
from django.db.models.functions import Coalesce
from django.utils import timezone

from .models import Order
from .kanban_filters import filtered_orders, get_store_choices


KANBAN_STATUSES = [
    ("new", "New"),
    ("confirmed", "Confirmed"),
    ("processing", "Processing"),
    ("shipped", "Shipped"),
    ("completed", "Completed"),
    ("cancelled", "Cancelled"),
]


def _money_str(value):
    return display(value or 0)


def _age_parts(dt):
    if not dt:
        return 0, "—"

    now = timezone.localtime()
    dt = timezone.localtime(dt)
    total_minutes = int((now - dt).total_seconds() // 60)

    if total_minutes < 60:
        return total_minutes, f"{total_minutes} daqiqa"
    if total_minutes < 1440:
        hours = total_minutes // 60
        minutes = total_minutes % 60
        if minutes:
            return total_minutes, f"{hours} soat {minutes} daqiqa"
        return total_minutes, f"{hours} soat"

    days = total_minutes // 1440
    hours = (total_minutes % 1440) // 60
    if hours:
        return total_minutes, f"{days} kun {hours} soat"
    return total_minutes, f"{days} kun"


def _age_level(status, age_minutes):
    if status != "new":
        return "normal"
    if age_minutes >= 30:
        return "danger"
    if age_minutes >= 15:
        return "warning"
    return "normal"


def get_order_kanban_data(store_code=None, q=None, start_date=None, end_date=None):
    qs = filtered_orders(store_code=store_code, q=q, start_date=start_date, end_date=end_date)

    summaries_raw = (
        qs.values("status")
        .annotate(
            count=Count("id"),
            total_amount=Coalesce(Sum(amount_expr('total_amount','currency')), Decimal("0.00")),
        )
    )
    summary_map = {
        row["status"]: {
            "count": row["count"],
            "total_amount": row["total_amount"],
        }
        for row in summaries_raw
    }

    cards_by_status = {key: [] for key, _ in KANBAN_STATUSES}

    orders = qs.order_by("created_at")
    for order in orders:
        age_minutes, age_text = _age_parts(order.created_at)
        store_name = getattr(order.customer, "store_name", "") or "—"
        store_code = getattr(order.customer, "store_code", "") or "—"
        customer_name = getattr(order.customer, "full_name", "") or "—"
        customer_code = getattr(order.customer, "sap_id", "") or "—"

        cards_by_status.setdefault(order.status, []).append({
            "id": order.id,
            "order_number": order.order_number or f"#{order.id}",
            "customer_name": customer_name,
            "customer_code": customer_code,
            "store_name": store_name,
            "store_code": store_code,
            "status": order.status,
            "total_qty": order.total_qty or 0,
            "total_amount": convert(order.total_amount or 0,order.currency),
            "total_amount_display": _money_str(convert(order.total_amount or 0,order.currency)),
            "created_at_display": timezone.localtime(order.created_at).strftime("%d.%m.%Y %H:%M"),
            "age_minutes": age_minutes,
            "age_text": age_text,
            "waiting_text": age_text if order.status == "new" else "—",
            "age_level": _age_level(order.status, age_minutes),
            "admin_change_url": f"/admin/orders/order/{order.id}/change/",
        })

    columns = []
    for key, label in KANBAN_STATUSES:
        summary = summary_map.get(key, {})
        total_amount = summary.get("total_amount", Decimal("0.00"))
        columns.append({
            "key": key,
            "label": label,
            "count": summary.get("count", 0),
            "total_amount": total_amount,
            "total_amount_display": _money_str(total_amount),
            "cards": cards_by_status.get(key, []),
            "store_breakdown": get_store_breakdown(cards_by_status.get(key, [])),
            "avg_age": humanize_minutes(avg_age_minutes(cards_by_status.get(key, [])))
        })

    store_choices = get_store_choices()

    return {
        "columns": columns,
        "store_choices": store_choices,
        "total_orders": qs.count(),
        "total_amount_display": _money_str(
            qs.aggregate(total=Coalesce(Sum(amount_expr('total_amount','currency')), Decimal("0.00")))["total"]
        ),
    }


from collections import defaultdict

def get_store_breakdown(cards):
    data = defaultdict(lambda: {"count": 0, "sum": 0, "name": ""})

    for card in cards:
        code = card.get("store_code", "—")
        name = card.get("store_name", code)
        amount = card.get("total_amount", 0) or 0

        data[code]["name"] = name
        data[code]["count"] += 1
        data[code]["sum"] += amount

    result = []
    for code, val in data.items():
        result.append({
            "store_code": code,
            "store_name": val["name"],
            "count": val["count"],
            "sum": val["sum"],
        })

    return sorted(result, key=lambda x: -x["count"])


def avg_age_minutes(cards):
    total = 0
    count = 0

    for card in cards:
        age_minutes = card.get("age_minutes")
        if age_minutes is None:
            continue
        total += age_minutes
        count += 1

    if count == 0:
        return 0

    return int(total / count)


def humanize_minutes(total_minutes):
    total_minutes = int(total_minutes or 0)

    if total_minutes < 60:
        return f"{total_minutes} daqiqa"

    if total_minutes < 1440:
        hours = total_minutes // 60
        minutes = total_minutes % 60
        if minutes == 0:
            return f"{hours} soat"
        return f"{hours} soat {minutes} daqiqa"

    days = total_minutes // 1440
    hours = (total_minutes % 1440) // 60

    if hours == 0:
        return f"{days} kun"

    return f"{days} kun {hours} soat"
