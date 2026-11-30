from core.currency import amount_expr, convert, display, default_currency
from datetime import timedelta
from decimal import Decimal, ROUND_HALF_UP

from django.db.models import Avg, Count, Max, Sum, Q
from django.db.models.functions import Coalesce
from django.utils import timezone

from customers.models import Customer
from orders.models import Order, OrderItem
from products.models import Product


LOST_CUSTOMER_DAYS = 20


def _safe_decimal_2(value):
    if value is None:
        return Decimal("0.00")
    if not isinstance(value, Decimal):
        value = Decimal(str(value))
    return value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)



def _money_display(value):
    return display(value or 0)

def _format_money(value):
    return display(value or 0)


def _delta_payload(current, baseline):
    current = Decimal(str(current or 0))
    baseline = Decimal(str(baseline or 0))

    if baseline == 0:
        if current > 0:
            pct = Decimal("100.00")
        else:
            pct = Decimal("0.00")
    else:
        pct = ((current - baseline) / baseline) * Decimal("100")

    pct = _safe_decimal_2(pct)

    if pct > 0:
        direction = "up"
        icon = "↑"
    elif pct < 0:
        direction = "down"
        icon = "↓"
    else:
        direction = "flat"
        icon = "•"

    return {
        "percent": pct,
        "direction": direction,
        "icon": icon,
        "label": f"{icon} {abs(pct)}%",
    }


def _parse_date_range(date_from=None, date_to=None):
    now = timezone.localtime()

    if date_from:
        start = timezone.datetime.fromisoformat(date_from)
        start = timezone.make_aware(start) if timezone.is_naive(start) else start
        start = start.replace(hour=0, minute=0, second=0, microsecond=0)
    else:
        start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)

    if date_to:
        end = timezone.datetime.fromisoformat(date_to)
        end = timezone.make_aware(end) if timezone.is_naive(end) else end
        end = end.replace(hour=23, minute=59, second=59, microsecond=999999)
    else:
        end = now

    return start, end


def _today_range():
    now = timezone.localtime()
    start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    end = start + timedelta(days=1)
    return start, end


def _month_range():
    now = timezone.localtime()
    start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    if start.month == 12:
        end = start.replace(year=start.year + 1, month=1)
    else:
        end = start.replace(month=start.month + 1)
    return start, end


def _previous_7_days_range():
    today_start, _ = _today_range()
    end = today_start
    start = end - timedelta(days=7)
    return start, end


def _apply_order_filters(qs, date_from=None, date_to=None, store_code=None):
    start, end = _parse_date_range(date_from, date_to)
    qs = qs.filter(created_at__gte=start, created_at__lte=end)

    if store_code:
        qs = qs.filter(
            Q(customer__store_code=str(store_code)) |
            Q(items__store_code=str(store_code))
        ).distinct()

    return qs


def _apply_orderitem_filters(qs, date_from=None, date_to=None, store_code=None):
    start, end = _parse_date_range(date_from, date_to)
    qs = qs.filter(created_at__gte=start, created_at__lte=end)

    if store_code:
        qs = qs.filter(store_code=str(store_code))

    return qs


def get_store_choices():
    return list(
        OrderItem.objects.exclude(store_code__isnull=True)
        .exclude(store_code="")
        .values("store_code", "store_name")
        .annotate(cnt=Count("id"))
        .order_by("store_name", "store_code")
    )


def get_overview_data(date_from=None, date_to=None, store_code=None):
    today_start, today_end = _today_range()
    month_start, month_end = _month_range()
    prev7_start, prev7_end = _previous_7_days_range()

    today_orders_qs = Order.objects.filter(created_at__gte=today_start, created_at__lt=today_end)
    month_orders_qs = Order.objects.filter(created_at__gte=month_start, created_at__lt=month_end)
    prev7_orders_qs = Order.objects.filter(created_at__gte=prev7_start, created_at__lt=prev7_end)

    if store_code:
        today_orders_qs = today_orders_qs.filter(customer__store_code=str(store_code))
        month_orders_qs = month_orders_qs.filter(customer__store_code=str(store_code))
        prev7_orders_qs = prev7_orders_qs.filter(customer__store_code=str(store_code))

    filtered_orders = _apply_order_filters(Order.objects.all(), date_from, date_to, store_code)

    today_orders = today_orders_qs.count()
    today_revenue = _safe_decimal_2(
        today_orders_qs.aggregate(total=Coalesce(Sum(amount_expr('total_amount','currency')), Decimal("0.00")))["total"]
    )
    # Filtrlangan davr statistikasi
    month_orders = filtered_orders.count()
    month_revenue = _safe_decimal_2(
        filtered_orders.aggregate(total=Coalesce(Sum(amount_expr('total_amount','currency')), Decimal("0.00")))["total"]
    )
    avg_check = (
        _safe_decimal_2(month_revenue / month_orders)
        if month_orders
        else Decimal("0.00")
    )
    cancelled_orders = filtered_orders.filter(status__iexact="cancelled").count()

    prev7_orders_total = prev7_orders_qs.count()
    prev7_revenue_total = _safe_decimal_2(
        prev7_orders_qs.aggregate(total=Coalesce(Sum(amount_expr('total_amount','currency')), Decimal("0.00")))["total"]
    )
    prev7_avg_check = _safe_decimal_2(
        prev7_orders_qs.aggregate(avg=Coalesce(Avg(amount_expr('total_amount','currency')), Decimal("0.00")))["avg"]
    )

    prev7_orders_daily_avg = _safe_decimal_2(Decimal(prev7_orders_total) / Decimal("7"))
    prev7_revenue_daily_avg = _safe_decimal_2(prev7_revenue_total / Decimal("7"))

    return {
        "today_orders": today_orders,
        "today_orders_display": str(today_orders),
        "today_orders_delta": _delta_payload(today_orders, prev7_orders_daily_avg),

        "today_revenue": today_revenue,
        "today_revenue_display": _format_money(today_revenue),
        "today_revenue_delta": _delta_payload(today_revenue, prev7_revenue_daily_avg),

        "month_orders": month_orders,
        "month_orders_display": str(month_orders),
        "month_revenue": month_revenue,
        "month_revenue_display": _format_money(month_revenue),

        "avg_check": avg_check,
        "avg_check_display": _format_money(avg_check),
        "avg_check_delta": _delta_payload(avg_check, prev7_avg_check),

        "cancelled_orders": cancelled_orders,
        "cancelled_orders_display": str(cancelled_orders),
    }


def get_statuses_data(date_from=None, date_to=None, store_code=None):
    qs = _apply_order_filters(Order.objects.all(), date_from, date_to, store_code)
    return list(
        qs.values("status")
        .annotate(count=Count("id"))
        .order_by("-count", "status")
    )


def get_top_customers_full(date_from=None, date_to=None, store_code=None):
    top_orders = _apply_order_filters(Order.objects.all(), date_from, date_to, store_code)

    rows = list(
        top_orders.values(
            "customer__id",
            "customer__full_name",
            "customer__sap_id",
            "customer__store_name",
            "customer__store_code",
        )
        .annotate(
            orders_count=Count("id"),
            total_spent=Coalesce(Sum(amount_expr('total_amount','currency')), Decimal("0.00")),
            last_order_date=Max("created_at"),
        )
        .order_by("-total_spent", "-orders_count")
    )

    for row in rows:
        orders_count = row.get("orders_count") or 0
        total_spent = row.get("total_spent") or Decimal("0.00")
        row["avg_check"] = _safe_decimal_2(total_spent / orders_count) if orders_count else Decimal("0.00")
        row["last_order_date_str"] = timezone.localtime(row["last_order_date"]).strftime("%Y-%m-%d %H:%M") if row.get("last_order_date") else "-"

    return rows


def get_lost_customers_full(store_code=None, lost_days=LOST_CUSTOMER_DAYS):
    now = timezone.localtime()
    cutoff = now - timedelta(days=lost_days)

    qs = Customer.objects.filter(status__iexact="approved", is_active=True)
    if store_code:
        qs = qs.filter(store_code=str(store_code))

    rows = list(
        qs.annotate(
            last_order_date=Max("orders__created_at"),
            orders_count=Count("orders", distinct=True),
            total_spent=Coalesce(Sum(amount_expr('orders__total_amount','orders__currency')), Decimal("0.00")),
        ).values(
            "id",
            "full_name",
            "sap_id",
            "store_name",
            "store_code",
            "phone",
            "last_order_date",
            "orders_count",
            "total_spent",
        )
    )

    filtered = []
    for row in rows:
        last_order = row.get("last_order_date")
        if not last_order:
            continue
        inactive_days = (now.date() - timezone.localtime(last_order).date()).days
        if last_order < cutoff:
            row["inactive_days"] = inactive_days
            row["last_order_date_str"] = timezone.localtime(last_order).strftime("%Y-%m-%d %H:%M")
            filtered.append(row)

    filtered.sort(key=lambda x: x["inactive_days"], reverse=True)
    return filtered


def get_customer_segments(date_from=None, date_to=None, store_code=None):
    today_start, today_end = _today_range()

    new_customers_qs = Customer.objects.filter(created_at__gte=today_start, created_at__lt=today_end)
    if store_code:
        new_customers_qs = new_customers_qs.filter(store_code=str(store_code))

    active_customers_qs = Customer.objects.filter(status__iexact="approved", is_active=True)
    if store_code:
        active_customers_qs = active_customers_qs.filter(store_code=str(store_code))

    repeat_rows = list(
        _apply_order_filters(Order.objects.all(), date_from, date_to, store_code)
        .values("customer_id")
        .annotate(order_count=Count("id"))
        .filter(order_count__gte=2)
    )

    lost_rows = get_lost_customers_full(store_code)

    # vaqtinchalik
    daily_active_customers = today_start and Order.objects.filter(
        created_at__gte=today_start,
        created_at__lt=today_end
    )
    if store_code:
        daily_active_customers = daily_active_customers.filter(customer__store_code=str(store_code))
    daily_active_customers_count = daily_active_customers.values("customer_id").distinct().count()

    return {
        "new_customers": new_customers_qs.count(),
        "repeat_customers": len(repeat_rows),
        "lost_customers": len(lost_rows),
        "active_customers": active_customers_qs.count(),
        "daily_active_customers": daily_active_customers_count,
        "live_customers": active_customers_qs.count(),  # vaqtinchalik placeholder
        "today_open_count": daily_active_customers_count,  # vaqtinchalik placeholder
    }


def get_customers_data(date_from=None, date_to=None, store_code=None):
    return {
        "segments": get_customer_segments(date_from, date_to, store_code),
        "top_customers": get_top_customers_full(date_from, date_to, store_code)[:10],
        "lost_customers": get_lost_customers_full(store_code)[:10],
    }


def get_all_top_customers(date_from=None, date_to=None, store_code=None):
    return get_top_customers_full(date_from, date_to, store_code)


def get_all_lost_customers(store_code=None):
    return get_lost_customers_full(store_code)


def get_stores_data(date_from=None, date_to=None, store_code=None):
    qs = _apply_orderitem_filters(OrderItem.objects.all(), date_from, date_to, store_code).exclude(store_code="11")

    rows = list(
        qs.values("store_code", "store_name")
        .annotate(
            qty=Coalesce(Sum("quantity"), 0),
            revenue=Coalesce(Sum(amount_expr('line_total','order__currency')), Decimal("0.00")),
            order_lines=Count("order_id", distinct=True),
        )
        .order_by("-revenue", "-qty")
    )

    for row in rows:
        row["revenue_display"] = _money_display(row.get("revenue"))

    return rows


def get_store_avg_check(date_from=None, date_to=None, store_code=None):
    qs = _apply_orderitem_filters(OrderItem.objects.all(), date_from, date_to, store_code).exclude(store_code="11")

    rows = list(
        qs.values("store_code", "store_name")
        .annotate(
            revenue=Coalesce(Sum(amount_expr('line_total','order__currency')), Decimal("0.00")),
            orders=Count("order_id", distinct=True),
        )
        .order_by("-revenue")
    )

    for row in rows:
        orders = row.get("orders") or 0
        revenue = row.get("revenue") or Decimal("0.00")
        row["revenue_display"] = _money_display(revenue)
        row["avg_check"] = _safe_decimal_2(revenue / orders) if orders else Decimal("0.00")

    rows.sort(key=lambda x: x["avg_check"], reverse=True)
    return rows


def get_store_performance_data(date_from=None, date_to=None, store_code=None):
    rows = get_store_avg_check(date_from, date_to, store_code)
    total_revenue = sum((row.get("revenue") or Decimal("0.00")) for row in rows) or Decimal("0.00")

    for row in rows:
        revenue = row.get("revenue") or Decimal("0.00")
        row["revenue_share"] = _safe_decimal_2((revenue / total_revenue) * Decimal("100")) if total_revenue else Decimal("0.00")

    best_store = max(rows, key=lambda x: x.get("revenue") or Decimal("0.00")) if rows else None
    worst_store = min(rows, key=lambda x: x.get("revenue") or Decimal("0.00")) if rows else None

    return {
        "best_store": best_store,
        "worst_store": worst_store,
        "stores": rows,
    }


def get_products_data(date_from=None, date_to=None, store_code=None):
    qs = _apply_orderitem_filters(OrderItem.objects.all(), date_from, date_to, store_code).exclude(store_code="11")

    sold_rows = (
        qs.values("product_sap_id", "product_name")
        .annotate(
            qty=Coalesce(Sum("quantity"), 0),
            revenue=Coalesce(Sum(amount_expr('line_total','order__currency')), Decimal("0.00")),
            order_lines=Count("order_id", distinct=True),
        )
    )

    top_sold = list(sold_rows.order_by("-qty", "-revenue")[:10])
    least_sold = list(sold_rows.filter(qty__lte=2).order_by("qty", "revenue")[:10])

    for row in top_sold + least_sold:
        row["revenue_display"] = _money_display(row.get("revenue"))

    return {
        "top_sold": top_sold,
        "least_sold": least_sold,
    }



def get_categories_data(date_from=None, date_to=None, store_code=None):
    qs = (
        _apply_orderitem_filters(
            OrderItem.objects.all(),
            date_from,
            date_to,
            store_code,
        )
        .exclude(store_code="11")
    )

    sap_map = {
        p.sap_id: p.category.name if p.category else "Kategoriyasiz"
        for p in Product.objects.select_related("category").only("sap_id", "category__name")
    }

    categories = {}

    for row in qs.values("product_sap_id", "quantity", "line_total", "order__currency"):
        category_name = sap_map.get(row["product_sap_id"], "Kategoriyasiz")

        if category_name not in categories:
            categories[category_name] = {
                "category_name": category_name,
                "qty": 0,
                "revenue": Decimal("0.00"),
            }

        categories[category_name]["qty"] += row["quantity"] or 0
        categories[category_name]["revenue"] += convert(row["line_total"] or 0,row["order__currency"])

    result = sorted(categories.values(), key=lambda x: x["revenue"], reverse=True)

    for row in result:
        row["revenue_display"] = _money_display(row.get("revenue"))

    return result


def get_daily_stats(date_from=None, date_to=None, store_code=None):
    qs = _apply_order_filters(Order.objects.all(), date_from, date_to, store_code)

    rows = (
        qs.extra(select={"day": "date(created_at)"})
        .values("day")
        .annotate(
            orders=Count("id"),
            revenue=Coalesce(Sum(amount_expr('total_amount','currency')), Decimal("0.00")),
        )
        .order_by("day")
    )

    result = list(rows)
    for row in result:
        row["revenue_display"] = _money_display(row.get("revenue"))
    return result


def get_action_insights(date_from=None, date_to=None, store_code=None):
    customers = get_customers_data(date_from, date_to, store_code)
    products = get_products_data(date_from, date_to, store_code)
    overview = get_overview_data(date_from, date_to, store_code)
    store_perf = get_store_performance_data(date_from, date_to, store_code)

    insights = []

    lost_count = customers["segments"]["lost_customers"]
    if lost_count:
        insights.append({
            "title": "Yo‘qolgan mijozlar",
            "text": f"{lost_count} ta mijoz {LOST_CUSTOMER_DAYS} kundan beri buyurtma bermagan.",
            "level": "warning",
        })

    if products["least_sold"]:
        p = products["least_sold"][0]
        insights.append({
            "title": "Sust ketayotgan mahsulot",
            "text": f"{p['product_name']} mahsuloti sust ketmoqda.",
            "level": "danger",
        })

    if store_perf["worst_store"]:
        s = store_perf["worst_store"]
        insights.append({
            "title": "Eng sust do‘kon",
            "text": f"{s['store_name']} do‘konida tushum past.",
            "level": "warning",
        })

    if overview["cancelled_orders"] > 0:
        insights.append({
            "title": "Bekor qilingan buyurtmalar",
            "text": f"{overview['cancelled_orders']} ta bekor qilingan buyurtma bor.",
            "level": "danger",
        })

    if not insights:
        insights.append({
            "title": "Holat yaxshi",
            "text": "Hozircha keskin muammo ko‘rinmayapti.",
            "level": "success",
        })

    return insights
