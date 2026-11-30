import uuid
from datetime import timedelta

from django import forms
from django.contrib import admin, messages
from django.contrib.admin.models import LogEntry, CHANGE
from django.contrib.contenttypes.models import ContentType
from django.db import transaction
from django.http import HttpResponseForbidden
from django.shortcuts import get_object_or_404, redirect
from django.template.response import TemplateResponse
from django.urls import path, reverse
from django.utils import timezone
from django.utils.html import format_html

from products.models import Product
from .models import WeeklyPostPlan, PlannedProduct
from .planning import ensure_weekly_plans


class ProductImageForm(forms.Form):
    image = forms.ImageField(label="Yangi mahsulot rasmi", help_text="JPG, PNG yoki WebP. 15 MB gacha. Rasm Mini App’da ham yangilanadi.")

    def clean_image(self):
        image = self.cleaned_data["image"]
        if image.size > 15 * 1024 * 1024:
            raise forms.ValidationError("Rasm 15 MB dan katta bo‘lmasin.")
        if image.image.format not in {"JPEG", "PNG", "WEBP"}:
            raise forms.ValidationError("JPG, PNG yoki WebP rasm yuklang.")
        return image


class PlanWindowFilter(admin.SimpleListFilter):
    title = "Davr"
    parameter_name = "window"

    def lookups(self, request, model_admin):
        return [("week", "Kelgusi 7 kun"), ("all", "Barcha sanalar")]

    def queryset(self, request, queryset):
        if self.value() != "all":
            prefix = "plan__" if queryset.model is PlannedProduct else ""
            return queryset.filter(**{prefix + "date__gte": timezone.localdate(), prefix + "date__lte": timezone.localdate() + timedelta(days=6)})
        return queryset


@admin.register(WeeklyPostPlan)
class WeeklyPostPlanAdmin(admin.ModelAdmin):
    list_display = ("date", "channel", "rule", "send_mode", "product_list", "readiness", "sent_at", "last_error")
    list_filter = (PlanWindowFilter, "rule", "channel")
    date_hierarchy = "date"
    readonly_fields = ("date", "channel", "rule", "target_count", "sent_at", "history", "last_error", "created_at")
    actions = None
    list_select_related = ("channel", "rule")
    change_list_template = "admin/channel_posting/weeklypostplan/change_list.html"

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def get_urls(self):
        return [path("fill-week/", self.admin_site.admin_view(self.fill_week), name="channel_posting_fill_week")] + super().get_urls()

    def fill_week(self, request):
        if request.method != "POST" or not self.has_change_permission(request):
            return HttpResponseForbidden()
        count = ensure_weekly_plans()
        self.message_user(request, f"{count} ta yangi kunlik ro‘yxat yaratildi. Mavjud tanlovlar saqlandi.")
        return redirect("admin:channel_posting_weeklypostplan_changelist")

    @admin.display(description="Yuborish")
    def send_mode(self, obj):
        return "Qo‘lda" if obj.rule.schedule_type == "manual" else str(obj.rule.schedule_time or "Vaqt belgilanmagan")

    @admin.display(description="Mahsulotlar / rasm")
    def product_list(self, obj):
        url = reverse("admin:channel_posting_plannedproduct_changelist")
        return format_html('<a href="{}?plan__id__exact={}&window=all">{} ta mahsulot — rasmlarni almashtirish</a>', url, obj.pk, obj.items.count())

    @admin.display(description="Holat")
    def readiness(self, obj):
        if obj.sent_at:
            return "Yuborilgan"
        count = obj.items.count()
        return f"{count}/{obj.target_count}" + (f" — {obj.target_count-count} ta yetishmaydi" if count < obj.target_count else " — tanlangan")


@admin.register(PlannedProduct)
class PlannedProductAdmin(admin.ModelAdmin):
    list_display = ("post_date", "post_type", "post_channel", "product", "current_image", "image_upload")
    list_filter = (PlanWindowFilter, "plan__rule", "plan__channel", "plan__date")
    search_fields = ("product__name", "product__sap_id")
    list_select_related = ("plan", "plan__rule", "plan__channel", "product")
    readonly_fields = ("plan", "product", "position")
    actions = None
    list_per_page = 50

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def get_urls(self):
        return [path("<int:item_id>/image/", self.admin_site.admin_view(self.upload_image), name="channel_posting_plannedproduct_image")] + super().get_urls()

    @admin.display(description="Sana", ordering="plan__date")
    def post_date(self, obj):
        return obj.plan.date

    @admin.display(description="Post turi")
    def post_type(self, obj):
        return obj.plan.rule

    @admin.display(description="Kanal")
    def post_channel(self, obj):
        return obj.plan.channel

    @admin.display(description="Hozirgi rasm")
    def current_image(self, obj):
        if obj.product.image:
            return format_html('<img src="{}" style="width:90px;height:90px;object-fit:contain" alt="{}">', obj.product.image.url, obj.product.name)
        return "Rasm yo‘q"

    @admin.display(description="Rasm")
    def image_upload(self, obj):
        return format_html('<a href="{}">Rasmni almashtirish</a>', reverse("admin:channel_posting_plannedproduct_image", args=[obj.pk]))

    def upload_image(self, request, item_id):
        item = get_object_or_404(self.get_queryset(request), pk=item_id)
        if not self.has_change_permission(request, item) or not request.user.has_perm("products.change_product"):
            return HttpResponseForbidden()
        form = ProductImageForm(request.POST or None, request.FILES or None)
        if request.method == "POST" and form.is_valid():
            upload = form.cleaned_data["image"]
            extension = {"JPEG": ".jpg", "PNG": ".png", "WEBP": ".webp"}[upload.image.format]
            with transaction.atomic():
                product = Product.objects.select_for_update().get(pk=item.product_id)
                # Unique storage path invalidates browser/CDN caches. Keep old image for rollback.
                product.image.save("post-" + uuid.uuid4().hex + extension, upload, save=False)
                product.save(update_fields=["image", "updated_at"])
                LogEntry.objects.log_action(user_id=request.user.pk, content_type_id=ContentType.objects.get_for_model(Product).pk,
                    object_id=product.pk, object_repr=str(product), action_flag=CHANGE,
                    change_message="Haftalik post mahsulotlari orqali asosiy rasm yangilandi.")
            self.message_user(request, "Rasm saqlandi. Mini App va shu mahsulot qatnashgan barcha postlar yangi rasmdan foydalanadi.", messages.SUCCESS)
            return redirect(reverse("admin:channel_posting_plannedproduct_changelist") + f"?plan__id__exact={item.plan_id}&window=all")
        return TemplateResponse(request, "admin/channel_posting/plannedproduct/image.html", {
            **self.admin_site.each_context(request), "title": "Mahsulot rasmini almashtirish", "item": item,
            "product": item.product, "form": form, "opts": self.model._meta,
        })


# Add the feature to the existing SMM section without changing its other links.
from django.conf import settings
from django.urls import reverse_lazy
for section in getattr(settings, "UNFOLD", {}).get("SIDEBAR", {}).get("navigation", []):
    if str(section.get("title", "")) == "SMM":
        section["items"].insert(0, {
            "title": "Haftalik post mahsulotlari", "icon": "photo_library",
            "link": reverse_lazy("admin:channel_posting_weeklypostplan_changelist"),
            "permission": lambda request: request.user.is_active and request.user.has_perm("channel_posting.view_weeklypostplan"),
        })
        break
