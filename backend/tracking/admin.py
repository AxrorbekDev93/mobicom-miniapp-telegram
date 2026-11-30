from datetime import datetime, time, timedelta
import json

from django.contrib import admin
from django.db import models
from django.db.models import Avg, Count, Sum, Max, Min, Exists, OuterRef
from django.db.models.functions import TruncDate
from django.shortcuts import render
from django.core.exceptions import PermissionDenied
from orders.models import Order
from .order_metrics import order_summary, linked_orders
from django.urls import path
from django.utils import timezone

from products.models import Product
from .models import MiniAppEvent, MiniAppSession
from customers.models import Customer



def _duration_text_from_session_obj(ses):
    try:
        sec = int(getattr(ses, "duration_seconds", 0) or 0)
        if sec <= 0 and getattr(ses, "started_at", None) and getattr(ses, "last_seen_at", None):
            sec = int((ses.last_seen_at - ses.started_at).total_seconds())
        minute = sec // 60
        rest = sec % 60
        if minute > 0 and rest > 0:
            return f"{minute} daq {rest} son"
        if minute > 0:
            return f"{minute} daq"
        return f"{rest} son"
    except Exception:
        return "0 son"


def _sec_to_text(seconds):
    seconds = int(seconds or 0)
    minutes = seconds // 60
    sec = seconds % 60
    if minutes:
        return f"{minutes} daq {sec} son"
    return f"{sec} son"


def _product_rows(events_qs, limit=30):
    raw = (
        events_qs.exclude(product_sap_id="")
        .values("product_sap_id")
        .annotate(
            events_count=Count("id"),
            unique_customers=Count("customer_id", distinct=True),
            unique_sessions=Count("session_id", distinct=True),
        )
        .order_by("-events_count")[:limit]
    )

    sap_ids = [r["product_sap_id"] for r in raw]
    products_map = {
        p.sap_id: p
        for p in Product.objects.select_related("category").filter(sap_id__in=sap_ids)
    }

    rows = []
    for r in raw:
        product = products_map.get(r["product_sap_id"])
        image = ""
        if product:
            if product.image:
                image = product.image.url
            elif product.image_url:
                image = product.image_url

        rows.append({
            "sap_id": r["product_sap_id"],
            "name": product.name if product else "-",
            "category": product.category.name if product and product.category else "-",
            "image": image,
            "events_count": r["events_count"],
            "unique_customers": r["unique_customers"],
            "unique_sessions": r["unique_sessions"],
        })
    return rows


@admin.register(MiniAppSession)
class MiniAppSessionAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "customer",
        "telegram_id",
        "session_id",
        "started_at",
        "last_seen_at",
        "duration_seconds",
        "events_count",
        "product_views_count",
        "add_to_cart_count",

    )
    list_filter = ("started_at", "last_seen_at")
    search_fields = (
        "session_id",
        "telegram_id",
        "customer__full_name",
        "customer__sap_id",
        "customer__store_name",
        "first_order_number",
    )
    change_list_template = "admin/tracking/miniappsession_changelist.html"

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def get_urls(self):
        from .p1_views import page_view, api_view
        urls = super().get_urls()
        from .admin_integration import legacy_redirect
        from .assistant_admin import assistant_report
        routes = [path("analytics/ai-assistant/", self.admin_site.admin_view(assistant_report), name="tracking_ai_assistant"), path("analytics/", self.admin_site.admin_view(page_view), name="tracking_miniapp_analytics")]
        # Compatibility URL names point into the same existing section.
        routes += [path("analytics/", self.admin_site.admin_view(page_view), name="tracking_analytics2")]
        for prefix, suffix in [("analytics/", ""), ("analytics-v2/", "_compat")]:
            routes += [
                path(prefix+"api/customers/<int:customer_id>/", self.admin_site.admin_view(lambda request,customer_id: api_view(request,"customers",customer_id)), name="tracking_analytics2_customer_api"+suffix),
                path(prefix+"api/<str:tab>/", self.admin_site.admin_view(api_view), name="tracking_analytics2_api"+suffix),
                path(prefix+"customers/<int:customer_id>/", self.admin_site.admin_view(lambda request,customer_id: page_view(request,"customers",customer_id)), name="tracking_analytics2_customer"+suffix),
            ]
        for route, mode, name in [
            ("analytics-legacy/", "summary", "tracking_analytics_legacy"),
            ("analytics/sessions/", "sessions", "tracking_miniapp_sessions_report"),
            ("analytics/active-customers/", "customers", "tracking_miniapp_active_customers_report"),
            ("analytics/cart-products/", "cart", "tracking_miniapp_cart_products_report"),
            ("analytics/viewed-products/", "viewed", "tracking_miniapp_viewed_products_report"),
        ]:
            routes.append(path(route, self.admin_site.admin_view(lambda request, mode=mode: legacy_redirect(request, mode)), name=name))
        routes += [
            path("analytics-v2/", self.admin_site.admin_view(legacy_redirect), name="tracking_analytics2_old"),
            path("analytics-v2/<str:tab>/", self.admin_site.admin_view(legacy_redirect), name="tracking_analytics2_tab_compat"),
            path("analytics/<str:tab>/", self.admin_site.admin_view(page_view), name="tracking_analytics2_tab"),
        ]
        return routes + urls

    def analytics_view(self, request, embedded=False):
        if not self.has_view_permission(request) or not request.user.has_perm("customers.view_customer"):
            raise PermissionDenied
        today = timezone.localdate()

        quick = request.GET.get("quick", "")
        if quick == "7d":
            date_from = today - timedelta(days=6)
            date_to = today
        elif quick == "30d":
            date_from = today - timedelta(days=29)
            date_to = today
        else:
            date_from_raw = request.GET.get("from") or today.isoformat()
            date_to_raw = request.GET.get("to") or today.isoformat()
            try:
                date_from = datetime.strptime(date_from_raw, "%Y-%m-%d").date()
            except ValueError:
                date_from = today
            try:
                date_to = datetime.strptime(date_to_raw, "%Y-%m-%d").date()
            except ValueError:
                date_to = today

        if date_to < date_from or (date_to-date_from).days > 365:
            from django.http import HttpResponseBadRequest
            return HttpResponseBadRequest("Sana oralig‘i 1–366 kun bo‘lishi kerak.")
        start_dt = timezone.make_aware(datetime.combine(date_from, time.min))
        end_dt = timezone.make_aware(datetime.combine(date_to, time.max))

        schema = request.GET.get("diagnostic_schema", "2")
        if schema not in ("1", "2"):
            from django.http import HttpResponseBadRequest
            return HttpResponseBadRequest("Noto‘g‘ri diagnostika versiyasi.")
        schema = int(schema)
        # V1 history is available as explicitly unverified diagnostics, never P1 KPI.
        sessions = MiniAppSession.objects.filter(started_at__gte=start_dt, started_at__lte=end_dt).filter(Exists(MiniAppEvent.objects.filter(
                miniapp_session_id=OuterRef("pk"), schema_version=schema)))
        if schema == 2:
            sessions = sessions.filter(session_id__startswith="a2:")
        events = MiniAppEvent.objects.filter(created_at__gte=start_dt, created_at__lte=end_dt, schema_version=schema)

        product_view_events = events.filter(event_type=MiniAppEvent.EVENT_PRODUCT_VIEW)
        add_to_cart_events = events.filter(event_type=MiniAppEvent.EVENT_ADD_TO_CART)
        # Client order_created rows never determine sales totals.
        real_orders = Order.objects.filter(created_at__gte=start_dt, created_at__lte=end_dt)
        sales = order_summary(real_orders)
        miniapp_sales = order_summary(linked_orders(real_orders))

        total_sessions = sessions.count()
        unique_customers = sessions.exclude(customer__isnull=True).values("customer_id").distinct().count()

        add_to_cart_sessions = sessions.filter(events__event_type=MiniAppEvent.EVENT_ADD_TO_CART,
            events__created_at__gte=start_dt, events__created_at__lte=end_dt, events__schema_version=schema).distinct().count()
        # Historical client conversion counters are untrusted. Use owned server links.
        ordered_sessions = sessions.filter(analyticsorderlink__order__in=real_orders.exclude(status=Order.STATUS_CANCELLED)).distinct().count()

        product_views_total = product_view_events.count()
        add_to_cart_total = add_to_cart_events.count()
        from .coverage import covers
        miniapp_covered = schema == 2 and covers("miniapp_orders", start_dt)
        tracking_covered = schema == 2 and covers("generic_v2", start_dt)
        orders_total = miniapp_sales["total"] if miniapp_covered else None

        avg_duration = int(sessions.aggregate(v=Avg("duration_seconds"))["v"] or 0)
        total_duration = int(sessions.aggregate(v=Sum("duration_seconds"))["v"] or 0)

        cart_rate = round((add_to_cart_sessions / total_sessions) * 100, 2) if total_sessions else 0
        order_rate = round((ordered_sessions / total_sessions) * 100, 2) if total_sessions else 0
        cart_to_order_rate = round((ordered_sessions / add_to_cart_sessions) * 100, 2) if add_to_cart_sessions else 0

        days_count = max(1, (date_to - date_from).days + 1)
        avg_sessions_per_day = round(total_sessions / days_count, 2) if days_count else 0
        avg_duration_minutes = round(avg_duration / 60, 1) if avg_duration else 0

        daily_labels = []
        cursor = date_from
        while cursor <= date_to:
            daily_labels.append(cursor.isoformat())
            cursor += timedelta(days=1)

        session_by_day = {
            str(r["day"]): r["c"]
            for r in sessions.annotate(day=TruncDate("started_at")).values("day").annotate(c=Count("id"))
        }

        view_by_day = {
            str(r["day"]): r["c"]
            for r in product_view_events.annotate(day=TruncDate("created_at")).values("day").annotate(c=Count("id"))
        }

        cart_by_day = {
            str(r["day"]): r["c"]
            for r in add_to_cart_events.annotate(day=TruncDate("created_at")).values("day").annotate(c=Count("id"))
        }

        order_by_day = {
            str(r["day"]): r["c"]
            for r in linked_orders(real_orders).annotate(day=TruncDate("created_at")).values("day").annotate(c=Count("id"))
        }

        chart_data = {
            "labels": daily_labels,
            "sessions": [session_by_day.get(d, 0) if tracking_covered else None for d in daily_labels],
            "views": [view_by_day.get(d, 0) if tracking_covered else None for d in daily_labels],
            "cart": [cart_by_day.get(d, 0) if tracking_covered else None for d in daily_labels],
            "orders": [order_by_day.get(d, 0) if miniapp_covered else None for d in daily_labels],
        }

        top_products_viewed = _product_rows(product_view_events, 10)
        top_products_cart = _product_rows(add_to_cart_events, 10)

        top_customers = (
            sessions.exclude(customer__isnull=True)
            .values("customer_id", "customer__full_name", "customer__sap_id", "telegram_id")
            .annotate(
                sessions_count=Count("id"),
                total_duration=Sum("duration_seconds"),
                product_views=Sum("product_views_count"),
                add_to_cart=Sum("add_to_cart_count"),
                
            )
            .order_by("-sessions_count", "-total_duration")[:10]
        )

        top_customers = list(top_customers)
        customer_orders = dict(linked_orders(real_orders).values("customer_id").annotate(n=Count("pk")).values_list("customer_id", "n"))
        customer_events = {(r["customer_id"], r["event_type"]): r["n"] for r in events.values("customer_id", "event_type").annotate(n=Count("pk"))}
        for row in top_customers:
            row["product_views"] = customer_events.get((row["customer_id"], "product_view"), 0)
            row["add_to_cart"] = customer_events.get((row["customer_id"], "add_to_cart"), 0)
            row["orders_count"] = customer_orders.get(row["customer_id"], 0) if miniapp_covered else None
            row["total_duration_text"] = _sec_to_text(row["total_duration"])
        recent_sessions = sessions.select_related("customer").annotate(
            server_orders=Count("analyticsorderlink", filter=~models.Q(analyticsorderlink__order__status="cancelled"), distinct=True)
        ).order_by("-last_seen_at")[:10]


        debt_page_raw = (
            events.filter(event_type__in=["debt_page_view", "debt_page_heartbeat", "debt_page_leave"])
            .exclude(telegram_id__isnull=True)
            .values("telegram_id")
            .annotate(
                sessions_count=Count("session_id", distinct=True),
                events_count=Count("id"),
                first_seen=Min("created_at"),
                last_seen=Max("created_at"),
            )
            .order_by("-events_count")[:20]
        )

        debt_tg_ids = []
        for x in debt_page_raw:
            tg = str(x.get("telegram_id") or "").strip()
            if tg.isdigit():
                debt_tg_ids.append(tg)

        debt_customers = {
            str(c.telegram_id): c
            for c in Customer.objects.filter(telegram_id__in=debt_tg_ids)
        }

        debt_page_rows = []
        for row in debt_page_raw:
            tg = str(row.get("telegram_id") or "").strip()
            if not tg.isdigit():
                continue

            customer = debt_customers.get(tg)
            debt_page_rows.append({
                "customer": customer,
                "telegram_id": tg,
                "sessions_count": row["sessions_count"],
                "events_count": row["events_count"],
                "first_seen": row["first_seen"],
                "last_seen": row["last_seen"],
            })


        try:
            recent_sessions = list(recent_sessions)
            for ses in recent_sessions:
                ses.duration_text = _duration_text_from_session_obj(ses)
        except Exception:
            pass

        context = {
            **self.admin_site.each_context(request),
            "title": "Mini App Analitika",
            "date_from": date_from.isoformat(),
            "date_to": date_to.isoformat(),

            "total_sessions": total_sessions if tracking_covered else None,
            "unique_customers": unique_customers if tracking_covered else None,
            "product_views_total": product_views_total if tracking_covered else None,
            "add_to_cart_total": add_to_cart_total if tracking_covered else None,
            "orders_total": orders_total,
            "sales": sales,
            "miniapp_sales": miniapp_sales,
            "miniapp_covered": miniapp_covered,
            "tracking_covered": tracking_covered,
            "conversion_available": False,  # P1 coverage/cohort contract not deployed yet.

            "add_to_cart_sessions": add_to_cart_sessions if tracking_covered else None,
            "ordered_sessions": ordered_sessions,
            "cart_rate": cart_rate if tracking_covered else None,
            "order_rate": order_rate,
            "cart_to_order_rate": cart_to_order_rate,

            "avg_duration": avg_duration,
            "avg_duration_text": _sec_to_text(avg_duration),
            "avg_duration_minutes": avg_duration_minutes if tracking_covered else None,
            "avg_sessions_per_day": avg_sessions_per_day if tracking_covered else None,
            "total_duration": total_duration,
            "total_duration_text": _sec_to_text(total_duration),
            "chart_data_json": json.dumps(chart_data),
            "diagnostic_schema": str(schema),
            "diagnostic_raw_counts": {"Sessiyalar": total_sessions, "Unikal mijozlar": unique_customers, "Ko‘rish eventlari": product_views_total, "Savat eventlari": add_to_cart_total},
            "diagnostic_chart": {"labels": daily_labels, "sessions": [session_by_day.get(d,0) for d in daily_labels], "views": [view_by_day.get(d,0) for d in daily_labels], "cart": [cart_by_day.get(d,0) for d in daily_labels], "orders": [None for d in daily_labels]},

            "top_products_viewed": top_products_viewed,
            "top_products_cart": top_products_cart,
            "top_customers": top_customers,
            "recent_sessions": recent_sessions,
            "debt_page_rows": debt_page_rows,
        }
        return context if embedded else render(request, "admin/tracking/miniapp_analytics.html", context)


    def _period(self, request):
        today = timezone.localdate()
        quick = request.GET.get("quick", "")
        if quick == "7d":
            date_from = today - timedelta(days=6)
            date_to = today
        elif quick == "30d":
            date_from = today - timedelta(days=29)
            date_to = today
        else:
            date_from_raw = request.GET.get("from") or today.isoformat()
            date_to_raw = request.GET.get("to") or today.isoformat()
            try:
                date_from = datetime.strptime(date_from_raw, "%Y-%m-%d").date()
            except ValueError:
                date_from = today
            try:
                date_to = datetime.strptime(date_to_raw, "%Y-%m-%d").date()
            except ValueError:
                date_to = today

        start_dt = timezone.make_aware(datetime.combine(date_from, time.min))
        end_dt = timezone.make_aware(datetime.combine(date_to, time.max))
        return date_from, date_to, start_dt, end_dt

    def sessions_report_view(self, request, embedded=False):
        if not self.has_view_permission(request) or not request.user.has_perm("customers.view_customer"):
            raise PermissionDenied
        date_from, date_to, start_dt, end_dt = self._period(request)
        rows = (
            MiniAppSession.objects
            .select_related("customer")
            .filter(started_at__gte=start_dt, started_at__lte=end_dt)
            .order_by("-last_seen_at")
        )


        context = {
            **self.admin_site.each_context(request),
            "title": "Barcha sessionlar",
            "report_title": "Barcha sessionlar",
            "report_subtitle": "Tanlangan davrdagi barcha Mini App sessionlari",
            "date_from": date_from.isoformat(),
            "date_to": date_to.isoformat(),
            "rows": rows,
            "report_type": "sessions",
        }
        from django.core.paginator import Paginator
        context["legacy_page"] = Paginator(context["rows"], 25).get_page(request.GET.get("page"))
        context["rows"] = context["legacy_page"]
        return context if embedded else render(request, "admin/tracking/miniapp_report.html", context)

    def active_customers_report_view(self, request, embedded=False):
        if not self.has_view_permission(request) or not request.user.has_perm("customers.view_customer"):
            raise PermissionDenied
        date_from, date_to, start_dt, end_dt = self._period(request)
        rows = (
            MiniAppSession.objects
            .filter(started_at__gte=start_dt, started_at__lte=end_dt)
            .exclude(customer__isnull=True)
            .values("customer_id", "customer__full_name", "customer__sap_id", "telegram_id")
            .annotate(
                sessions_count=Count("id"),
                total_duration=Sum("duration_seconds"),
                product_views=Sum("product_views_count"),
                add_to_cart=Sum("add_to_cart_count"),
                
            )
            .order_by("-sessions_count", "-total_duration")
        )


        context = {
            **self.admin_site.each_context(request),
            "title": "Eng aktiv mijozlar",
            "report_title": "Eng aktiv mijozlar",
            "report_subtitle": "Session, ko‘rish, savat va buyurtma bo‘yicha",
            "date_from": date_from.isoformat(),
            "date_to": date_to.isoformat(),
            "rows": rows,
            "report_type": "customers",
        }
        from django.core.paginator import Paginator
        context["legacy_page"] = Paginator(context["rows"], 25).get_page(request.GET.get("page"))
        context["rows"] = context["legacy_page"]
        return context if embedded else render(request, "admin/tracking/miniapp_report.html", context)

    def cart_products_report_view(self, request, embedded=False):
        if not self.has_view_permission(request) or not request.user.has_perm("customers.view_customer"):
            raise PermissionDenied
        date_from, date_to, start_dt, end_dt = self._period(request)
        events = MiniAppEvent.objects.filter(
            event_type=MiniAppEvent.EVENT_ADD_TO_CART,
            created_at__gte=start_dt,
            created_at__lte=end_dt,
        )
        rows = _product_rows(events, 500)


        context = {
            **self.admin_site.each_context(request),
            "title": "Savatga qo‘shilgan mahsulotlar",
            "report_title": "Savatga qo‘shilgan mahsulotlar",
            "report_subtitle": "Tanlangan davrda savatga eng ko‘p qo‘shilgan mahsulotlar",
            "date_from": date_from.isoformat(),
            "date_to": date_to.isoformat(),
            "rows": rows,
            "report_type": "products_cart",
        }
        from django.core.paginator import Paginator
        context["legacy_page"] = Paginator(context["rows"], 25).get_page(request.GET.get("page"))
        context["rows"] = context["legacy_page"]
        return context if embedded else render(request, "admin/tracking/miniapp_report.html", context)

    def viewed_products_report_view(self, request, embedded=False):
        if not self.has_view_permission(request) or not request.user.has_perm("customers.view_customer"):
            raise PermissionDenied
        date_from, date_to, start_dt, end_dt = self._period(request)
        events = MiniAppEvent.objects.filter(
            event_type=MiniAppEvent.EVENT_PRODUCT_VIEW,
            created_at__gte=start_dt,
            created_at__lte=end_dt,
        )
        rows = _product_rows(events, 500)


        context = {
            **self.admin_site.each_context(request),
            "title": "Ko‘rilgan mahsulotlar",
            "report_title": "Ko‘rilgan mahsulotlar",
            "report_subtitle": "Tanlangan davrda eng ko‘p ko‘rilgan mahsulotlar",
            "date_from": date_from.isoformat(),
            "date_to": date_to.isoformat(),
            "rows": rows,
            "report_type": "products_viewed",
        }
        from django.core.paginator import Paginator
        context["legacy_page"] = Paginator(context["rows"], 25).get_page(request.GET.get("page"))
        context["rows"] = context["legacy_page"]
        return context if embedded else render(request, "admin/tracking/miniapp_report.html", context)



@admin.register(MiniAppEvent)
class MiniAppEventAdmin(admin.ModelAdmin):
    def get_queryset(self, request):
        # Entry telemetry is read-only in the campaign performance view.
        return super().get_queryset(request).filter(promotion__isnull=True, feed_banner__isnull=True)

    list_display = (
        "id",
        "event_type",
        "customer",
        "telegram_id",
        "miniapp_session",
        "session_id",
        "product_sap_id",
        "order_number",
        "created_at",
    )
    list_filter = ("event_type", "created_at")
    search_fields = (
        "session_id",
        "telegram_id",
        "customer__full_name",
        "customer__sap_id",
        "customer__store_name",
        "product_sap_id",
        "order_number",
    )

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

from . import entry_admin  # Register the separate entry marketing admin.

from . import assistant_admin
