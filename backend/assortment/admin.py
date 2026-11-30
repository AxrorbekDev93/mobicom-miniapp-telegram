from django.contrib import admin
from django import forms

from .models import (
    ConfigTemplate,
    ConfigField,
    ProductConfig,
    AssortmentGlobalSettings,
    CategoryAssortmentSettings,
    PriceSegment,
    ProductAssortmentProfile,
    SalesMarginImport,
)

from .services.scoring import recalculate_profile
from products.models import Product
from .services.import_sales import import_sales_file


class PriceSegmentInline(admin.TabularInline):
    model = PriceSegment
    extra = 1


@admin.register(AssortmentGlobalSettings)
class AssortmentGlobalSettingsAdmin(admin.ModelAdmin):
    list_display = (
        "name",
        "new_days",
        "risk_no_sales_days",
        "kill_no_sales_days",
        "kill_score_below",
        "is_active",
        "updated_at",
    )


@admin.register(CategoryAssortmentSettings)
class CategoryAssortmentSettingsAdmin(admin.ModelAdmin):
    list_display = (
        "category_name",
        "ideal_total_sku_count",
        "is_active",
        "updated_at",
    )
    search_fields = ("category_name",)
    inlines = [PriceSegmentInline]


@admin.action(description="Tanlangan SKUlarni qayta hisoblash")
def recalculate_selected_profiles(modeladmin, request, queryset):
    updated = 0
    for profile in queryset.select_related("product"):
        recalculate_profile(profile)
        updated += 1

    modeladmin.message_user(
        request,
        f"{updated} ta SKU score/status qayta hisoblandi."
    )


@admin.register(ProductAssortmentProfile)
class ProductAssortmentProfileAdmin(admin.ModelAdmin):
    list_display = (
        "product_group",
        "product_subgroup",
        "product",
        "final_score",
        "status",
        "custom_status",
        "monthly_units_sold",
        "margin_percent",
        "last_sale_date",
        "updated_at",
    )
    list_filter = ("product_group", "product_subgroup", "status", "manually_locked_status")
    search_fields = (
        "product__name",
        "product__sap_id",
        "product_group",
        "product_subgroup",
        "custom_status",
    )
    readonly_fields = (
        "config_score",
        "sales_score",
        "margin_score",
        "stock_score",
        "final_score",
        "ai_recommendation",
        "created_at",
        "updated_at",
    )

    actions = [recalculate_selected_profiles]

    fieldsets = (
        ("Mahsulot", {
            "fields": (
                "product",
                "product_group",
                "product_subgroup",
                "status",
                "custom_status",
                "manually_locked_status",
            )
        }),
        ("Qo'lda kiritiladigan ma'lumotlar", {
            "fields": (
                "config_data",
                "monthly_units_sold",
                "monthly_sales_amount",
                "margin_percent",
                "last_arrival_date",
                "last_sale_date",
            )
        }),
        ("Hisoblangan scorelar", {
            "fields": (
                "config_score",
                "sales_score",
                "margin_score",
                "stock_score",
                "final_score",
            )
        }),
        ("AI tavsiya", {
            "fields": (
                "ai_recommendation",
            )
        }),
        ("Tizim", {
            "fields": (
                "created_at",
                "updated_at",
            )
        }),
    )



@admin.action(description="Tanlangan Excel importlarni qayta ishlash")
def process_sales_imports(modeladmin, request, queryset):
    success = 0
    failed = 0

    for obj in queryset:
        try:
            import_sales_file(obj)
            success += 1
        except Exception as e:
            obj.status = "failed"
            obj.error_log = str(e)
            obj.save()
            failed += 1

    modeladmin.message_user(
        request,
        f"Import tugadi. Muvaffaqiyatli: {success}, xato: {failed}"
    )

@admin.register(SalesMarginImport)
class SalesMarginImportAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "status",
        "total_rows",
        "imported_rows",
        "created_at",
    )
    readonly_fields = ("created_at", "total_rows", "imported_rows", "error_log")
    actions = [process_sales_imports]


# ===== CONFIG ADMIN =====

class ConfigTemplateForm(forms.ModelForm):
    class Meta:
        model = ConfigTemplate
        fields = "__all__"

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        selected_category = ""
        selected_group = ""

        if self.data:
            selected_category = self.data.get("category_name", "") or ""
            selected_group = self.data.get("product_group", "") or ""
        elif self.instance and self.instance.pk:
            selected_category = self.instance.category_name or ""
            selected_group = self.instance.product_group or ""

        categories = sorted(set(
            Product.objects.exclude(category__isnull=True).values_list("category__name", flat=True)
        ))

        self.fields["category_name"].widget = forms.Select(
            choices=[("", "Kategoriya tanlang")] + [(x, x) for x in categories if x]
        )

        product_ids = []
        if selected_category:
            product_ids = list(
                Product.objects
                .filter(category__name=selected_category)
                .values_list("id", flat=True)
            )

        groups_qs = ProductAssortmentProfile.objects.exclude(product_group="")
        if product_ids:
            groups_qs = groups_qs.filter(product_id__in=product_ids)
        else:
            groups_qs = groups_qs.none()

        groups = sorted(set(groups_qs.values_list("product_group", flat=True)))

        self.fields["product_group"].widget = forms.Select(
            choices=[("", "Barcha guruhlar / tanlang")] + [(x, x) for x in groups if x]
        )

        subgroup_qs = ProductAssortmentProfile.objects.exclude(product_subgroup="")
        if product_ids:
            subgroup_qs = subgroup_qs.filter(product_id__in=product_ids)
        else:
            subgroup_qs = subgroup_qs.none()

        if selected_group:
            subgroup_qs = subgroup_qs.filter(product_group=selected_group)

        subgroups = sorted(set(subgroup_qs.values_list("product_subgroup", flat=True)))

        self.fields["product_subgroup"].widget = forms.Select(
            choices=[("", "Barcha ichki guruhlar / tanlang")] + [(x, x) for x in subgroups if x]
        )


class ConfigFieldInline(admin.TabularInline):
    model = ConfigField
    extra = 1
    fields = ("name", "weight", "include_in_score", "order")


@admin.register(ConfigTemplate)
class ConfigTemplateAdmin(admin.ModelAdmin):
    form = ConfigTemplateForm
    list_display = ("category_name", "product_group", "product_subgroup", "name", "is_active")
    list_filter = ("category_name", "product_group", "product_subgroup", "is_active")
    search_fields = ("category_name", "product_group", "product_subgroup", "name")
    inlines = [ConfigFieldInline]

    class Media:
        js = ("admin/assortment/config_template.js",)


@admin.register(ProductConfig)
class ProductConfigAdmin(admin.ModelAdmin):
    list_display = ("product", "field", "value", "score")
    list_filter = ("field",)
    search_fields = ("product__name",)

    def add_view(self, request, form_url="", extra_context=None):
        from django.shortcuts import redirect
        return redirect("/assortment/product-config-bulk/")
