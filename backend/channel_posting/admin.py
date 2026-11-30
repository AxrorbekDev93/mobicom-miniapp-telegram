from django.contrib import admin
from django.http import HttpResponse, HttpResponseForbidden
from django.shortcuts import get_object_or_404, redirect
from django.middleware.csrf import get_token
from django.core import signing
from django.utils.html import format_html_join
from django.urls import path
from django.utils.html import format_html

from .models import TelegramChannel, PostingRule, PostingCursor, PostingHistory
from .services import get_preview_for_channel_rule, send_rule_now
from .schedule_fields import PostingRuleForm


@admin.register(TelegramChannel)
class TelegramChannelAdmin(admin.ModelAdmin):
    list_display = (
        "name",
        "chat_id",
        "store",
        "allow_posting",
        "min_stock_threshold",
        "cooldown_hours",
    )
    list_filter = ("allow_posting",)
    search_fields = ("name", "chat_id")
    fieldsets = (
        ("Asosiy", {
            "fields": ("name", "chat_id", "store"),
        }),
        ("Posting sozlamalari", {
            "fields": ("allow_posting", "min_stock_threshold", "cooldown_hours"),
        }),
    )


@admin.register(PostingRule)
class PostingRuleAdmin(admin.ModelAdmin):
    form = PostingRuleForm
    list_display = (
        "name",
        "source_type",
        "schedule_type",
        "schedule_overview",
        "is_active",
        "preview_link",
        "send_now_link",
    )
    list_filter = ("is_active", "source_type", "schedule_type")
    search_fields = ("name", "brand_name")
    filter_horizontal = ("channels",)

    fieldsets = (
        ("Asosiy", {
            "fields": ("name", "is_active", "channels"),
        }),
        ("Post manbasi", {
            "fields": ("source_type", "category", "brand_name"),
        }),
                ("Ishlash turi", {
            "fields": (
                "schedule_type",
                "schedule_time",
                "scheduled_slots",
                "run_on_monday",
                "run_on_tuesday",
                "run_on_wednesday",
                "run_on_thursday",
                "run_on_friday",
                "run_on_saturday",
                "run_on_sunday",
            ),
        }),
    )

    @admin.display(description="Yuborish vaqtlari")
    def schedule_overview(self, obj):
        if obj.schedule_type == "dated_times":
            return f"{len(obj.scheduled_slots)} ta vaqt belgilangan"
        return obj.schedule_time.strftime("%H:%M") if obj.schedule_time else "—"

    def get_urls(self):
        urls = super().get_urls()
        custom_urls = [
            path(
                "<int:rule_id>/preview/",
                self.admin_site.admin_view(self.preview_view),
                name="channel_posting_postingrule_preview",
            ),
            path(
                "<int:rule_id>/send-now/",
                self.admin_site.admin_view(self.send_now_view),
                name="channel_posting_postingrule_send_now",
            ),
        ]
        return custom_urls + urls

    def preview_link(self, obj):
        return format_html('<a href="{}">Preview</a>', f"{obj.id}/preview/")
    preview_link.short_description = "Preview"

    def send_now_link(self, obj):
        return format_html('<a href="{}">Jo‘natish</a>', f"{obj.id}/send-now/")
    send_now_link.short_description = "Hoziroq jo‘natish"

    def preview_view(self, request, rule_id):
        rule = get_object_or_404(PostingRule, pk=rule_id)
        from .day_product import ALBUM_SOURCES, album_settings, prepare, preview_items

        if not self.has_view_or_change_permission(request, rule):
            return HttpResponseForbidden()
        if rule.source_type in ALBUM_SOURCES:
            count, title, _, _ = album_settings(rule)
            sections, approved = [], {}
            for channel in rule.channels.filter(allow_posting=True):
                try:
                    rows, photos = prepare(channel, rule)
                except (OSError, ValueError):
                    sections.append(format_html("<h2>{}</h2><p>Rasm tayyorlashda xatolik.</p>", channel.name))
                    continue
                if len(rows) == count:
                    approved[str(channel.pk)] = [row.product_id for row in rows]
                images = format_html_join("", '<img width="220" alt="{}" src="data:image/jpeg;base64,{}">', preview_items(photos))
                sections.append(format_html("<h2>{}</h2><p>{} / {} tayyor</p>{}", channel.name, len(rows), count, images))
            form = ""
            if approved and self.has_change_permission(request, rule):
                form = format_html('<form method="post" action="../send-now/"><input type="hidden" name="csrfmiddlewaretoken" value="{}"><input type="hidden" name="approval" value="{}"><button>Hozir yuborish</button></form>', get_token(request), signing.dumps({"rule": rule.pk, "user": request.user.pk, "products": approved}))
            return HttpResponse(format_html("<h1>{}</h1>{}{}", title, format_html_join("", "{}", ((section,) for section in sections)), form))
        channels = list(rule.channels.all())

        if not channels:
            return HttpResponse("<h3>Bu qoida uchun kanal biriktirilmagan</h3>")

        html_parts = [
            "<html><head><meta charset='utf-8'><title>Preview</title></head><body style='font-family:Arial,sans-serif;padding:20px;'>"
        ]

        for channel in channels:
            preview = get_preview_for_channel_rule(channel, rule)
            html_parts.append(f"<h2 style='margin-top:30px;'>{channel}</h2>")

            if not isinstance(preview, dict):
                html_parts.append("<p>Preview tayyor emas</p><hr>")
                continue

            items = preview.get("items", [])
            reason = preview.get("reason", "")
            total = preview.get("total_candidates", 0)

            html_parts.append(f"<p><b>Jami mos mahsulotlar:</b> {total}</p>")

            if reason:
                html_parts.append(f"<p><b>Izoh:</b> {reason}</p>")

            if not items:
                html_parts.append("<p>Mahsulot topilmadi</p><hr>")
                continue

            html_parts.append("<ol>")
            for item in items:
                image_html = ""
                image_path = item.get("image_path") or ""
                image_url = item.get("image_url") or ""

                if image_url:
                    image_html = f"<div><img src='{image_url}' style='max-width:180px;max-height:180px;border:1px solid #ddd;padding:4px;'></div>"
                elif image_path:
                    image_name = image_path.split("/")[-1]
                    image_html = f"<div><small>Rasm: {image_name}</small></div>"

                html_parts.append(
                    f"<li style='margin-bottom:16px;'>"
                    f"<div><b>{item.get('name', '-')}</b></div>"
                    f"<div>SAP ID: {item.get('sap_id', '-')}</div>"
                    f"<div>Kategoriya: {item.get('category', '-')}</div>"
                    f"<div>Soni: {item.get('quantity', '-')}</div>"
                    f"<div>Store code: {item.get('store_code', '-')}</div>"
                    f"{image_html}"
                    f"</li>"
                )
            html_parts.append("</ol><hr>")

        html_parts.append("</body></html>")
        return HttpResponse("".join(html_parts))

    def send_now_view(self, request, rule_id):
        rule = get_object_or_404(PostingRule, pk=rule_id)
        if not self.has_change_permission(request, rule):
            return HttpResponseForbidden()
        from .day_product import ALBUM_SOURCES

        if rule.source_type in ALBUM_SOURCES:
            if request.method != "POST":
                return HttpResponse(format_html(
                    '<h1>{}</h1><p>Bugungi haftalik ro‘yxatdagi mahsulotlar yuboriladi. Poster preview yoki tasdiqlash talab qilinmaydi.</p>'
                    '<form method="post"><input type="hidden" name="csrfmiddlewaretoken" value="{}"><button>Hozir yuborish</button></form>',
                    rule.name, get_token(request)))
            from .day_product import send_day_product
            if not request.POST.get("approval"):
                results = send_day_product(rule)
                for result in results:
                    self.message_user(request, f"{result['channel']}: {result['status']} {result['error']}", level="success" if result["status"] == "sent" else "warning")
                return redirect(f"/admin/channel_posting/postingrule/{rule_id}/change/")

            try:
                approval = signing.loads(request.POST.get("approval", ""), max_age=900)
            except signing.BadSignature:
                return redirect("../preview/")
            if approval["rule"] != rule.pk or approval["user"] != request.user.pk:
                return HttpResponseForbidden()
            results = send_day_product(rule, approved=approval["products"])
            if not results:
                self.message_user(request, "Yuborish uchun faol kanal tanlang.", level="warning")
            for result in results:
                self.message_user(request, f"{result['channel']}: {result['status']} {result['error']}", level="success" if result["status"] == "sent" else "warning")
        else:
            send_rule_now(rule)
            self.message_user(request, "Post yuborildi.")
        return redirect(f"/admin/channel_posting/postingrule/{rule_id}/change/")



@admin.register(PostingCursor)
class PostingCursorAdmin(admin.ModelAdmin):
    list_display = ("id", "channel_display", "cursor_display", "updated_display")
    search_fields = ("id",)

    def channel_display(self, obj):
        for name in ("channel", "telegram_channel"):
            val = getattr(obj, name, None)
            if val is not None:
                return str(val)
        return "-"
    channel_display.short_description = "Kanal"

    def cursor_display(self, obj):
        for name in ("rule_key", "cursor_key", "key", "source_key"):
            val = getattr(obj, name, None)
            if val not in (None, ""):
                return str(val)
        return "-"
    cursor_display.short_description = "Cursor"

    def updated_display(self, obj):
        for name in ("updated_at", "modified_at", "created_at"):
            val = getattr(obj, name, None)
            if val is not None:
                return val
        return "-"
    updated_display.short_description = "Yangilangan"


@admin.register(PostingHistory)
class PostingHistoryAdmin(admin.ModelAdmin):
    list_display = ("id", "channel_display", "product_display", "posted_display")
    search_fields = ("id",)
    list_filter = ()

    def channel_display(self, obj):
        for name in ("channel", "telegram_channel"):
            val = getattr(obj, name, None)
            if val is not None:
                return str(val)
        return "-"
    channel_display.short_description = "Kanal"

    def product_display(self, obj):
        for name in ("product", "product_id", "sap_id", "product_sap_id", "product_name"):
            val = getattr(obj, name, None)
            if val not in (None, ""):
                return str(val)
        return "-"
    product_display.short_description = "Mahsulot"

    def posted_display(self, obj):
        for name in ("posted_at", "created_at", "sent_at"):
            val = getattr(obj, name, None)
            if val is not None:
                return val
        return "-"
    posted_display.short_description = "Post vaqti"


from . import planning_admin  # Register weekly product lists and image uploads.
