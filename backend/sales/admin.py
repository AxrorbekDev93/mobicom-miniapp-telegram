from django.contrib import admin
from .models import PersonalSale, GlobalSale
from django.contrib.admin.views.autocomplete import AutocompleteJsonView
from django.contrib.admin.widgets import AutocompleteSelect
from django.core.exceptions import PermissionDenied
from django.urls import path, reverse


def personal_customer_label(customer):
    name = (customer.full_name or "").strip() or "Ism kiritilmagan"
    return f"{name} — {customer.sap_id}"


class PersonalCustomerAutocomplete(AutocompleteJsonView):
    def process_request(self, request):
        result = super().process_request(request)
        if result[2] != PersonalSale._meta.get_field("customer"):
            raise PermissionDenied
        return result

    def serialize_result(self, obj, to_field_name):
        return {"id": str(getattr(obj, to_field_name)), "text": personal_customer_label(obj)}


class PersonalCustomerWidget(AutocompleteSelect):
    def get_url(self):
        return reverse(f"{self.admin_site.name}:sales_personalsale_customer_autocomplete")



@admin.register(PersonalSale)
class PersonalSaleAdmin(admin.ModelAdmin):
    autocomplete_fields = ("product", "customer")

    def get_urls(self):
        return [path(
            "customer-autocomplete/",
            self.admin_site.admin_view(PersonalCustomerAutocomplete.as_view(admin_site=self.admin_site)),
            name="sales_personalsale_customer_autocomplete",
        )] + super().get_urls()

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        if db_field.name == "customer":
            kwargs["widget"] = PersonalCustomerWidget(
                db_field, self.admin_site, using=kwargs.get("using")
            )
        field = super().formfield_for_foreignkey(db_field, request, **kwargs)
        if db_field.name == "customer":
            field.label_from_instance = personal_customer_label
        return field

    list_display = (
        "id",
        "customer",
        "product",
        "old_price",
        "new_price",
        "percent",
        "starts_at",
        "ends_at",
        "is_active",
    )
    list_filter = ("is_active", "starts_at", "ends_at")
    search_fields = (
        "customer__sap_id",
        "customer__store_name",
        "product__sap_id",
        "product__name",
    )


@admin.register(GlobalSale)
class GlobalSaleAdmin(admin.ModelAdmin):
    autocomplete_fields = ("product",)

    list_display = (
        "id",
        "product",
        "store",
        "old_price",
        "new_price",
        "percent",
        "starts_at",
        "ends_at",
        "is_active",
    )
    list_filter = ("is_active", "store", "starts_at", "ends_at")
    search_fields = (
        "product__sap_id",
        "product__name",
        "store__store_code",
        "store__store_name",
    )


from .models import OutletSale

@admin.register(OutletSale)
class OutletSaleAdmin(admin.ModelAdmin):
    list_display = ("product", "old_price", "new_price", "percent", "is_active", "created_at")
    list_filter = ("is_active",)
    search_fields = ("product__name", "product__sap_id")

from . import promo_admin
