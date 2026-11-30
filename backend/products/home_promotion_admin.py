from django import forms
from django.contrib import admin, messages
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Max
from django.http import HttpResponseBadRequest
from django.shortcuts import get_object_or_404, redirect
from django.template.response import TemplateResponse
from django.urls import path, reverse
from django.utils import timezone

from .home_promotion_models import HomePromotion, HomePromotionSettings


class CampaignForm(forms.ModelForm):
    class Meta:
        model = HomePromotion
        fields = ("title", "starts_at", "ends_at", "sort_order", "description", "show_countdown", "is_active")
        labels = {
            "title": "Aksiya nomi",
            "description": "Aksiya haqida qisqacha ma’lumot",
            "sort_order": "Ko‘rinish tartibi",
            "is_active": "Ushbu aksiyani ko‘rsatish",
        }
        help_texts = {
            "sort_order": "1 — birinchi, 2 — ikkinchi. Kichik raqam oldin chiqadi.",
            "description": "Ixtiyoriy. Mijoz kartadagi i tugmasini bosganda shu matn ochiladi.",
            "starts_at": "Boshlanishidan oldin: «Boshlanishiga qoldi».",
            "ends_at": "Boshlanganidan keyin: «Tugashiga qoldi». Tugaganda karta yashiriladi.",
        }
        widgets = {
            "title": forms.TextInput(attrs={"placeholder": "Masalan, 11.11 aksiyasi"}),
            "description": forms.Textarea(attrs={"rows": 3, "placeholder": "Aksiya shartlari yoki mijozga ko‘rsatma"}),
            "starts_at": forms.DateTimeInput(format="%Y-%m-%dT%H:%M", attrs={"type": "datetime-local", "step": "60"}),
            "ends_at": forms.DateTimeInput(format="%Y-%m-%dT%H:%M", attrs={"type": "datetime-local", "step": "60"}),
        }


class FirstPurchasesCardForm(forms.ModelForm):
    class Meta:
        model = HomePromotion
        fields = ("sort_order", "is_active")
        labels = {"sort_order": "Ko‘rinish tartibi", "is_active": "Chegirma kartasini ko‘rsatish"}
        help_texts = {"sort_order": "1 — birinchi, 2 — ikkinchi. Kichik raqam oldin chiqadi."}


@admin.register(HomePromotionSettings)
class HomePromotionSettingsAdmin(admin.ModelAdmin):
    def get_urls(self):
        return [
            path("campaign/add/", self.admin_site.admin_view(self.campaign_view), name="products_homepromotion_add"),
            path("campaign/<int:card_id>/change/", self.admin_site.admin_view(self.campaign_view), name="products_homepromotion_change"),
            path("first-purchases/", self.admin_site.admin_view(self.first_purchases_view), name="products_homepromotion_first"),
        ] + super().get_urls()

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def context(self, request, **values):
        return {
            **self.admin_site.each_context(request),
            "opts": self.model._meta,
            "title": "Bosh ekran aksiyalari",
            "dashboard_url": reverse("admin:products_homepromotionsettings_changelist"),
            **values,
        }

    def settings_for(self, request):
        settings = get_object_or_404(HomePromotionSettings, pk=1)
        if not self.has_change_permission(request, settings):
            raise PermissionDenied
        return settings

    def changelist_view(self, request, extra_context=None):
        settings = self.settings_for(request)
        if request.method == "POST":
            if request.POST.get("action") != "save_visibility":
                return HttpResponseBadRequest("Sahifa yangilandi. Sozlamalarni qayta ochib saqlang.")
            with transaction.atomic():
                settings = HomePromotionSettings.objects.select_for_update().get(pk=1)
                settings.enabled = request.POST.get("enabled") == "1"
                settings.save(update_fields=["enabled"])
                self.log_change(request, settings, "Bosh ekran aksiyalarini ko‘rsatish sozlamasi yangilandi.")
            messages.success(request, "Ko‘rsatish holati saqlandi.")
            return redirect("admin:products_homepromotionsettings_changelist")
        now = timezone.now()
        campaigns = []
        for card in settings.cards.filter(kind=HomePromotion.CAMPAIGN):
            status = "Yashirilgan"
            if card.is_active:
                status = {"upcoming": "Boshlanishi kutilmoqda", "active": "Aksiya davom etmoqda", "ended": "Tugagan", "unconfigured": "Sanalarni kiriting"}[card.phase(now)]
            campaigns.append({"card": card, "status": status})
        return TemplateResponse(request, "admin/products/home_promotions/dashboard.html", self.context(
            request, settings=settings, campaigns=campaigns,
            first_card=settings.cards.filter(kind=HomePromotion.FIRST_PURCHASES).first(),
        ))

    def change_view(self, request, object_id, form_url="", extra_context=None):
        self.settings_for(request)
        if request.method != "GET":
            return HttpResponseBadRequest("Sozlamalar soddalashtirildi. «Bosh ekran aksiyalari» sahifasini qayta oching.")
        return redirect("admin:products_homepromotionsettings_changelist")

    def campaign_view(self, request, card_id=None):
        settings = self.settings_for(request)
        if card_id is None:
            last_order = settings.cards.aggregate(value=Max("sort_order"))["value"] or 0
            card = HomePromotion(settings=settings, kind=HomePromotion.CAMPAIGN, sort_order=last_order + 1)
        else:
            card = get_object_or_404(settings.cards, pk=card_id, kind=HomePromotion.CAMPAIGN)
        return self.card_form_view(request, settings, card, CampaignForm, "Aksiya qo‘shish" if card_id is None else "Aksiyani tahrirlash")

    def first_purchases_view(self, request):
        settings = self.settings_for(request)
        card = get_object_or_404(settings.cards, kind=HomePromotion.FIRST_PURCHASES)
        return self.card_form_view(request, settings, card, FirstPurchasesCardForm, "Birinchi uchta xarid kartasi", first=True)

    def card_form_view(self, request, settings, card, form_class, title, first=False):
        form = form_class(request.POST if request.method == "POST" else None, instance=card)
        if request.method == "POST" and form.is_valid():
            with transaction.atomic():
                created = card.pk is None
                card = form.save()
                if created:
                    self.log_addition(request, card, "Taymerli aksiya qo‘shildi.")
                else:
                    self.log_change(request, card, "Aksiya kartasi sozlamalari yangilandi.")
            messages.success(request, "Sozlamalar saqlandi.")
            return redirect("admin:products_homepromotionsettings_changelist")
        return TemplateResponse(request, "admin/products/home_promotions/form.html", self.context(
            request, title=title, form=form, card=card, settings=settings, first=first,
        ))
