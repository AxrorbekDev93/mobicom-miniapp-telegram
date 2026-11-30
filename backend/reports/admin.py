from django.contrib import admin
from django.template.response import TemplateResponse
from django.core.exceptions import PermissionDenied
from django.urls import path
from django.shortcuts import redirect
from django.utils import timezone
from datetime import timedelta

from tracking.models import MiniAppSession

from .selectors import (
    LOST_CUSTOMER_DAYS,
    get_action_insights,
    get_all_lost_customers,
    get_all_top_customers,
    get_customers_data,
    get_daily_stats,
    get_overview_data,
    get_products_data, get_categories_data,
    get_statuses_data,
    get_store_avg_check,
    get_store_choices,
    get_store_performance_data,
    get_stores_data,
)


class ReportsAdminSiteMixin:
    def get_urls(self):
        urls = super().get_urls()
        custom_urls = [
            path("reports/dashboard/", self.admin_view(self.legacy_analytics_redirect), name="reports-dashboard"),
            path("reports/top-customers/", self.admin_view(self.legacy_analytics_redirect), name="reports-top-customers"),
            path("reports/lost-customers/", self.admin_view(self.legacy_analytics_redirect), name="reports-lost-customers"),
        ]
        return custom_urls + urls

    def legacy_analytics_redirect(self, request):
        if not request.user.is_superuser:
            raise PermissionDenied
        return redirect("admin:tracking_miniapp_analytics")

    def _common_filters(self, request):
        return {
            "date_from": request.GET.get("from") or None,
            "date_to": request.GET.get("to") or None,
            "store_code": request.GET.get("store") or None,
        }

    def reports_dashboard_view(self, request):
        if not request.user.is_superuser:
            raise PermissionDenied
        f = self._common_filters(request)
        now = timezone.now()
        today = timezone.localdate()
        today_start = timezone.make_aware(timezone.datetime.combine(today, timezone.datetime.min.time()))

        live_cutoff = now - timedelta(minutes=2)

        miniapp_live_sessions = MiniAppSession.objects.filter(
            last_seen_at__gte=live_cutoff
        ).count()

        miniapp_live_customers = MiniAppSession.objects.filter(
            last_seen_at__gte=live_cutoff,
            customer__isnull=False,
        ).values("customer_id").distinct().count()

        miniapp_today_sessions = MiniAppSession.objects.filter(
            started_at__gte=today_start
        ).count()

        miniapp_today_unique_customers = MiniAppSession.objects.filter(
            started_at__gte=today_start,
            customer__isnull=False,
        ).values("customer_id").distinct().count()

        context = {
            **self.each_context(request),
            "title": "Analitika Dashboard",
            "miniapp_live_sessions": miniapp_live_sessions,
            "miniapp_live_customers": miniapp_live_customers,
            "miniapp_today_sessions": miniapp_today_sessions,
            "miniapp_today_unique_customers": miniapp_today_unique_customers,
            "overview": get_overview_data(**f),
            "statuses": get_statuses_data(**f),
            "customers": get_customers_data(**f),
            "stores": get_stores_data(**f),
            "products": get_products_data(**f),
            "categories": get_categories_data(**f),
            "store_choices": get_store_choices(),
            "insights": get_action_insights(**f),
            "daily_stats": get_daily_stats(**f),
            "store_avg": get_store_avg_check(**f),
            "store_summary": get_store_performance_data(**f),
            "lost_customer_days": LOST_CUSTOMER_DAYS,
            "current_from": f["date_from"] or "",
            "current_to": f["date_to"] or "",
            "current_store": str(f["store_code"] or ""),
        }
        return TemplateResponse(request, "admin/reports/dashboard.html", context)

    def top_customers_view(self, request):
        f = self._common_filters(request)
        context = {
            **self.each_context(request),
            "title": "Top mijozlar",
            "rows": get_all_top_customers(**f),
            "current_from": f["date_from"] or "",
            "current_to": f["date_to"] or "",
            "current_store": str(f["store_code"] or ""),
        }
        return TemplateResponse(request, "admin/reports/top_customers.html", context)

    def lost_customers_view(self, request):
        f = self._common_filters(request)
        context = {
            **self.each_context(request),
            "title": "Yo‘qolgan mijozlar",
            "rows": get_all_lost_customers(f["store_code"]),
            "current_store": str(f["store_code"] or ""),
            "lost_customer_days": LOST_CUSTOMER_DAYS,
        }
        return TemplateResponse(request, "admin/reports/lost_customers.html", context)


if ReportsAdminSiteMixin not in admin.site.__class__.__mro__:
    admin.site.__class__ = type(
        "CustomAdminSite",
        (ReportsAdminSiteMixin, admin.site.__class__),
        {},
    )
