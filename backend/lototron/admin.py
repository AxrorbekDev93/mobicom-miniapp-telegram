from core.currency import convert, amount_expr, display, default_currency
from lototron.currency import coupon_value
from django.contrib import admin
from django.db.models import Sum, Count
from django.template.response import TemplateResponse
from django.urls import path

from .models import CouponTransaction


@admin.register(CouponTransaction)
class CouponTransactionAdmin(admin.ModelAdmin):
    list_display = (
        "lototron_customer",
        "coupon_count",
        "formatted_amount",
        "created_by",
        "created_at",
    )

    list_select_related = ("lototron_customer", "created_by")

    search_fields = (
        "lototron_customer__full_name",
        "lototron_customer__store_name",
        "lototron_customer__phone",
        "lototron_customer__external_id",
    )

    list_filter = ("created_at",)

    readonly_fields = (
        "coupon_value",
        "total_amount",
        "created_by",
        "created_at",
    )

    def formatted_amount(self, obj):
        return display(convert(obj.total_amount,obj.currency))

    formatted_amount.short_description = "Summa"

    def get_urls(self):
        urls = super().get_urls()

        custom_urls = [
            path(
                "dashboard/",
                self.admin_site.admin_view(self.dashboard_view),
                name="lototron-dashboard",
            ),
        ]

        return custom_urls + urls

    def dashboard_view(self, request):
        transactions = CouponTransaction.objects.select_related(
            "lototron_customer",
            "created_by",
        )

        summary = transactions.aggregate(
            total_coupons=Sum("coupon_count"),
            total_amount=Sum(amount_expr('total_amount','currency')),
            transaction_count=Count("id"),
        )

        customer_stats = (
            transactions
            .values(
                "lototron_customer_id",
                "lototron_customer__full_name",
                "lototron_customer__store_name",
                "lototron_customer__phone",
            )
            .annotate(
                coupon_count=Sum("coupon_count"),
                total_amount=Sum(amount_expr('total_amount','currency')),
                operations=Count("id"),
            )
        )

        customers_count = customer_stats.count()
        total_coupons = summary["total_coupons"] or 0

        average_coupons = (
            round(total_coupons / customers_count, 2)
            if customers_count
            else 0
        )

        top_customers = list(
            customer_stats.order_by(
                "-coupon_count",
                "lototron_customer__full_name",
            )[:10]
        )

        low_customers = list(
            customer_stats.order_by(
                "coupon_count",
                "lototron_customer__full_name",
            )[:10]
        )

        recent_transactions = transactions.order_by(
            "-created_at"
        )[:20]

        context = {
            **self.admin_site.each_context(request),

            "title": "Lototron",
            "opts": self.model._meta,

            "coupon_value":coupon_value(),
            "total_coupons": total_coupons,
            "total_amount": summary["total_amount"] or 0,
            "customers_count": customers_count,
            "transaction_count": summary["transaction_count"] or 0,
            "average_coupons": average_coupons,

            "top_customers": top_customers,
            "low_customers": low_customers,
            "recent_transactions": recent_transactions,
        }

        return TemplateResponse(
            request,
            "admin/lototron/dashboard.html",
            context,
        )

    def save_model(self, request, obj, form, change):
        if not obj.created_by_id:
            obj.created_by = request.user

        super().save_model(request, obj, form, change)
