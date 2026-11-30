"""Mobicom admin dashboard: business KPIs, daily trends, order status mix, top lists.

Read-only. Amounts are summed only in the base currency (orders before the
USD cutover are in UZS and are counted, but not added to money totals).
"""
from datetime import datetime, time, timedelta
from decimal import Decimal

from django.contrib import admin
from django.core.exceptions import PermissionDenied
from django.db.models import Count, Q, Sum
from django.db.models.functions import TruncDate
from django.template.response import TemplateResponse
from django.urls import NoReverseMatch, path, reverse
from django.utils import timezone

from core.currency import default_currency
from customers.models import Customer
from orders.models import Order, OrderItem

PERIODS = {"today": ("Bugun", 1), "7": ("7 kun", 7), "30": ("30 kun", 30)}
OPEN_STATUSES = [Order.STATUS_NEW, Order.STATUS_CONFIRMED, Order.STATUS_PROCESSING, Order.STATUS_SHIPPED]
# Fixed display order + validated categorical colors (dataviz validator passes; red/green pair is in the
# 6-8 CVD band, so every use carries a text label and the donut has gaps + a legend).
STATUS_ORDER = [Order.STATUS_NEW, Order.STATUS_CONFIRMED, Order.STATUS_PROCESSING,
                Order.STATUS_SHIPPED, Order.STATUS_CANCELLED, Order.STATUS_COMPLETED]
STATUS_COLORS = dict(zip(STATUS_ORDER, ["#2a78d6", "#70e000", "#e87ba4", "#eda100", "#e34948", "#008300"]))
STATUS_LABELS = dict(Order.STATUS_CHOICES)
STATUS_TEXT = {Order.STATUS_CONFIRMED: "#3d7a00"}  # darker text for the bright green fill
MONTHS = ["yanvar", "fevral", "mart", "aprel", "may", "iyun", "iyul", "avgust", "sentabr", "oktabr", "noyabr", "dekabr"]
WEEKDAYS = ["Dushanba", "Seshanba", "Chorshanba", "Payshanba", "Juma", "Shanba", "Yakshanba"]
TREND_DAYS = 30


def _url(name, *args, query=""):
    try:
        return reverse(name, args=args) + (f"?{query}" if query else "")
    except NoReverseMatch:
        return ""


def _delta(cur, prev):
    if not prev:
        return None
    return round((float(cur) - float(prev)) / float(prev) * 100, 1)


def _window(days):
    tz = timezone.get_current_timezone()
    start_day = timezone.localdate() - timedelta(days=days - 1)
    start = timezone.make_aware(datetime.combine(start_day, time.min), tz)
    return start, start + timedelta(days=days)


def _order_stats(start, end, currency):
    agg = (Order.objects.filter(created_at__gte=start, created_at__lt=end)
           .exclude(status=Order.STATUS_CANCELLED)
           .aggregate(count=Count("id"), revenue=Sum("total_amount", filter=Q(currency=currency)),
                      paid=Count("id", filter=Q(currency=currency)), buyers=Count("customer_id", distinct=True)))
    revenue = agg["revenue"] or Decimal("0")
    return agg["count"], revenue, (revenue / agg["paid"] if agg["paid"] else Decimal("0")), agg["buyers"]


def _session_model():
    try:
        from tracking.models import MiniAppSession
        return MiniAppSession
    except Exception:  # tracking app missing on some installs
        return None


def _active_users(start, end):
    model = _session_model()
    if model is None:
        return None
    return (model.objects.filter(started_at__gte=start, started_at__lt=end)
            .exclude(telegram_id__isnull=True).values("telegram_id").distinct().count())


def _daily(qs, field, **annotations):
    rows = qs.annotate(day=TruncDate(field)).values("day").annotate(**annotations)
    return {r["day"]: r for r in rows}


def _greeting(now):
    h = now.hour
    return "Xayrli tong" if 5 <= h < 12 else "Xayrli kun" if 12 <= h < 18 else "Xayrli kech"


def dashboard(request):
    user = request.user
    if not (user.is_superuser or user.has_perm("orders.view_order")):
        raise PermissionDenied

    period = request.GET.get("period", "7")
    if period not in PERIODS:
        period = "7"
    label, days = PERIODS[period]
    currency = default_currency()
    start, end = _window(days)
    prev_start, prev_end = start - timedelta(days=days), start
    now = timezone.localtime()

    orders, revenue, avg, buyers = _order_stats(start, end, currency)
    p_orders, p_revenue, p_avg, _ = _order_stats(prev_start, prev_end, currency)
    new_customers = Customer.objects.filter(created_at__gte=start, created_at__lt=end).count()
    p_new_customers = Customer.objects.filter(created_at__gte=prev_start, created_at__lt=prev_end).count()
    users, p_users = _active_users(start, end), _active_users(prev_start, prev_end)
    conversion = round(buyers / users * 100, 1) if users else None

    # --- 30-day daily series: trend chart + KPI sparklines -----------------------
    t_start, t_end = _window(TREND_DAYS)
    order_days = _daily(Order.objects.filter(created_at__gte=t_start, created_at__lt=t_end)
                        .exclude(status=Order.STATUS_CANCELLED), "created_at",
                        count=Count("id"), revenue=Sum("total_amount", filter=Q(currency=currency)))
    customer_days = _daily(Customer.objects.filter(created_at__gte=t_start, created_at__lt=t_end), "created_at", n=Count("id"))
    model = _session_model()
    user_days = _daily(model.objects.filter(started_at__gte=t_start, started_at__lt=t_end)
                       .exclude(telegram_id__isnull=True), "started_at",
                       n=Count("telegram_id", distinct=True)) if model else {}
    first = timezone.localdate(t_start)
    series = []
    for i in range(TREND_DAYS):
        d = first + timedelta(days=i)
        o = order_days.get(d, {})
        rev = float(o.get("revenue") or 0)
        cnt = o.get("count", 0)
        series.append({"d": d.isoformat(), "label": f"{d.day} {MONTHS[d.month - 1][:3]}",
                       "orders": cnt, "revenue": round(rev, 2), "avg": round(rev / cnt, 2) if cnt and rev else 0,
                       "customers": customer_days.get(d, {}).get("n", 0), "users": user_days.get(d, {}).get("n", 0),
                       "in": d >= timezone.localdate(start)})
    spark = lambda key: [s[key] for s in series[-14:]]

    kpis = [
        {"key": "revenue", "label": "Savdo summasi", "value": float(revenue), "decimals": 2, "suffix": currency,
         "delta": _delta(revenue, p_revenue), "hint": f"{orders} ta buyurtmadan", "icon": "payments",
         "spark": spark("revenue"), "url": _url("admin:orders_order_changelist"), "hero": True},
        {"key": "orders", "label": "Buyurtmalar", "value": orders, "decimals": 0, "suffix": "",
         "delta": _delta(orders, p_orders), "hint": "bekor qilinganlarsiz", "icon": "shopping_bag",
         "spark": spark("orders"), "url": _url("admin:orders_order_changelist"), "tone": "blue"},
        {"key": "avg", "label": "O‘rtacha chek", "value": float(avg), "decimals": 2, "suffix": currency,
         "delta": _delta(avg, p_avg), "hint": "bitta buyurtma", "icon": "receipt_long",
         "spark": spark("avg"), "url": "", "tone": "violet"},
        {"key": "customers", "label": "Yangi mijozlar", "value": new_customers, "decimals": 0, "suffix": "",
         "delta": _delta(new_customers, p_new_customers), "hint": "ro‘yxatdan o‘tgan", "icon": "person_add",
         "spark": spark("customers"), "url": _url("admin:customers_customer_changelist"), "tone": "green"},
    ]
    if users is not None:
        kpis.append({"key": "users", "label": "Faol mijozlar", "value": users, "decimals": 0, "suffix": "",
                     "delta": _delta(users, p_users),
                     "hint": f"{buyers} xarid · {conversion}%" if conversion is not None else "Mini App",
                     "icon": "group", "spark": spark("users"), "url": _url("admin:tracking_miniapp_analytics"), "tone": "amber"})

    # --- status mix for the period (donut) --------------------------------------
    status_counts = dict(Order.objects.filter(created_at__gte=start, created_at__lt=end)
                         .values_list("status").annotate(c=Count("id")).values_list("status", "c"))
    status_total = sum(status_counts.values())
    status_mix = [{"status": s, "label": STATUS_LABELS[s], "count": status_counts.get(s, 0), "color": STATUS_COLORS[s],
                   "pct": round(status_counts.get(s, 0) / status_total * 100, 1) if status_total else 0,
                   "url": _url("admin:orders_order_changelist", query=f"status__exact={s}")} for s in STATUS_ORDER]

    # --- open work ----------------------------------------------------------------
    open_counts = dict(Order.objects.filter(status__in=OPEN_STATUSES, archived_at__isnull=True)
                       .values_list("status").annotate(c=Count("id")).values_list("status", "c"))
    attention = [{"label": STATUS_LABELS[s], "status": s, "count": open_counts.get(s, 0), "color": STATUS_COLORS[s],
                  "url": _url("admin:orders_order_changelist", query=f"status__exact={s}")} for s in OPEN_STATUSES]
    stale_new = Order.objects.filter(status=Order.STATUS_NEW, archived_at__isnull=True,
                                     created_at__lt=timezone.now() - timedelta(hours=2)).count()
    pending_regs = None
    try:
        from registrations.models import PendingRegistration
        pending_regs = PendingRegistration.objects.filter(status="pending").count()
    except Exception:
        pass

    # --- top lists ------------------------------------------------------------------
    items = (OrderItem.objects.filter(order__created_at__gte=start, order__created_at__lt=end, order__currency=currency)
             .exclude(order__status=Order.STATUS_CANCELLED))
    top_products = list(items.values("product_sap_id", "product_name")
                        .annotate(qty=Sum("quantity"), total=Sum("line_total")).order_by("-total")[:6])
    try:
        from products.models import Product
        images = {p.sap_id: p for p in Product.objects.filter(sap_id__in=[r["product_sap_id"] for r in top_products])}
    except Exception:
        images = {}
    for r in top_products:
        p = images.get(r["product_sap_id"])
        img = ""
        if p is not None:
            if getattr(p, "image", None):
                try:
                    img = p.image.url
                except ValueError:
                    img = ""
            img = img or getattr(p, "image_url", "") or ""
        r["image"] = img
    top_stores = list(Order.objects.filter(created_at__gte=start, created_at__lt=end, currency=currency)
                      .exclude(status=Order.STATUS_CANCELLED)
                      .values("customer__store_name", "customer__region")
                      .annotate(orders=Count("id"), total=Sum("total_amount")).order_by("-total")[:6])
    for rows in (top_products, top_stores):
        top = float(rows[0]["total"]) if rows and rows[0]["total"] else 0
        for r in rows:
            r["share"] = round(float(r["total"] or 0) / top * 100, 1) if top else 0

    recent = []
    for o in Order.objects.select_related("customer").order_by("-created_at")[:8]:
        name = getattr(o.customer, "store_name", "") or getattr(o.customer, "full_name", "") or "—"
        recent.append({"number": o.order_number, "customer": name, "initials": "".join(w[0] for w in name.split()[:2]).upper(),
                       "status": o.status, "status_label": STATUS_LABELS.get(o.status, o.status),
                       "color": STATUS_COLORS.get(o.status, "#738092"), "text": STATUS_TEXT.get(o.status, ""), "amount": o.total_amount, "currency": o.currency,
                       "created": timezone.localtime(o.created_at), "url": _url("admin:orders_order_change", o.pk)})

    first_name = user.first_name or user.get_username()
    context = {
        **admin.site.each_context(request),
        "title": "Dashboard",
        "greeting": f"{_greeting(now)}, {first_name}",
        "today_text": f"{WEEKDAYS[now.weekday()]}, {now.day} {MONTHS[now.month - 1]} {now.year}",
        "period": period, "period_label": label,
        "periods": [{"key": k, "label": v[0]} for k, v in PERIODS.items()],
        "range_text": f"{timezone.localdate(start):%d.%m} – {timezone.localdate(end - timedelta(seconds=1)):%d.%m.%Y}",
        "currency": currency,
        "kpis": kpis,
        "series": series,
        "trend_total": sum(s["orders"] for s in series),
        "trend_revenue": round(sum(s["revenue"] for s in series), 2),
        "status_mix": status_mix, "status_total": status_total,
        "attention": attention, "stale_new": stale_new,
        "pending_regs": pending_regs,
        "pending_regs_url": _url("admin:registrations_pendingregistration_changelist", query="status__exact=pending"),
        "top_products": top_products, "top_stores": top_stores,
        "recent": recent,
        "orders_url": _url("admin:orders_order_changelist"),
        "kanban_url": "/admin/orders/order/kanban/",
        "generated_at": now,
    }
    return TemplateResponse(request, "admin/mobi_dashboard.html", context)


urlpatterns = [path("", admin.site.admin_view(dashboard), name="mobi_dashboard")]
