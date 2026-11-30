from core.currency import display, convert, amount_expr
from debts.services.customer_debt import calculate_customer_debt, get_customer_limit, get_customer_debt_status_short, get_customer_debt_status_full, get_customer_debt_transactions
from django.contrib import admin
from django.utils.html import format_html
from django.db.models import Sum, Count, Max

from .forms import CustomerAdminForm
from .models import Customer, CustomerLog
from orders.models import Order
from stores.models import StoreUserAccess


@admin.register(CustomerLog)
class CustomerLogAdmin(admin.ModelAdmin):
    list_display = (
        "id", "customer", "action_type", "field_name",
        "old_value", "new_value", "changed_by", "created_at",
    )
    search_fields = (
        "customer__full_name", "customer__sap_id", "field_name",
        "old_value", "new_value", "note",
    )
    list_filter = ("action_type", "created_at")
    readonly_fields = (
        "customer", "action_type", "field_name", "old_value",
        "new_value", "note", "changed_by", "created_at",
    )

    def has_add_permission(self, request):
        return False


class CustomerLogInline(admin.TabularInline):
    model = CustomerLog
    extra = 0
    can_delete = False
    verbose_name_plural = "Timeline / loglar"
    fields = ("created_at", "action_type", "field_name", "old_value", "new_value", "changed_by")
    readonly_fields = fields
    show_change_link = False
    max_num = 0

    def has_add_permission(self, request, obj=None):
        return False

    def get_queryset(self, request):
        return super().get_queryset(request).order_by("-created_at")


class CustomerOrderInline(admin.TabularInline):
    model = Order
    extra = 0
    can_delete = False
    verbose_name_plural = "Buyurtmalar tarixi"
    fields = ("order_number", "status_badge", "total_qty", "amount_badge", "created_at", "open_order")
    readonly_fields = fields
    show_change_link = False
    max_num = 0

    def status_badge(self, obj):
        color_map = {
            "new": "#2563eb",
            "confirmed": "#16a34a",
            "processing": "#d97706",
            "shipped": "#7c3aed",
            "completed": "#059669",
            "cancelled": "#dc2626",
        }
        color = color_map.get(obj.status, "#475569")
        return format_html(
            '<span style="display:inline-flex;align-items:center;justify-content:center;'
            'padding:5px 10px;border-radius:999px;background:{}18;color:{};font-weight:700;">{}</span>',
            color, color, obj.status.capitalize()
        )
    status_badge.short_description = "Status"

    def amount_badge(self, obj):
        return format_html(
            '<span style="display:inline-flex;align-items:center;justify-content:center;'
            'padding:5px 10px;border-radius:10px;background:rgba(15,23,42,.06);font-weight:700;">{}</span>',
            display(convert(obj.total_amount or 0,obj.currency))
        )
    amount_badge.short_description = "Summa"

    def open_order(self, obj):
        return format_html(
            '<a href="/admin/orders/order/{}/change/" '
            'style="display:inline-flex;align-items:center;justify-content:center;'
            'padding:7px 12px;border-radius:10px;text-decoration:none;font-weight:700;'
            'border:1px solid rgba(59,130,246,.30);background:rgba(59,130,246,.08);">Ochish</a>',
            obj.id
        )
    open_order.short_description = "Order"

    def has_add_permission(self, request, obj=None):
        return False

    def get_queryset(self, request):
        return super().get_queryset(request).order_by("-created_at")


from .first_purchase_admin import FirstPurchaseCustomerMixin
from django.utils import timezone
from django.utils.html import format_html
from core.admin_list import ListPagerMixin, UzDateFieldListFilter, time_ago, titled_filter

CUSTOMER_STATUS_COLORS = {"approved": "#70e000", "pending": "#eda100", "rejected": "#e34948", "blocked": "#6b7280"}
# "Tasdiqlangan" looks exactly like the orders "Tasdiqlangan" status (orders/admin.py ORDER_STATUS_COLORS / ORDER_STATUS_TEXT).
CUSTOMER_STATUS_TEXT = {"approved": "#3d7a00"}
CUSTOMER_STATUS_LABELS = {"approved": "Tasdiqlangan", "pending": "Kutilmoqda", "rejected": "Rad etilgan", "blocked": "Bloklangan"}

@admin.register(Customer)
class CustomerAdmin(ListPagerMixin, FirstPurchaseCustomerMixin, admin.ModelAdmin):
    form = CustomerAdminForm

    list_display = ("customer_col", "store_col", "phone_col", "debt_col", "status_col", "created_col")
    list_display_links = ("customer_col",)
    search_fields = ("=id", "full_name", "phone", "sap_id", "telegram_id", "store_name", "store_code")
    search_help_text = "Ism, telefon, SAP kodi, do\u2018kon nomi yoki kodi bo\u2018yicha"
    list_filter = (
        ("region", titled_filter(admin.ChoicesFieldListFilter, "hudud")),
        ("status", titled_filter(admin.ChoicesFieldListFilter, "holat")),
        ("is_active", titled_filter(admin.BooleanFieldListFilter, "faol")),
        ("created_at", UzDateFieldListFilter),
        ("price_type", titled_filter(admin.ChoicesFieldListFilter, "narx turi")),
    )
    list_filter_sheet = True
    list_per_page = 10
    ordering = ("-created_at",)
    list_after_template = "admin/customers/customer/list_after.html"
    pager_noun = "ta mijoz"
    inlines = [CustomerLogInline, CustomerOrderInline]

    readonly_fields = (
        "created_at", "updated_at", "first_purchase_panel", "loyalty_account_present",
         "customer_kpis", "logs_more_link", "orders_more_link", "debt_panel", "miniapp_activity_panel",
        "store_name", "store_code",
    )

    fieldsets = (
        ("Birinchi 3 xarid — 3%", {"fields": ("first_purchase_panel",)}),
        ("Asosiy ma'lumotlar", {
            "fields": (
                ("telegram_id", "full_name"),
                ("phone", "status", "is_active"),
                                                ("customer_kpis", "loyalty_account_present"),
            )
        }),
        ("Smartup / SAP", {
            "fields": (
                ("smartup_name", "smartup_id"),
                ("sap_name", "sap_id"),
            )
        }),
        ("Biriktirish", {
            "fields": (
                ("store_select", "region"),
                ("store_name", "store_code"),
                ("price_type", "personal_discount_percent"),
            )
        }),
        ("Sana", {
            "fields": (
                ("created_at", "updated_at"),
            )
        }),
        ("Qarzdorlik", {
            "fields": (
                ("debt_panel",),
                ("miniapp_activity_panel",),
            )
        }),
        ("Qo'shimcha", {
            "fields": (
                ("logs_more_link", "orders_more_link"),
            )
        }),
    )


    @admin.display(description="Loyalty account", boolean=True)
    def loyalty_account_present(self,obj):
        from loyalty.models import LoyaltyAccount
        return bool(obj.pk and LoyaltyAccount.objects.filter(customer_id=obj.pk).exists())

    def get_allowed_store_codes(self, request):
        if request.user.is_superuser:
            return None
        return list(
            StoreUserAccess.objects.filter(
                user=request.user,
                is_active=True,
                store__is_active=True,
            ).values_list("store__store_code", flat=True)
        )

    def get_queryset(self, request):
        qs = super().get_queryset(request)
        store_codes = self.get_allowed_store_codes(request)
        if store_codes is None:
            return qs
        if not store_codes:
            return qs.none()
        return qs.filter(store_code__in=store_codes)

    def customer_kpis(self, obj):
        if not obj.pk:
            return "-"

        stats = obj.orders.aggregate(
            total_orders=Count("id"),
            total_amount=Sum(amount_expr('total_amount','currency')),
            last_order=Max("created_at"),
        )
        total_orders = stats.get("total_orders") or 0
        total_amount = stats.get("total_amount") or 0
        last_order = stats.get("last_order")
        last_order_text = last_order.strftime("%d.%m.%Y %H:%M") if last_order else "—"

        return format_html(
            """
            <div class="customer-kpi-grid">
              <div class="customer-kpi-card">
                <div class="customer-kpi-label">Jami buyurtma</div>
                <div class="customer-kpi-value">{}</div>
              </div>
              <div class="customer-kpi-card">
                <div class="customer-kpi-label">Jami xarid</div>
                <div class="customer-kpi-value">{}</div>
              </div>
              <div class="customer-kpi-card">
                <div class="customer-kpi-label">Oxirgi buyurtma</div>
                <div class="customer-kpi-value small">{}</div>
              </div>
            </div>
            """,
            total_orders,
            display(total_amount),
            last_order_text,
        )
    customer_kpis.short_description = "Qisqa statistika"

    def logs_more_link(self, obj):
        if not obj.pk:
            return "-"
        return format_html(
            '<a class="customer-more-link" href="/admin/customers/customerlog/?customer__id__exact={}">'
            'Barcha loglarni ko‘rish</a>',
            obj.id
        )
    logs_more_link.short_description = "Loglar"

    def orders_more_link(self, obj):
        if not obj.pk:
            return "-"
        return format_html(
            '<a class="customer-more-link" href="/admin/orders/order/?customer__id__exact={}">'
            'Barcha buyurtmalarni ko‘rish</a>',
            obj.id
        )
    orders_more_link.short_description = "Buyurtmalar"

    def save_model(self, request, obj, form, change):
        # Force-save profile fields directly from POST.
        try:
            with open("/tmp/customer_admin_post_debug.log", "a") as f:
                f.write("\n--- CUSTOMER SAVE DEBUG ---\n")
                f.write(f"OBJ_ID={getattr(obj, 'pk', None)}\n")
                for key in ["full_name", "sap_id", "phone", "telegram_id", "status", "region", "price_type", "personal_discount_percent", "store_select"]:
                    f.write(f"{key}={request.POST.getlist(key)}\n")
                f.write(f"OBJ_BEFORE full_name={getattr(obj, 'full_name', None)} sap_id={getattr(obj, 'sap_id', None)}\n")
        except Exception as e:
            pass

        # Custom admin template JS sababli form.cleaned_data ba'zida eski qiymatni ushlab qolmoqda.
        if change and obj.pk and request.method == "POST":
            for field in ["full_name", "phone", "sap_id", "telegram_id", "status", "region", "price_type", "personal_discount_percent"]:
                values = request.POST.getlist(field)
                clean_values = [str(v).strip() for v in values if str(v).strip() != ""]
                if clean_values:
                    setattr(obj, field, clean_values[-1])

            active_values = request.POST.getlist("is_active")
            if active_values:
                obj.is_active = True

            store_id = request.POST.get("store_select")
            if store_id:
                try:
                    from stores.models import Store
                    store = Store.objects.filter(pk=store_id).first()
                    if store:
                        obj.store_name = store.store_name
                        obj.store_code = str(store.store_code)
                        # Narx region qo'lda tanlanadi; store tanlanganda ustidan bosilmaydi.
                        if not getattr(obj, "region", None) and getattr(store, "region", None):
                            obj.region = store.region
                except Exception:
                    pass

        changed_fields = {}
        if change and obj.pk:
            old = Customer.objects.get(pk=obj.pk)
            tracked = ["store_name", "store_code", "region", "price_type", "status", "sap_id", "full_name", "phone"]
            for field in tracked:
                old_val = getattr(old, field, "")
                new_val = getattr(obj, field, "")
                if old_val != new_val:
                    changed_fields[field] = (old_val, new_val)

        super().save_model(request, obj, form, change)

        if not change:
            CustomerLog.objects.create(
                customer=obj,
                action_type="created",
                note="Customer created from admin",
                changed_by=request.user if request.user.is_authenticated else None,
            )
        else:
            for field, (old_val, new_val) in changed_fields.items():
                action_type = "updated"
                if field in ("store_name", "store_code"):
                    action_type = "store_changed"
                elif field == "region":
                    action_type = "region_changed"
                elif field == "price_type":
                    action_type = "price_type_changed"
                elif field == "status":
                    action_type = "status_changed"

                CustomerLog.objects.create(
                    customer=obj,
                    action_type=action_type,
                    field_name=field,
                    old_value=str(old_val or ""),
                    new_value=str(new_val or ""),
                    changed_by=request.user if request.user.is_authenticated else None,
                )

    def debt_total(self, obj):
        return f"{calculate_customer_debt(obj):.2f}"

    def debt_limit(self, obj):
        return f"{get_customer_limit(obj):.2f}"

    def debt_status(self, obj):
        return get_customer_debt_status_short(obj)

    # --- list columns (same visual language as the orders list) -------------------
    def _debt_info(self, obj):
        """Debt, limit and 'can take goods on credit' flag; cached per row (used by two columns)."""
        if not hasattr(obj, "_mobi_debt"):
            obj._mobi_debt = (calculate_customer_debt(obj), get_customer_limit(obj),
                              "Mumkin" in get_customer_debt_status_short(obj))
        return obj._mobi_debt

    @admin.display(description="Mijoz", ordering="full_name")
    def customer_col(self, obj):
        name = (obj.full_name or obj.store_name or "—").strip()
        initials = "".join(w[0] for w in name.split()[:2]).upper() or "—"
        ok = self._debt_info(obj)[2]
        return format_html('<span class="ol-who"><span class="ol-av">{}</span><span class="ol-who-text">'
                           '<span class="ol-name">{} <span class="cl-credit {}">{}</span></span><span class="ol-sub">#{}</span></span></span>',
                           initials, name, "ok" if ok else "no", "Mumkin" if ok else "Blok", obj.pk)

    @admin.display(description="Do‘kon", ordering="store_name")
    def store_col(self, obj):
        sub = " · ".join(x for x in [obj.store_code or "", obj.get_region_display() if obj.region else "",
                                            obj.get_price_type_display() if getattr(obj, "price_type", "") else ""] if x)
        return format_html('<span class="ol-name">{}</span><span class="ol-sub">{}</span>', obj.store_name or "—", sub)

    @admin.display(description="Telefon", ordering="phone")
    def phone_col(self, obj):
        return format_html('<span class="ol-date">{}</span><span class="ol-sub">SAP: {}</span>', obj.phone or "—", obj.sap_id or "—")

    @admin.display(description="Qarzdorlik")
    def debt_col(self, obj):
        debt, limit, _ok = self._debt_info(obj)
        return format_html('<span class="ol-amt">{}</span><span class="ol-sub">limit {}</span>', f"{debt:,.2f}", f"{limit:,.2f}")

    @admin.display(description="Holat", ordering="status")
    def status_col(self, obj):
        color = CUSTOMER_STATUS_COLORS.get(obj.status, "#738092")
        label = CUSTOMER_STATUS_LABELS.get(obj.status, obj.get_status_display())
        inactive = format_html('<span class="ol-arch">Nofaol</span>') if not obj.is_active else ""
        text = CUSTOMER_STATUS_TEXT.get(obj.status, f"color-mix(in srgb,{color} 72%,#000)")
        return format_html('<span class="ol-pill" style="--c:{};color:{}">{}</span>{}', color, text, label, inactive)

    @admin.display(description="Sana", ordering="created_at")
    def created_col(self, obj):
        local = timezone.localtime(obj.created_at)
        return format_html('<span class="ol-date">{}</span><span class="ol-sub">{}</span>', local.strftime("%d.%m.%Y \u00b7 %H:%M"), time_ago(obj.created_at))




    def change_view(self, request, object_id, form_url="", extra_context=None):
        extra_context = extra_context or {}
        try:
            obj = self.get_object(request, object_id)
            extra_context["miniapp_activity_html"] = self.miniapp_activity_panel(obj) if obj else ""
        except Exception:
            extra_context["miniapp_activity_html"] = ""
        return super().change_view(request, object_id, form_url, extra_context=extra_context)


    def miniapp_activity_panel(self, obj):
        if not obj or not obj.pk:
            return "-"

        from collections import Counter
        from django.utils import timezone
        from django.utils.html import escape, format_html
        from tracking.models import MiniAppSession, MiniAppEvent
        from products.models import Product

        useful_types = ["product_view", "add_to_cart", "order_created"]

        sessions_qs = MiniAppSession.objects.filter(customer=obj).order_by("-last_seen_at")
        sessions = list(sessions_qs[:15])

        events = list(
            MiniAppEvent.objects
            .filter(customer=obj, event_type__in=useful_types)
            .order_by("-created_at")[:80]
        )

        product_events = [e for e in events if getattr(e, "product_sap_id", None)]
        sap_ids = [e.product_sap_id for e in product_events if e.product_sap_id]

        product_map = {
            p.sap_id: p.name
            for p in Product.objects.filter(sap_id__in=set(sap_ids)).only("sap_id", "name")
        }

        total_sessions = sessions_qs.count()
        total_views = MiniAppEvent.objects.filter(customer=obj, event_type="product_view").count()
        total_cart = MiniAppEvent.objects.filter(customer=obj, event_type="add_to_cart").count()
        total_orders = MiniAppEvent.objects.filter(customer=obj, event_type="order_created").count()
        last_session = sessions_qs.first()

        product_counter = Counter()
        for e in MiniAppEvent.objects.filter(customer=obj, event_type="product_view").exclude(product_sap_id__isnull=True).exclude(product_sap_id=""):
            product_counter[e.product_sap_id] += 1

        top_sap_ids = [sap for sap, count in product_counter.most_common(5)]
        top_product_map = {
            p.sap_id: p.name
            for p in Product.objects.filter(sap_id__in=set(top_sap_ids)).only("sap_id", "name")
        }

        def dt(v, short=False):
            if not v:
                return "-"
            try:
                local = timezone.localtime(v)
                return local.strftime("%d.%m %H:%M") if short else local.strftime("%d.%m.%Y %H:%M")
            except Exception:
                return str(v)

        def duration(sec):
            if not sec:
                return "0 min"
            sec = int(sec)
            minutes = sec // 60
            if minutes < 1:
                return "1 min"
            if minutes < 60:
                return f"{minutes} min"
            hours = minutes // 60
            mins = minutes % 60
            if hours > 8:
                return f"{hours} soat+"
            return f"{hours} soat {mins} min" if mins else f"{hours} soat"

        def result_badge(ss):
            if (ss.order_created_count or 0) > 0:
                return '<span style="color:#166534;background:#dcfce7;display:inline-flex;align-items:center;justify-content:center;min-width:96px;min-height:32px;text-align:center;padding:6px 12px;border-radius:999px;font-weight:700;line-height:1.2;white-space:nowrap;">Buyurtma</span>'
            if (ss.add_to_cart_count or 0) > 0:
                return '<span style="color:#92400e;background:#fef3c7;display:inline-flex;align-items:center;justify-content:center;min-width:96px;min-height:32px;text-align:center;padding:6px 12px;border-radius:999px;font-weight:700;line-height:1.2;white-space:nowrap;">Savat</span>'
            if (ss.product_views_count or 0) > 0:
                return '<span style="color:#1d4ed8;background:#dbeafe;display:inline-flex;align-items:center;justify-content:center;min-width:96px;min-height:32px;text-align:center;padding:6px 12px;border-radius:999px;font-weight:700;line-height:1.2;white-space:nowrap;">Ko‘rgan</span>'
            return '<span style="color:#64748b;background:#f1f5f9;display:inline-flex;align-items:center;justify-content:center;min-width:96px;min-height:32px;text-align:center;padding:6px 12px;border-radius:999px;font-weight:700;line-height:1.2;white-space:nowrap;">Kirish</span>'

        interest_label = "Past faollik"
        interest_style = "color:#475569;background:#f1f5f9;"
        if total_orders > 0:
            interest_label = "Issiq mijoz"
            interest_style = "color:#166534;background:#dcfce7;"
        elif total_cart > 0:
            interest_label = "Qiziqish yuqori"
            interest_style = "color:#92400e;background:#fef3c7;"
        elif total_views >= 10:
            interest_label = "Kuzatmoqda"
            interest_style = "color:#1d4ed8;background:#dbeafe;"

        session_rows = []
        for ss in sessions:
            session_rows.append(
                f"<tr>"
                f"<td>{dt(ss.started_at, True)}</td>"
                f"<td>{dt(ss.last_seen_at, True)}</td>"
                f"<td>{duration(ss.duration_seconds)}</td>"
                f"<td>{ss.product_views_count or 0}</td>"
                f"<td>{ss.add_to_cart_count or 0}</td>"
                f"<td>{ss.order_created_count or 0}</td>"
                f"<td>{result_badge(ss)}</td>"
                f"</tr>"
            )
        if not session_rows:
            session_rows.append("<tr><td colspan='7' style='color:#64748b;'>Sessionlar yo‘q</td></tr>")

        event_names = {
            "product_view": "Mahsulot ko‘rdi",
            "add_to_cart": "Savatga qo‘shdi",
            "order_created": "Buyurtma berdi",
        }
        event_badges = {
            "product_view": "👀",
            "add_to_cart": "🛒",
            "order_created": "✅",
        }

        event_rows = []
        for e in events:
            sap = getattr(e, "product_sap_id", None) or "-"
            product_name = product_map.get(sap, "-") if sap != "-" else "-"
            event_rows.append(
                f"<tr>"
                f"<td>{dt(e.created_at, True)}</td>"
                f"<td>{event_badges.get(e.event_type, '')} {event_names.get(e.event_type, e.event_type)}</td>"
                f"<td><b>{escape(product_name)}</b><br><span style='color:#94a3b8;font-size:12px;'>{escape(sap)}</span></td>"
                f"</tr>"
            )
        if not event_rows:
            event_rows.append("<tr><td colspan='3' style='color:#64748b;'>Foydali harakatlar yo‘q</td></tr>")

        top_rows = []
        for sap, count in product_counter.most_common(5):
            name = top_product_map.get(sap, "-")
            top_rows.append(
                f"<tr>"
                f"<td><b>{escape(name)}</b><br><span style='color:#94a3b8;font-size:12px;'>{escape(sap)}</span></td>"
                f"<td>{count} marta</td>"
                f"</tr>"
            )
        if not top_rows:
            top_rows.append("<tr><td colspan='2' style='color:#64748b;'>Ko‘rilgan mahsulotlar yo‘q</td></tr>")

        return format_html("""
        <div id="mcMiniAppActivityPanel" data-cp-section="miniapp" style="padding:20px;border-radius:20px;background:#fff;border:1px solid #e5e7eb;">
          <div style="display:flex;align-items:center;justify-content:space-between;margin-bottom:18px;">
            <h2 style="margin:0;font-size:22px;font-weight:800;color:#0f172a;">Mini App faolligi</h2>
            <span style="{}padding:7px 12px;border-radius:999px;font-weight:800;">{}</span>
          </div>

          <div style="display:grid;grid-template-columns:repeat(5,minmax(130px,1fr));gap:12px;margin-bottom:24px;">
            <div style="padding:14px;border-radius:16px;background:#f8fafc;"><div style="color:#64748b;font-weight:700;">Oxirgi kirish</div><div style="font-weight:800;">{}</div></div>
            <div style="padding:14px;border-radius:16px;background:#f8fafc;"><div style="color:#64748b;font-weight:700;">Jami session</div><div style="font-weight:800;">{} ta</div></div>
            <div style="padding:14px;border-radius:16px;background:#f8fafc;"><div style="color:#64748b;font-weight:700;">Ko‘rilgan mahsulot</div><div style="font-weight:800;">{} ta</div></div>
            <div style="padding:14px;border-radius:16px;background:#f8fafc;"><div style="color:#64748b;font-weight:700;">Savatga qo‘shilgan</div><div style="font-weight:800;">{} ta</div></div>
            <div style="padding:14px;border-radius:16px;background:#f8fafc;"><div style="color:#64748b;font-weight:700;">Buyurtmalar</div><div style="font-weight:800;">{} ta</div></div>
          </div>

          <h3 style="margin:0 0 10px;font-size:17px;font-weight:800;color:#0f172a;">Top ko‘rilgan mahsulotlar</h3>
          <table style="width:100%;border-collapse:separate;border-spacing:0 6px;margin-bottom:26px;">
            <thead><tr><th>Mahsulot</th><th>Ko‘rilgan</th></tr></thead>
            <tbody>{}</tbody>
          </table>

          <h3 style="margin:0 0 10px;font-size:17px;font-weight:800;color:#0f172a;">Sessionlar</h3>
          <table style="width:100%;border-collapse:separate;border-spacing:0 6px;margin-bottom:26px;">
            <thead><tr><th>Kirgan</th><th>Oxirgi aktivlik</th><th>Davomiylik</th><th>Ko‘rgan</th><th>Savat</th><th>Buyurtma</th><th style="width:150px;min-width:150px;">Natija</th></tr></thead>
            <tbody>{}</tbody>
          </table>

          <h3 style="margin:0 0 10px;font-size:17px;font-weight:800;color:#0f172a;">Foydali harakatlar</h3>
          <table style="width:100%;border-collapse:collapse;">
            <thead><tr><th>Vaqt</th><th>Harakat</th><th>Mahsulot</th></tr></thead>
            <tbody>{}</tbody>
          </table>
        </div>
        """, interest_style, interest_label, dt(last_session.last_seen_at if last_session else None), total_sessions, total_views, total_cart, total_orders, format_html("".join(top_rows)), format_html("".join(session_rows)), format_html("".join(event_rows)))

    miniapp_activity_panel.short_description = "Mini App faolligi"


    def debt_panel(self, obj):
        if not getattr(obj, "pk", None):
            return "-"

        from django.utils.html import format_html
        from debts.services.customer_debt import (
            calculate_customer_debt,
            get_customer_limit,
            get_customer_debt_status_full,
            get_customer_debt_transactions,
        )

        debt = calculate_customer_debt(obj)
        limit = get_customer_limit(obj)
        status = get_customer_debt_status_full(obj)
        txs = get_customer_debt_transactions(obj, limit=20)

        rows = []
        for tx in txs:
            is_payment = tx.tx_type == "payment"
            tx_type = "To‘lov" if is_payment else "Qarz"
            badge_class = "payment" if is_payment else "debt"
            store_name = (
                getattr(tx.store, "name", None)
                or getattr(tx.store, "store_name", None)
                or getattr(tx.store, "store_code", "-")
            )
            tx_date = tx.tx_date.strftime("%d.%m.%Y") if hasattr(tx.tx_date, "strftime") else str(tx.tx_date)
            tx_status = {
                "confirmed": "Tasdiqlangan",
                "pending_customer": "Kutilmoqda",
                "rejected": "Inkor qilingan",
                "cancelled": "Bekor qilingan",
                "edited": "Tahrirlangan",
            }.get(tx.status, tx.status)

            rows.append(
                f"<tr>"
                f"<td>{tx_date}</td>"
                f"<td><span class='mc-debt-badge {badge_class}'>{tx_type}</span></td>"
                f"<td>{tx.amount_usd} USD</td>"
                f"<td>{store_name}</td>"
                f"<td>{tx_status}</td>"
                f"<td>{tx.external_debt_id}</td>"
                f"</tr>"
            )

        if not rows:
            rows.append("<tr><td colspan='6'>Tranzaksiya yo‘q</td></tr>")

        return format_html(
            """
            <div id="mcDebtPanel">
              <div class="mc-debt-kpis">
                <div class="mc-debt-card">
                  <div class="mc-debt-label">Joriy qarz</div>
                  <div class="mc-debt-value">{}</div>
                  <div class="mc-debt-unit">USD</div>
                </div>
                <div class="mc-debt-card">
                  <div class="mc-debt-label">Limit</div>
                  <div class="mc-debt-value">{}</div>
                  <div class="mc-debt-unit">USD</div>
                </div>
                <div class="mc-debt-card">
                  <div class="mc-debt-label">Status</div>
                  <div class="mc-debt-status">{}</div>
                </div>
              </div>

              <div class="mc-debt-title">Oxirgi tranzaksiyalar</div>
              <div class="mc-debt-table-wrap">
                <table class="mc-debt-table">
                  <thead>
                    <tr>
                      <th>Sana</th>
                      <th>Turi</th>
                      <th>Summa</th>
                      <th>Do‘kon</th>
                      <th>Status</th>
                      <th>Debt ID</th>
                    </tr>
                  </thead>
                  <tbody>{}</tbody>
                </table>
              </div>
            </div>
            """,
            f"{debt:.2f}",
            f"{limit:.2f}",
            status,
            format_html("".join(rows)),
        )
        debt = calculate_customer_debt(obj)
        limit = get_customer_limit(obj)
        debt_str = f"{debt:.2f}"
        limit_str = f"{limit:.2f}"
        status = get_customer_debt_status_full(obj)
        txs = get_customer_debt_transactions(obj, limit=10)

        rows = []
        for tx in txs:
            tx_type = "Qarz" if tx.tx_type == "debt" else ("To'lov" if tx.tx_type == "payment" else "Tuzatish")
            store_name = (
                getattr(tx.store, "name", None)
                or getattr(tx.store, "store_name", None)
                or getattr(tx.store, "store_code", "-")
            )
            tx_date = tx.tx_date.strftime("%d.%m.%Y") if hasattr(tx.tx_date, "strftime") else str(tx.tx_date)
            tx_status = {
                "confirmed": "Tasdiqlangan",
                "pending_customer": "Kutilmoqda",
                "rejected": "Inkor qilingan",
                "cancelled": "Bekor qilingan",
            }.get(tx.status, tx.status)

            rows.append(
                f"<tr>"
                f"<td style='padding:10px 12px;border-bottom:1px solid #e5e7eb;'>{tx_date}</td>"
                f"<td style='padding:10px 12px;border-bottom:1px solid #e5e7eb;'>{tx_type}</td>"
                f"<td style='padding:10px 12px;border-bottom:1px solid #e5e7eb;'>{tx.amount_usd}</td>"
                f"<td style='padding:10px 12px;border-bottom:1px solid #e5e7eb;'>{store_name}</td>"
                f"<td style='padding:10px 12px;border-bottom:1px solid #e5e7eb;'>{tx_status}</td>"
                f"</tr>"
            )

        if not rows:
            rows.append("<tr><td colspan='5' style='padding:14px 12px;'>Tranzaksiya yo‘q</td></tr>")

        return format_html(
            """
            <div style="width:100%;max-width:none;background:#fff;border:1px solid #e5e7eb;border-radius:18px;padding:20px;box-sizing:border-box;">
                <div style="display:grid;grid-template-columns:repeat(3,minmax(220px,1fr));gap:16px;margin-bottom:20px;width:100%;">
                    <div style="border:1px solid #e5e7eb;border-radius:14px;padding:18px;min-height:120px;">
                        <div style="font-size:12px;color:#64748b;margin-bottom:8px;letter-spacing:.04em;">JORIY QARZ</div>
                        <div style="font-size:42px;font-weight:800;line-height:1;">{}</div>
                        <div style="font-size:16px;font-weight:700;margin-top:6px;color:#475569;">USD</div>
                    </div>
                    <div style="border:1px solid #e5e7eb;border-radius:14px;padding:18px;min-height:120px;">
                        <div style="font-size:12px;color:#64748b;margin-bottom:8px;letter-spacing:.04em;">LIMIT</div>
                        <div style="font-size:42px;font-weight:800;line-height:1;">{}</div>
                        <div style="font-size:16px;font-weight:700;margin-top:6px;color:#475569;">USD</div>
                    </div>
                    <div style="border:1px solid #e5e7eb;border-radius:14px;padding:18px;min-height:120px;">
                        <div style="font-size:12px;color:#64748b;margin-bottom:8px;letter-spacing:.04em;">STATUS</div>
                        <div style="font-size:28px;font-weight:800;line-height:1.25;">{}</div>
                    </div>
                </div>

                <div style="font-size:18px;font-weight:800;margin-bottom:12px;">Oxirgi tranzaksiyalar</div>
                <div style="width:100%;overflow-x:auto;">
                    <table style="width:100%;min-width:900px;border-collapse:collapse;">
                        <thead>
                            <tr>
                                <th style="text-align:left;padding:10px 12px;border-bottom:1px solid #cbd5e1;">Sana</th>
                                <th style="text-align:left;padding:10px 12px;border-bottom:1px solid #cbd5e1;">Turi</th>
                                <th style="text-align:left;padding:10px 12px;border-bottom:1px solid #cbd5e1;">Summa</th>
                                <th style="text-align:left;padding:10px 12px;border-bottom:1px solid #cbd5e1;">Do'kon</th>
                                <th style="text-align:left;padding:10px 12px;border-bottom:1px solid #cbd5e1;">Status</th>
                            </tr>
                        </thead>
                        <tbody>{}</tbody>
                    </table>
                </div>
            </div>
            """,
            debt_str,
            limit_str,
            status,
            format_html("".join(rows)),
        )


from . import first_purchase_admin  # noqa: F401

from django.conf import settings
from .first_purchase_navigation import install_first_purchase_navigation
install_first_purchase_navigation(getattr(settings, "UNFOLD", {}))

from . import offline_admin

from .ordering_admin import install_navigation as install_ordering_navigation
install_ordering_navigation(getattr(settings, 'UNFOLD', {}))
