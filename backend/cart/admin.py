from django.contrib import admin
from .models import Cart, CartItem
from core.admin_list import ListPagerMixin


class CartItemInline(admin.TabularInline):
    model = CartItem
    extra = 0


@admin.register(Cart)
class CartAdmin(ListPagerMixin, admin.ModelAdmin):
    list_display = ("id", "customer", "created_at", "updated_at")
    search_fields = ("customer__store_name", "customer__sap_id", "customer__telegram_id")
    list_per_page = 10
    list_after_template = "admin/cart/cart/list_after.html"
    pager_noun = "ta savatcha"
    inlines = [CartItemInline]


@admin.register(CartItem)
class CartItemAdmin(admin.ModelAdmin):
    list_display = ("id", "cart", "product", "source_type", "quantity", "created_at")
    list_filter = ("source_type",)
    search_fields = ("product__name", "product__sap_id", "cart__customer__store_name")
