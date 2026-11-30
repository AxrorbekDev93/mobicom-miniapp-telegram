from .top_sort_import import TopSortImportMixin
from .config_import import ProductConfigImportMixin
from django.contrib import admin, messages
from django.core.files.base import ContentFile
from django.http import HttpResponseRedirect
from django.template.response import TemplateResponse
from django.urls import path, reverse
from django.utils.html import format_html
from pathlib import Path
import os
import zipfile

from .forms import BulkProductImageImportForm
from .models import HomeShortcut, Category, Product, ProductImageProxy, ProductTopSortProxy, HomeHeroBanner, ProductVariant
from stores.models import ProductStock


class ProductStockInline(admin.TabularInline):
    model = ProductStock
    extra = 0
    classes = ("collapse",)
    fields = ("store", "quantity", "updated_at")
    readonly_fields = ("updated_at",)
    raw_id_fields = ("store",)



from django.forms.models import BaseInlineFormSet
from django.core.exceptions import ValidationError


class ProductVariantFormSet(BaseInlineFormSet):
    def clean(self):
        seen = set()
        for form in self.forms:
            data = getattr(form, "cleaned_data", {})
            if data.get("DELETE") or not data.get("variant"):
                continue
            key = data["variant"].pk
            if key in seen:
                raise ValidationError("Bir mahsulotni guruhga ikki marta biriktirmang.")
            seen.add(key)
        super().clean()


class ProductVariantInline(admin.TabularInline):
    formset = ProductVariantFormSet
    model = ProductVariant
    fk_name = "parent"
    extra = 0
    fields = ("color_name", "variant", "color_hex", "sort_order", "is_active")
    autocomplete_fields = ("variant",)
    verbose_name = "Mahsulot varianti"
    verbose_name_plural = "Mahsulot variantlari"


@admin.register(Category)
class CategoryAdmin(admin.ModelAdmin):
    list_display = ("id", "name", "slug", "image", "product_grid_columns", "sort_order", "is_active")
    list_editable = ("product_grid_columns",)
    list_filter = ("is_active",)
    search_fields = ("name", "slug")
    prepopulated_fields = {"slug": ("name",)}


@admin.register(Product)
class ProductAdmin(ProductConfigImportMixin, admin.ModelAdmin):
    fieldsets = (
        ("Assortiment intelligence", {
            "fields": ("product_intelligence_card",),
        }),
        ("Asosiy ma'lumotlar", {
            "fields": ("category", "sap_id", "name", "description"),
        }),
        ("Variant sozlamalari", {
            "fields": ("variant_display_mode", "variant_label", "variant_presentation"),
            "description": "Guruh sozlamalari asosiy mahsulotdan olinadi. Model matrix — ko‘p model va miqdor; Inline — bitta variant.",
        }),
        ("Media", {
            "fields": ("image", "image_url"),
            "classes": ("collapse",),
        }),
        ("Narxlar", {
            "fields": ("fixed_price_status", "price_tashkent", "price_navoiy", "price_viloyat"),
        }),
        ("Holat va tartib", {
            "fields": ("is_active", "home_sort_order", "category_sort_order", "sort_order"),
            "classes": ("collapse",),
        }),
        ("Eski qo‘shimcha maydonlar", {
            "fields": ("stock_local", "stock_tashkent"),
            "classes": ("collapse",),
        }),
    )
    readonly_fields = ("created_at", "updated_at", "product_intelligence_card", "fixed_price_status")
    save_on_top = True
    change_form_template = "admin/products/product/change_form.html"
    change_list_template = "admin/products/product/change_list.html"
    list_display = (
        "id",
        "name",
        "sap_id",
        "category",
        "price_tashkent",
        "price_navoiy",
        "price_viloyat",
        "is_active",
        "miniapp_link_button",
    )
    list_filter = ("is_active", "category")
    search_fields = ("name", "sap_id")
    ordering = ("id",)
    inlines = [ProductStockInline, ProductVariantInline]


    @admin.display(description='Excel narxi himoyasi')
    def fixed_price_status(self, obj):
        from .fixed_price_models import FixedProductPrice
        fixed = FixedProductPrice.objects.filter(product=obj,is_active=True).first() if obj and obj.pk else None
        if fixed is None:
            return 'Connector yangilaydi'
        return f'{fixed.source_filename}: aksiya {fixed.sale_usd} USD / {fixed.sale_uzs} so‘m. Connector bu narxlarni o‘zgartirmaydi.'

    def get_readonly_fields(self, request, obj=None):
        fields = super().get_readonly_fields(request, obj)
        from .fixed_price_models import FixedProductPrice
        if obj and FixedProductPrice.objects.filter(product=obj, is_active=True).exists():
            return (*fields, 'price_tashkent', 'price_navoiy', 'price_viloyat')
        return fields

    def product_intelligence_card(self, obj):
        from django.utils.html import format_html
        from assortment.models import ProductAssortmentProfile, ProductConfig
        from assortment.services.scoring import get_total_stock
        from assortment.services.segments import get_price

        profile = ProductAssortmentProfile.objects.filter(product=obj).first()

        if not profile:
            return format_html("<div style='padding:12px;'>Ma'lumot yo‘q</div>")

        stock = get_total_stock(obj)
        units = int(profile.monthly_units_sold or 0)
        coverage = round(stock / units, 1) if units > 0 else 0

        # sales history
        history = profile.sales_history or {}
        rows = ""
        for m in sorted(history.keys()):
            rows += f"<tr><td>{m}</td><td style='text-align:right'>{history[m]}</td></tr>"

        # configs
        configs = ProductConfig.objects.filter(product=obj).select_related("field")
        config_rows = ""
        for c in configs:
            config_rows += f"<tr><td>{c.field.name}</td><td>{c.value}</td><td>{c.score}</td></tr>"

        return format_html(f"""
        <div style="display:grid;grid-template-columns:repeat(6,1fr);gap:10px;margin-bottom:10px;">
            <div><b>Score</b><br>{profile.final_score}</div>
            <div><b>Status</b><br>{profile.status}</div>
            <div><b>Sotuv</b><br>{units}</div>
            <div><b>Qoldiq</b><br>{stock}</div>
            <div><b>Yetish</b><br>{coverage} oy</div>
            <div><b>Marja</b><br>{profile.margin_percent}%</div>
        </div>

        <div style="background:#eef2ff;padding:10px;border-radius:10px;margin-bottom:10px;">
            <b>AI:</b> {profile.ai_recommendation}
        </div>

        <details>
            <summary>12 oylik sotuv</summary>
            <table style="width:100%;">{rows}</table>
        </details>

        <details>
            <summary>Config</summary>
            <table style="width:100%;">{config_rows}</table>
        </details>
        """)
    
    product_intelligence_card.short_description = "Intelligence"


    def change_view(self, request, object_id, form_url="", extra_context=None):
        extra_context = extra_context or {}
        obj = self.get_object(request, object_id)
        if obj:
            extra_context["product_intelligence_html"] = self.product_intelligence_card(obj)
        return super().change_view(request, object_id, form_url, extra_context=extra_context)

    def miniapp_link_button(self, obj):
        return format_html(
            '<button type="button" class="button copy-miniapp-link" data-link="https://t.me/Mobicomorder_bot/shop?startapp=product_{}">🔗 Link olish</button>',
            obj.sap_id
        )
    miniapp_link_button.short_description = "Mini App link"

    class Media:
        js = ("admin/products_copy_link.js",)




@admin.register(ProductTopSortProxy)
class ProductTopSortProxyAdmin(TopSortImportMixin, admin.ModelAdmin):
    list_display = (
        "sap_id",
        "name",
        "category",
        "home_sort_order",
        "category_sort_order",
        "is_active",
    )
    list_editable = (
        "home_sort_order",
        "category_sort_order",
        "is_active",
    )
    list_filter = (
        "category",
        "is_active",
    )
    search_fields = (
        "sap_id",
        "name",
    )
    ordering = (
        "-home_sort_order",
        "-category_sort_order",
        "category__name",
        "name",
    )
    list_per_page = 50
    fields = (
        "sap_id",
        "name",
        "category",
        "home_sort_order",
        "category_sort_order",
        "is_active",
    )

    def has_add_permission(self, request):
        return False


@admin.register(ProductImageProxy)
class ProductImageProxyAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "name",
        "sap_id",
        "has_image_badge",
        "preview_thumb",
        "updated_at",
    )
    search_fields = ("name", "sap_id")
    ordering = ("id",)
    list_filter = ("is_active", "category")
    fields = (
        "name",
        "sap_id",
        "current_image_preview",
        "image",
        "image_url",
        "updated_at",
    )
    readonly_fields = (
        "name",
        "sap_id",
        "current_image_preview",
        "updated_at",
    )
    change_list_template = "admin/products/productimageproxy/change_list.html"

    def get_urls(self):
        urls = super().get_urls()
        custom_urls = [
            path(
                "bulk-import/",
                self.admin_site.admin_view(self.bulk_import_view),
                name="products_productimageproxy_bulk_import",
            ),
        ]
        return custom_urls + urls

    def bulk_import_view(self, request):
        if not self.has_change_permission(request):
            self.message_user(request, "Sizda bu amal uchun ruxsat yo‘q.", level=messages.ERROR)
            changelist_url = reverse("admin:products_productimageproxy_changelist")
            return HttpResponseRedirect(changelist_url)

        result = None

        if request.method == "POST":
            form = BulkProductImageImportForm(request.POST, request.FILES)
            if form.is_valid():
                zip_file = form.cleaned_data["zip_file"]
                replace_existing = form.cleaned_data["replace_existing"]

                allowed_exts = {".jpg", ".jpeg", ".png", ".webp"}
                total_files = 0
                success_count = 0
                skipped_existing = 0
                not_found = []
                invalid_files = []
                updated_items = []

                try:
                    with zipfile.ZipFile(zip_file) as zf:
                        for member in zf.infolist():
                            if member.is_dir():
                                continue

                            filename = Path(member.filename).name
                            if not filename or filename.startswith("."):
                                continue

                            ext = Path(filename).suffix.lower()
                            if ext not in allowed_exts:
                                invalid_files.append(filename)
                                continue

                            sap_id = Path(filename).stem.strip()
                            if not sap_id:
                                invalid_files.append(filename)
                                continue

                            total_files += 1
                            product = Product.objects.filter(sap_id__iexact=sap_id).first()
                            if not product:
                                not_found.append(sap_id)
                                continue

                            if product.image and not replace_existing:
                                skipped_existing += 1
                                continue

                            with zf.open(member) as f:
                                content = f.read()

                            if not content:
                                invalid_files.append(filename)
                                continue

                            safe_name = f"{product.sap_id}{ext}"
                            product.image.save(safe_name, ContentFile(content), save=False)
                            product.save(update_fields=["image", "updated_at"])
                            success_count += 1
                            updated_items.append(product.sap_id)

                    result = {
                        "total_files": total_files,
                        "success_count": success_count,
                        "skipped_existing": skipped_existing,
                        "not_found": not_found,
                        "invalid_files": invalid_files,
                        "updated_items": updated_items[:100],
                    }

                    self.message_user(
                        request,
                        f"Import tugadi. Jami: {total_files}, Yuklandi: {success_count}, "
                        f"Skip: {skipped_existing}, Topilmadi: {len(not_found)}, "
                        f"Format/xato: {len(invalid_files)}",
                        level=messages.SUCCESS if success_count else messages.WARNING
                    )
                except zipfile.BadZipFile:
                    self.message_user(request, "ZIP fayl noto‘g‘ri yoki ochilmadi.", level=messages.ERROR)
                except Exception as e:
                    self.message_user(request, f"Importda xatolik: {e}", level=messages.ERROR)
        else:
            form = BulkProductImageImportForm()

        context = dict(
            self.admin_site.each_context(request),
            opts=self.model._meta,
            title="Bulk image import by SAP ID",
            form=form,
            result=result,
            changelist_url=reverse("admin:products_productimageproxy_changelist"),
        )
        return TemplateResponse(
            request,
            "admin/products/productimageproxy/bulk_import.html",
            context,
        )

    def has_image_badge(self, obj):
        if obj.image:
            return format_html('<span style="color:#22c55e;font-weight:700;">Rasm bor</span>')
        if obj.image_url:
            return format_html('<span style="color:#eab308;font-weight:700;">Link bor</span>')
        return format_html('<span style="color:#ef4444;font-weight:700;">Rasm yo‘q</span>')
    has_image_badge.short_description = "Image status"

    def preview_thumb(self, obj):
        if obj.image:
            return format_html(
                '<img src="{}" style="height:48px;width:48px;object-fit:cover;border-radius:8px;" />',
                obj.image.url,
            )
        return "-"
    preview_thumb.short_description = "Preview"

    def current_image_preview(self, obj):
        if obj.image:
            return format_html(
                '<div><img src="{}" style="max-height:180px;max-width:180px;object-fit:contain;border-radius:10px;border:1px solid #333;padding:6px;" /></div>',
                obj.image.url,
            )
        if obj.image_url:
            return format_html(
                '<div><img src="{}" style="max-height:180px;max-width:180px;object-fit:contain;border-radius:10px;border:1px solid #333;padding:6px;" /></div>',
                obj.image_url,
            )
        return "Rasm yuklanmagan"
    current_image_preview.short_description = "Current image"

    def get_queryset(self, request):
        return super().get_queryset(request).select_related("category")


from django import forms

class HomeHeroBannerForm(forms.ModelForm):
    class Meta:
        model = HomeHeroBanner
        fields = "__all__"

@admin.register(HomeHeroBanner)
class HomeHeroBannerAdmin(admin.ModelAdmin):
    form = HomeHeroBannerForm
    autocomplete_fields = ("destination_product", "destination_category")
    class Media:
        js = ("products/js/feed_banner_destination.js",)

    list_display = ("id", "title", "placement", "is_active", "order", "updated_at")
    list_editable = ("is_active", "order")
    search_fields = ("title", "subtitle")
    list_filter = ("placement", "is_active")

    fieldsets = (
        ("Asosiy", {"fields": ("title", "subtitle", "placement", "is_active", "order")}),
        ("Media", {"fields": ("image", "mobile_image")}),
        ("Destination", {"fields": ("destination_type", "destination_product", "destination_category")}),
    )





@admin.register(HomeShortcut)
class HomeShortcutAdmin(admin.ModelAdmin):
    def get_queryset(self, request):
        return super().get_queryset(request).filter(is_home_category=False)

    list_display = ("title", "category", "sort_order", "is_active")
    list_editable = ("sort_order", "is_active")
    list_filter = ("is_active", "category")
    search_fields = ("title", "category__name")


from .models import CategorySection, CategorySectionItem


from django import forms


LAYOUT_LIMITS = {
    "layout_1": 1,
    "layout_2": 2,
    "layout_3": 3,
    "layout_4": 4,
    "layout_5": 5,
    "layout_6": 6,
}


from .visibility_admin import AudienceFormMixin, AudienceAdminMixin


class CategorySectionAdminForm(AudienceFormMixin, forms.ModelForm):
    class Meta:
        model = CategorySection
        fields = "__all__"

    def clean(self):
        cleaned = super().clean()
        preset = cleaned.get("layout_preset")

        if self.instance and self.instance.pk and preset:
            limit = LAYOUT_LIMITS.get(preset)
            count = self.instance.items.count()

            if limit and count > limit:
                raise forms.ValidationError(
                    f"Bu layout faqat {limit} ta kategoriya uchun. "
                    f"Hozir {count} ta kategoriya biriktirilgan."
                )

        return cleaned


from django.forms.models import BaseInlineFormSet


class CategorySectionItemFormSet(BaseInlineFormSet):
    def clean(self):
        super().clean()

        if any(self.errors):
            return

        preset = self.instance.layout_preset
        limit = LAYOUT_LIMITS.get(preset)

        active_forms = [
            form for form in self.forms
            if form.cleaned_data
            and not form.cleaned_data.get("DELETE", False)
            and form.cleaned_data.get("category")
        ]

        if limit and len(active_forms) > limit:
            raise forms.ValidationError(
                f"Tanlangan layout maksimum {limit} ta kategoriya qabul qiladi."
            )



class CategorySectionItemInline(admin.TabularInline):
    model = CategorySectionItem
    formset = CategorySectionItemFormSet
    extra = 1
    fields = ("category", "position")
    ordering = ("position",)
    autocomplete_fields = ("category",)

    def get_extra(self, request, obj=None, **kwargs):
        if obj is None:
            return 1

        limit = LAYOUT_LIMITS.get(obj.layout_preset, 1)
        remaining = max(0, limit - obj.items.count())
        return min(1, remaining)

    def get_max_num(self, request, obj=None, **kwargs):
        if obj is None:
            return 6

        return LAYOUT_LIMITS.get(obj.layout_preset, 6)


@admin.register(CategorySection)
class CategorySectionAdmin(AudienceAdminMixin, admin.ModelAdmin):
    form = CategorySectionAdminForm

    class Media:
        css = {
            "all": ("admin_custom/category_layout.css",)
        }
        js = ("admin_custom/category_layout.js", "admin/category-visibility-v1.js")

    list_display = (
        "title",
        "layout_preset",
        "sort_order",
        "is_active",
        "category_count",
        "visibility_status",
    )
    list_editable = (
        "layout_preset",
        "sort_order",
        "is_active",
    )
    ordering = ("sort_order", "id")
    inlines = [CategorySectionItemInline]
    autocomplete_fields = ("visible_customers",)
    readonly_fields = ("visibility_status",)
    fieldsets = ((None, {"fields": ("title", "layout_preset", "sort_order", "is_active")}),
                 ("Kimlarga ko‘rinsin?", {"fields": AudienceAdminMixin.audience_fields()}))

    def category_count(self, obj):
        return obj.items.count()

    category_count.short_description = "Kategoriyalar"




from .models import HomeCategory, HomeCategorySettings
from django.utils.html import format_html

class HomeCategoryForm(forms.ModelForm):
    class Meta:
        model = HomeCategory
        fields = ("category", "image", "background_color", "text_color", "sort_order", "is_active")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.instance.is_home_category = True
        self.fields["category"].required = True
        self.fields["background_color"].label = "Fon rangi (#RRGGBB)"
        self.fields["text_color"].label = "Matn rangi (#RRGGBB)"

    def clean_category(self):
        category = self.cleaned_data["category"]
        if HomeCategory.objects.filter(is_home_category=True, category=category).exclude(pk=self.instance.pk).exists():
            raise forms.ValidationError("Bu kategoriya Home konfiguratsiyasida mavjud.")
        return category

@admin.register(HomeCategory)
class HomeCategoryAdmin(admin.ModelAdmin):
    change_list_template = "admin/products/homecategory/change_list.html"

    def get_urls(self):
        return [path("visibility/", self.admin_site.admin_view(self.set_visibility),
                     name="products_homecategory_visibility"), *super().get_urls()]

    def set_visibility(self, request):
        from django.core.exceptions import PermissionDenied
        from django.http import HttpResponseNotAllowed, HttpResponseBadRequest
        if not self.has_change_permission(request):
            raise PermissionDenied
        if request.method != "POST":
            return HttpResponseNotAllowed(["POST"])
        value = request.POST.get("enabled")
        if value not in ("0", "1"):
            return HttpResponseBadRequest("Noto‘g‘ri sozlama")
        obj, _ = HomeCategorySettings.objects.update_or_create(
            pk=1, defaults={"enabled": value == "1"})
        self.log_change(request, obj, "Bosh sahifa kategoriyalari: " + value)
        self.message_user(request, "Bosh sahifa kategoriyalari " +
                          ("yoqildi." if obj.enabled else "o‘chirildi."), messages.SUCCESS)
        return HttpResponseRedirect(reverse("admin:products_homecategory_changelist"))

    def changelist_view(self, request, extra_context=None):
        context = dict(extra_context or {})
        context["home_categories_enabled"] = HomeCategorySettings.is_enabled()
        context["can_change_home_categories"] = self.has_change_permission(request)
        return super().changelist_view(request, extra_context=context)

    form = HomeCategoryForm
    autocomplete_fields = ("category",)
    list_display = ("category", "image_preview", "background_color", "text_color", "sort_order", "is_active")
    list_display_links = ("category",)
    list_editable = ("sort_order", "is_active")
    list_filter = ("is_active",)
    search_fields = ("category__name", "category__slug")
    readonly_fields = ("image_preview",)
    fields = ("category", "image", "image_preview", "background_color", "text_color", "sort_order", "is_active")

    def get_queryset(self, request):
        return super().get_queryset(request).filter(is_home_category=True).select_related("category")

    def save_model(self, request, obj, form, change):
        obj.is_home_category = True
        obj.title = obj.category.name
        obj.custom_url = ""
        super().save_model(request, obj, form, change)

    @admin.display(description="Rasm")
    def image_preview(self, obj):
        if not obj or not obj.image:
            return "—"
        return format_html('<img src="{}" width="32" height="32" style="border-radius:50%;object-fit:cover" alt="">', obj.image.url)

from . import feed_admin


from .models import CategoryWarranty
from unfold.admin import ModelAdmin as WarrantyModelAdmin

@admin.register(CategoryWarranty)
class CategoryWarrantyAdmin(WarrantyModelAdmin):
    list_display = ("category", "period", "is_active", "updated_at")
    search_fields = ("category__name", "category__slug", "period", "return_condition")
    list_filter = ("is_active",)
    autocomplete_fields = ("category",)
    fields = ("category", "period", "return_condition", "note", "is_active", "updated_at")
    readonly_fields = ("updated_at",)

from . import home_promotion_admin

from . import campaign_admin
