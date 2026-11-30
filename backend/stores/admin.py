from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as DjangoUserAdmin
from django.contrib.auth.models import User

from .models import ProductStock, Store, StoreUserAccess


@admin.register(Store)
class StoreAdmin(admin.ModelAdmin):
    fieldsets = (("Asosiy", {"fields": ("store_code", "store_name", "region", "broadcast_region", "is_active")}), ("Kontakt ma’lumotlari", {"fields": ("phone", "working_hours")}))
    list_display = ("id", "store_code", "store_name", "phone", "working_hours", "region", "broadcast_region", "is_active")
    search_fields = ("store_code", "store_name")
    list_filter = ("region", "broadcast_region", "is_active")


@admin.register(ProductStock)
class ProductStockAdmin(admin.ModelAdmin):
    list_display = ("id", "product", "store", "quantity")
    search_fields = ("product__sap_id", "product__name", "store__store_code", "store__store_name")
    list_filter = ("store",)


@admin.register(StoreUserAccess)
class StoreUserAccessAdmin(admin.ModelAdmin):
    list_display = ("id", "user", "store", "is_active", "created_at")
    search_fields = ("user__username", "user__first_name", "user__last_name", "store__store_code", "store__store_name")
    list_filter = ("is_active", "store")


class StoreUserAccessInline(admin.TabularInline):
    model = StoreUserAccess
    extra = 1
    fields = ("store", "is_active")
    autocomplete_fields = ("store",)


try:
    admin.site.unregister(User)
except admin.sites.NotRegistered:
    pass


@admin.register(User)
class CustomUserAdmin(DjangoUserAdmin):
    inlines = [StoreUserAccessInline]
