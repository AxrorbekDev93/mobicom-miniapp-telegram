from django.contrib import admin
from . import currency_admin
from .models import GlobalDiscount


@admin.register(GlobalDiscount)
class GlobalDiscountAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "name",
        "percent",
        "is_active",
        "starts_at",
        "ends_at",
        "created_at",
    )
    list_filter = ("is_active",)
    search_fields = ("name",)
