from registrations.deep_links import continuation_url
import logging
import requests
from django.conf import settings
from django.contrib import admin, messages
from django.core.exceptions import ValidationError
from django.utils import timezone

from customers.models import Customer, CustomerLog
from .models import PendingRegistration
from core.admin_advanced_filters import AdvancedAdminFilterMixin
from django.urls import path, reverse
from django.shortcuts import redirect, get_object_or_404
from django.utils.html import format_html

logger = logging.getLogger(__name__)


def send_telegram_message(chat_id: int, text: str, with_webapp: bool = False, telegram_id=None):
    token = getattr(settings, "TELEGRAM_BOT_TOKEN", "")
    webapp_url = continuation_url(telegram_id or chat_id) if with_webapp else ""

    if not token or not chat_id:
        logger.warning("TG SEND SKIPPED token/chat_id missing chat_id=%s", chat_id)
        return

    payload = {
        "chat_id": chat_id,
        "text": text,
    }

    if with_webapp:
        payload["reply_markup"] = {
            "inline_keyboard": [[
                {
                    "text": "Mini Appni ochish",
                    "web_app": {"url": webapp_url}
                }
            ]]
        }

    url = f"https://api.telegram.org/bot{token}/sendMessage"

    try:
        r = requests.post(url, json=payload, timeout=20)
        logger.warning("TG SEND STATUS=%s BODY=%s", r.status_code, r.text[:500])
    except Exception as e:
        logger.exception("TG SEND ERROR: %s", e)


def set_if_exists(obj, field_name, value):
    if hasattr(obj, field_name):
        setattr(obj, field_name, value)


def build_unique_sap_id(base_value: str) -> str:
    value = (base_value or "").strip()
    if not value:
        return ""

    if not Customer.objects.filter(sap_id=value).exists():
        return value

    suffix = 2
    while True:
        candidate = f"{value}-{suffix}"
        if not Customer.objects.filter(sap_id=candidate).exists():
            return candidate
        suffix += 1


def sync_registration_to_customer(reg, request=None):
    if not reg.assigned_store:
        raise ValidationError("Approve qilishdan oldin Assigned store ni tanlang.")
    if not reg.assigned_region:
        raise ValidationError("Approve qilishdan oldin Assigned region ni tanlang.")
    if not reg.assigned_price_type:
        raise ValidationError("Approve qilishdan oldin Assigned price type ni tanlang.")

    customer = Customer.objects.filter(telegram_id=reg.telegram_id).first()
    if not customer:
        customer = Customer()

    set_if_exists(customer, "telegram_id", reg.telegram_id)
    set_if_exists(customer, "full_name", reg.full_name)
    set_if_exists(customer, "name", reg.full_name)
    set_if_exists(customer, "phone", reg.phone)

    region_map = {
        "toshkent": "tashkent",
        "navoiy": "navoiy",
        "viloyat": "viloyat",
    }
    customer.region = region_map.get(reg.assigned_region, "viloyat")

    if hasattr(customer, "store"):
        customer.store = reg.assigned_store

    store_code = getattr(reg.assigned_store, "store_code", "") or ""
    store_name = (
        getattr(reg.assigned_store, "name", "")
        or getattr(reg.assigned_store, "store_name", "")
        or str(reg.assigned_store)
    )

    set_if_exists(customer, "store_code", store_code)
    set_if_exists(customer, "store_name", store_name)
    customer.price_type = reg.assigned_price_type or "regular"

    if hasattr(customer, "sap_id"):
        current_sap = getattr(customer, "sap_id", "") or ""
        if reg.sap_id:
            desired = reg.sap_id.strip()
            if current_sap != desired:
                customer.sap_id = build_unique_sap_id(desired)
        elif not current_sap:
            customer.sap_id = build_unique_sap_id(f"TG{reg.telegram_id}")

    if hasattr(customer, "is_active"):
        customer.is_active = True
    if hasattr(customer, "approved"):
        customer.approved = True
    if hasattr(customer, "is_approved"):
        customer.is_approved = True
    if hasattr(customer, "status"):
        try:
            customer.status = "approved"
        except Exception:
            pass

    customer.save()

    CustomerLog.objects.create(
        customer=customer,
        action_type="approved",
        note=f"Pending registration approved. Store={customer.store_code or '-'}, Region={customer.region or '-'}, PriceType={getattr(customer, 'price_type', '') or '-'}",
        changed_by=request.user if request and hasattr(request, "user") and request.user.is_authenticated else None,
    )

    return customer


@admin.register(PendingRegistration)
class PendingRegistrationAdmin(AdvancedAdminFilterMixin, admin.ModelAdmin):

    # PendingRegistrationAdmin CHANGE FORM TEMPLATE START
    change_form_template = "admin/custom_change_form.html"
    # PendingRegistrationAdmin CHANGE FORM TEMPLATE END


    # PendingRegistrationAdmin MEDIA START
    class Media:
        css = {
            "all": ("admin_custom/admin_ui.css",)
        }
    # PendingRegistrationAdmin MEDIA END

        # PendingRegistrationAdmin ADVANCED FILTER START
    change_list_template = "admin/advanced_change_list.html"
    advanced_filter_title = "Pending bo'yicha kengaytirilgan qidiruv"
    advanced_filter_fields = [
        {"name": "id", "label": "ID", "lookup": "id", "type": "int"},
        {"name": "full_name", "label": "Mijoz ismi", "lookup": "full_name__icontains", "type": "text"},
        {"name": "shop_address", "label": "Do'kon / manzil", "lookup": "shop_address__icontains", "type": "text"},
        {"name": "store_code", "label": "Store code", "lookup": "assigned_store__store_code", "type": "int"},
        {"name": "sap_id", "label": "SAP ID", "lookup": "sap_id__icontains", "type": "text"},
        {"name": "assigned_region", "label": "Region", "lookup": "assigned_region__icontains", "type": "text"},
        {
            "name": "status",
            "label": "Status",
            "lookup": "status__iexact",
            "type": "select",
            "options": [
                {"value": "pending", "label": "Pending"},
                {"value": "approved", "label": "Approved"},
                {"value": "rejected", "label": "Rejected"},
                
            ],
        },
    ]
    # PendingRegistrationAdmin ADVANCED FILTER END
    list_display = (
        "id",
        "telegram_id",
        "full_name",
        "phone",
        "shop_address",
        "assigned_store",
        "assigned_region",
        "assigned_price_type",
        "sap_id",
        "current_step",
        "status",
        "not_found_row_action",
        "created_at",
    )
    actions = [
        "send_not_found_to_selected",
        "send_registration_reminder_to_selected",
    ]

    list_filter = ("status", "current_step", "assigned_region", "assigned_price_type", "created_at")
    search_fields = (
        "telegram_id",
        "full_name",
        "phone",
        "shop_address",
        "sap_id",
        "assigned_region",
    )

    def get_queryset(self, request):
        qs = super().get_queryset(request)
        return qs.filter(status="pending")

    readonly_fields = ("created_at", "updated_at", "approved_at", "rejected_at", "not_found_action_button")

    fieldsets = (
        ("Client data", {
            "fields": (
                "telegram_id",
                "chat_id",
                "full_name",
                "phone",
                "shop_address",
                "current_step",
                "status",
                "admin_note",
                "not_found_action_button",
            )
        }),
        ("Admin assignment", {
            "fields": (
                "assigned_store",
                "assigned_region",
                "assigned_price_type",
                "sap_id",
                "approved_at",
                "rejected_at",
            )
        }),
        ("Timestamps", {
            "fields": ("created_at", "updated_at")
        }),
    )


    def get_urls(self):
        urls = super().get_urls()
        custom_urls = [
            path(
                "<path:object_id>/mark-not-found/",
                self.admin_site.admin_view(self.mark_not_found_view),
                name="registrations_pendingregistration_mark_not_found",
            ),
            path(
                "<path:object_id>/send-registration-reminder/",
                self.admin_site.admin_view(self.send_registration_reminder_view),
                name="registrations_pendingregistration_send_registration_reminder",
            ),
        ]
        return custom_urls + urls

    def _not_found_message_text(self):
        return (
            "Hurmatli mijoz,\n\n"
            "Sizning ma’lumotlaringizni tizimda aniqlay olmadik.\n\n"
            "Buyurtma berish funksiyasidan foydalanish uchun iltimos quyidagi raqamga murojaat qiling:\n"
            "📞 +998 78 113 63 63\n\n"
            "Operatorlarimiz sizga tezda yordam beradi."
        )

    def _registration_reminder_message_text(self):
        return (
            "Hoziroq /start ni bosib ro‘yhatdan o‘tishni davom ettiring "
            "va 3 ta xaridingiz uchun 3% chegirmaga ega bo‘ling!"
        )

    def not_found_row_action(self, obj):
        if not obj or not obj.pk:
            return "-"
        not_found_url = reverse("admin:registrations_pendingregistration_mark_not_found", args=[obj.pk])
        reminder_url = reverse("admin:registrations_pendingregistration_send_registration_reminder", args=[obj.pk])
        return format_html(
            '<a class="button" href="{}" style="background:#dc3545;color:#fff;padding:6px 10px;border-radius:6px;text-decoration:none;white-space:nowrap;margin-right:6px;">Ma&#39;lumot topilmadi</a>'
            '<a class="button" href="{}" style="background:#16a34a;color:#fff;padding:6px 10px;border-radius:6px;text-decoration:none;white-space:nowrap;">Ro‘yhatdan o‘tmagan</a>',
            not_found_url,
            reminder_url,
        )
    not_found_row_action.short_description = "Topilmadi"

    def not_found_action_button(self, obj):
        if not obj or not obj.pk:
            return "-"
        not_found_url = reverse("admin:registrations_pendingregistration_mark_not_found", args=[obj.pk])
        reminder_url = reverse("admin:registrations_pendingregistration_send_registration_reminder", args=[obj.pk])
        return format_html(
            '<a class="button" href="{}" style="background:#dc3545;color:#fff;padding:8px 12px;border-radius:6px;text-decoration:none;margin-right:8px;">Ma&#39;lumot topilmadi</a>'
            '<a class="button" href="{}" style="background:#16a34a;color:#fff;padding:8px 12px;border-radius:6px;text-decoration:none;">Ro‘yhatdan o‘tmagan</a>',
            not_found_url,
            reminder_url,
        )
    not_found_action_button.short_description = "Mijozga xabar"

    def mark_not_found_view(self, request, object_id):
        obj = get_object_or_404(PendingRegistration, pk=object_id)

        send_telegram_message(
            obj.chat_id or obj.telegram_id,
            self._not_found_message_text(),
            with_webapp=False,
        )

        timestamp = timezone.now().strftime("%Y-%m-%d %H:%M:%S")
        prefix = f"[TOPILMADI XABARI YUBORILDI] {timestamp}"
        current_note = (obj.admin_note or "").strip()

        if prefix not in current_note:
            obj.admin_note = f"{prefix}\n{current_note}".strip()
            obj.save(update_fields=["admin_note", "updated_at"])

        self.message_user(
            request,
            "Mijozga ma’lumot topilmadi xabari yuborildi.",
            level=messages.WARNING,
        )

        return redirect(
            request.META.get("HTTP_REFERER")
            or reverse("admin:registrations_pendingregistration_change", args=[obj.pk])
        )

    def send_registration_reminder_view(self, request, object_id):
        obj = get_object_or_404(PendingRegistration, pk=object_id)

        send_telegram_message(
            obj.chat_id or obj.telegram_id,
            self._registration_reminder_message_text(),
            with_webapp=False,
        )

        timestamp = timezone.now().strftime("%Y-%m-%d %H:%M:%S")
        prefix = f"[RO‘YXATDAN O‘TISH ESLATMASI YUBORILDI] {timestamp}"
        current_note = (obj.admin_note or "").strip()

        obj.admin_note = f"{prefix}\n{current_note}".strip()
        obj.save(update_fields=["admin_note", "updated_at"])

        self.message_user(
            request,
            "Mijozga ro‘yxatdan o‘tishni davom ettirish xabari yuborildi.",
            level=messages.SUCCESS,
        )

        return redirect(
            request.META.get("HTTP_REFERER")
            or reverse("admin:registrations_pendingregistration_change", args=[obj.pk])
        )

    @admin.action(description="Tanlanganlarga Ma'lumot topilmadi xabarini yuborish")
    def send_not_found_to_selected(self, request, queryset):
        sent = 0
        skipped = 0

        for obj in queryset:
            target_chat_id = obj.chat_id or obj.telegram_id
            if not target_chat_id:
                skipped += 1
                continue

            send_telegram_message(
                target_chat_id,
                self._not_found_message_text(),
                with_webapp=False,
            )

            timestamp = timezone.now().strftime("%Y-%m-%d %H:%M:%S")
            prefix = f"[MA'LUMOT TOPILMADI XABARI YUBORILDI] {timestamp}"
            current_note = (obj.admin_note or "").strip()
            obj.admin_note = f"{prefix}\n{current_note}".strip()
            obj.save(update_fields=["admin_note", "updated_at"])
            sent += 1

        self.message_user(
            request,
            f"Ma'lumot topilmadi xabari yuborildi: {sent} ta. O'tkazib yuborildi: {skipped} ta.",
            level=messages.SUCCESS,
        )

    @admin.action(description="Tanlanganlarga Ro'yhatdan o'tmagan xabarini yuborish")
    def send_registration_reminder_to_selected(self, request, queryset):
        sent = 0
        skipped = 0

        for obj in queryset:
            target_chat_id = obj.chat_id or obj.telegram_id
            if not target_chat_id:
                skipped += 1
                continue

            send_telegram_message(
                target_chat_id,
                self._registration_reminder_message_text(),
                with_webapp=False,
            )

            timestamp = timezone.now().strftime("%Y-%m-%d %H:%M:%S")
            prefix = f"[RO'YXATDAN O'TISH ESLATMASI YUBORILDI] {timestamp}"
            current_note = (obj.admin_note or "").strip()
            obj.admin_note = f"{prefix}\n{current_note}".strip()
            obj.save(update_fields=["admin_note", "updated_at"])
            sent += 1

        self.message_user(
            request,
            f"Ro'yhatdan o'tmagan xabari yuborildi: {sent} ta. O'tkazib yuborildi: {skipped} ta.",
            level=messages.SUCCESS,
        )

    def save_model(self, request, obj, form, change):
        previous_status = None
        if change and obj.pk:
            previous_status = PendingRegistration.objects.get(pk=obj.pk).status

        if obj.status == "approved":
            customer = sync_registration_to_customer(obj)
            obj.approved_at = timezone.now()
            obj.rejected_at = None
            super().save_model(request, obj, form, change)

            client_name = obj.full_name or "Hurmatli mijoz"
            send_telegram_message(
                obj.chat_id or obj.telegram_id,
                f"{client_name}, ro'yhatdan o'tdingiz sizga birinchi 3ta xaridingiz uchun 3% dan chegirma taqdim qilindi!",
                with_webapp=True,
                telegram_id=obj.telegram_id,
            )

            if previous_status != "approved":
                self.message_user(request, "Registration approved va Customer yaratildi/yangilandi.", level=messages.SUCCESS)
            return

        if obj.status == "rejected":
            obj.rejected_at = timezone.now()
            super().save_model(request, obj, form, change)
            send_telegram_message(
                obj.chat_id or obj.telegram_id,
                "Ro'yhatdan o'tish so'rovingiz hozircha tasdiqlanmadi. Batafsil ma'lumot uchun admin bilan bog'laning.",
                with_webapp=False,
            )
            if previous_status != "rejected":
                self.message_user(request, "Registration rejected qilindi.", level=messages.WARNING)
            return

        super().save_model(request, obj, form, change)
