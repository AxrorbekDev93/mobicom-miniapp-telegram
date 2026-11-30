from django.contrib import admin, messages
from django.http import HttpResponseRedirect
from django.shortcuts import get_object_or_404
from django.urls import path, reverse
from django.utils import timezone
from django.utils.html import format_html

from debts.models import (
    DebtAuditLog,
    DebtDispute,
    DebtImportBatch,
    DebtDailySession,
    DebtLedgerEntry,
    DebtLimit,
)

from debts.services.telegram_flow import _send_text
from debts.services.import_preview import DebtImportPreviewService
from debts.services.import_execute import DebtImportExecuteService
from debts.services.daily_session import DebtDailySessionCalculator

def _allowed_store_ids(request):
    if request.user.is_superuser:
        return None
    return list(
        request.user.store_accesses.filter(is_active=True).values_list("store_id", flat=True)
    )


class StoreRestrictedAdminMixin:
    def get_allowed_store_ids(self, request):
        return _allowed_store_ids(request)

    def filter_by_allowed_stores(self, request, qs, store_path="store_id"):
        store_ids = self.get_allowed_store_ids(request)
        if store_ids is None:
            return qs
        if not store_ids:
            return qs.none()
        return qs.filter(**{f"{store_path}__in": store_ids})


# =========================
# DEBT LIMIT
# =========================
@admin.register(DebtLimit)
class DebtLimitAdmin(StoreRestrictedAdminMixin, admin.ModelAdmin):
    list_display = ("id", "customer", "sap_id", "limit_amount_usd", "is_active")
    search_fields = ("sap_id", "customer__full_name", "customer__sap_id")
    list_filter = ("is_active",)

    def get_queryset(self, request):
        qs = super().get_queryset(request).select_related("customer")
        store_ids = self.get_allowed_store_ids(request)
        if store_ids is None:
            return qs
        if not store_ids:
            return qs.none()
        return qs.filter(customer__debt_ledger_entries__store_id__in=store_ids).distinct()


# =========================
# DISPUTE ADMIN
# =========================
@admin.register(DebtDispute)
class DebtDisputeAdmin(StoreRestrictedAdminMixin, admin.ModelAdmin):
    list_display = (
        "id",
        "ledger_entry",
        "customer",
        "store",
        "status",
        "action_buttons",
    )
    search_fields = (
        "ledger_entry__external_debt_id",
        "ledger_entry__sap_id",
        "customer__full_name",
        "customer__sap_id",
        "store__store_code",
        "store__store_name",
    )
    list_filter = ("status", "store", "created_at")

    def get_queryset(self, request):
        qs = super().get_queryset(request).select_related("ledger_entry", "customer", "store")
        return self.filter_by_allowed_stores(request, qs)

    def get_urls(self):
        urls = super().get_urls()
        custom = [
            path("<int:pk>/confirm/", self.admin_site.admin_view(self.confirm_view), name="debt_confirm"),
            path("<int:pk>/cancel/", self.admin_site.admin_view(self.cancel_view), name="debt_cancel"),
        ]
        return custom + urls

    def action_buttons(self, obj):
        confirm_url = reverse("admin:debt_confirm", args=[obj.pk])
        cancel_url = reverse("admin:debt_cancel", args=[obj.pk])

        return format_html(
            '<a style="background:#16a34a;color:white;padding:6px 10px;border-radius:8px;margin-right:5px;" href="{}">Tasdiqlash</a>'
            '<a style="background:#dc2626;color:white;padding:6px 10px;border-radius:8px;" href="{}">Bekor qilish</a>',
            confirm_url,
            cancel_url,
        )

    action_buttons.short_description = "Actions"

    def confirm_view(self, request, pk):
        qs = self.filter_by_allowed_stores(request, DebtDispute.objects.all())
        dispute = get_object_or_404(qs, pk=pk)
        entry = dispute.ledger_entry

        entry.status = DebtLedgerEntry.STATUS_CONFIRMED
        entry.save(update_fields=["status"])

        dispute.status = DebtDispute.STATUS_RESOLVED_CONFIRMED
        dispute.resolved_at = timezone.now()
        dispute.save(update_fields=["status", "resolved_at"])

        DebtAuditLog.objects.create(
            ledger_entry=entry,
            action_type=DebtAuditLog.ACTION_CONFIRMED,
            new_data={"resolved_by_admin": True},
            performed_by=request.user,
        )

        if entry.customer.telegram_id:
            _send_text(
                entry.customer.telegram_id,
                "Qarzdorlik tekshirildi va tasdiqlandi."
            )

        self.message_user(request, "Tasdiqlandi", level=messages.SUCCESS)
        return HttpResponseRedirect(reverse("admin:debts_debtdispute_changelist"))

    def cancel_view(self, request, pk):
        qs = self.filter_by_allowed_stores(request, DebtDispute.objects.all())
        dispute = get_object_or_404(qs, pk=pk)
        entry = dispute.ledger_entry

        entry.status = DebtLedgerEntry.STATUS_CANCELLED
        entry.save(update_fields=["status"])

        dispute.status = DebtDispute.STATUS_RESOLVED_CANCELLED
        dispute.resolved_at = timezone.now()
        dispute.save(update_fields=["status", "resolved_at"])

        DebtAuditLog.objects.create(
            ledger_entry=entry,
            action_type=DebtAuditLog.ACTION_CANCELLED,
            new_data={"cancelled_by_admin": True},
            performed_by=request.user,
        )

        if entry.customer.telegram_id:
            _send_text(
                entry.customer.telegram_id,
                "Qarzdorlik bekor qilindi."
            )

        self.message_user(request, "Bekor qilindi", level=messages.SUCCESS)
        return HttpResponseRedirect(reverse("admin:debts_debtdispute_changelist"))


# =========================
# LEDGER
# =========================
@admin.register(DebtLedgerEntry)
class DebtLedgerEntryAdmin(StoreRestrictedAdminMixin, admin.ModelAdmin):
    list_display = ("id", "external_debt_id", "customer", "store", "tx_type", "amount_usd", "status", "tx_date")
    search_fields = ("external_debt_id", "sap_id", "customer__full_name", "customer__sap_id", "store__store_code", "store__store_name")
    list_filter = ("status", "tx_type", "store", "tx_date")

    def get_queryset(self, request):
        qs = super().get_queryset(request).select_related("customer", "store")
        return self.filter_by_allowed_stores(request, qs)




def recalc_debt_daily_session(session):
    batches = session.batches.all()
    session.debt_files_count = batches.filter(import_type=DebtImportBatch.IMPORT_TYPE_DEBT).count()
    session.payment_files_count = batches.filter(import_type=DebtImportBatch.IMPORT_TYPE_PAYMENT).count()

    customer_ids = set()
    for batch in batches:
        rows = (batch.preview_json or {}).get("rows", [])
        for row in rows:
            payload = row.get("payload") or {}
            customer_id = payload.get("customer_id")
            if customer_id:
                customer_ids.add(customer_id)

    session.total_customers = len(customer_ids)
    session.save(update_fields=["debt_files_count", "payment_files_count", "total_customers"])


# =========================
# DAILY DEBT SESSION
# =========================
class DebtImportBatchInline(admin.TabularInline):
    model = DebtImportBatch
    extra = 0
    fields = ("id", "import_type", "status", "original_filename", "total_rows", "valid_rows", "imported_rows", "created_at")
    readonly_fields = ("id", "import_type", "status", "original_filename", "total_rows", "valid_rows", "imported_rows", "created_at")
    can_delete = False
    show_change_link = True


@admin.register(DebtDailySession)
class DebtDailySessionAdmin(admin.ModelAdmin):
    list_display = ("id", "session_date", "title", "status", "debt_files_count", "payment_files_count", "total_customers", "changed_customers_count", "created_at")
    actions = ["calculate_sessions"]
    list_filter = ("status", "session_date")
    search_fields = ("title",)
    readonly_fields = ("debt_files_count", "payment_files_count", "total_customers", "changed_customers_count", "calculated_at", "calculation_log", "created_at")
    inlines = (DebtImportBatchInline,)

    def save_model(self, request, obj, form, change):
        if not obj.created_by_id:
            obj.created_by = request.user
        super().save_model(request, obj, form, change)
        recalc_debt_daily_session(obj)

    @admin.action(description="Sessiyani hisoblash")
    def calculate_sessions(self, request, queryset):
        total_customers = 0

        for session in queryset:
            result = DebtDailySessionCalculator(session).run()
            total_customers += result.get("customers_count", 0)

        self.message_user(
            request,
            f"Hisoblash tugadi. {total_customers} customer qayta hisoblandi.",
            level=messages.SUCCESS
        )


# =========================
# IMPORT BATCH
# =========================

@admin.register(DebtImportBatch)
class DebtImportBatchAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "daily_session",
        "import_type",
        "status",
        "original_filename",
        "total_rows",
        "valid_rows",
        "duplicate_rows",
        "imported_rows",
        "created_at",
        "action_buttons",
    )

    list_filter = (
        "daily_session",
        "import_type",
        "status",
        "created_at",
    )

    search_fields = (
        "original_filename",
    )

    autocomplete_fields = ("daily_session",)

    actions = ["preview_import", "execute_import"]

    def get_urls(self):
        urls = super().get_urls()
        custom = [
            path("<int:pk>/preview/", self.admin_site.admin_view(self.preview_view), name="debt_import_preview"),
            path("<int:pk>/execute/", self.admin_site.admin_view(self.execute_view), name="debt_import_execute"),
        ]
        return custom + urls

    def action_buttons(self, obj):
        preview_url = reverse("admin:debt_import_preview", args=[obj.pk])
        execute_url = reverse("admin:debt_import_execute", args=[obj.pk])
        return format_html(
            '<a style="background:#2563eb;color:white;padding:8px 12px;border-radius:8px;margin-right:6px;" href="{}">Preview</a>'
            '<a style="background:#16a34a;color:white;padding:8px 12px;border-radius:8px;" href="{}">Import qilish</a>',
            preview_url,
            execute_url,
        )

    action_buttons.short_description = "Amallar"

    def _run_preview(self, batch):
        preview = DebtImportPreviewService(batch).preview()
        batch.preview_json = preview
        batch.total_rows = preview.get("total_rows", 0)
        batch.valid_rows = preview.get("valid_rows", 0)
        batch.invalid_rows = preview.get("invalid_rows", 0)
        batch.duplicate_rows = preview.get("duplicate_rows", 0)
        batch.imported_rows = 0
        batch.status = DebtImportBatch.STATUS_PREVIEWED if preview.get("ok") else DebtImportBatch.STATUS_FAILED
        batch.save(update_fields=[
            "preview_json", "total_rows", "valid_rows",
            "invalid_rows", "duplicate_rows", "imported_rows", "status"
        ])
        return preview

    def preview_view(self, request, pk):
        batch = get_object_or_404(DebtImportBatch, pk=pk)
        preview = self._run_preview(batch)
        if preview.get("ok"):
            self.message_user(request, f"Batch #{batch.id}: preview tayyor. Valid rows: {batch.valid_rows}", level=messages.SUCCESS)
        else:
            self.message_user(request, f"Batch #{batch.id}: preview xato: {preview.get('errors', [])}", level=messages.ERROR)
        return HttpResponseRedirect(reverse("admin:debts_debtimportbatch_changelist"))

    def execute_view(self, request, pk):
        batch = get_object_or_404(DebtImportBatch, pk=pk)

        if batch.status != DebtImportBatch.STATUS_PREVIEWED:
            preview = self._run_preview(batch)
            if not preview.get("ok"):
                self.message_user(request, f"Batch #{batch.id}: preview xato: {preview.get('errors', [])}", level=messages.ERROR)
                return HttpResponseRedirect(reverse("admin:debts_debtimportbatch_changelist"))

        result = DebtImportExecuteService(batch, user=request.user).execute()
        batch.refresh_from_db()

        errors = getattr(result, "errors", None) or []
        if batch.status == DebtImportBatch.STATUS_COMPLETED and batch.imported_rows > 0:
            self.message_user(request, f"Batch #{batch.id}: import bajarildi. {batch.imported_rows} qator import qilindi.", level=messages.SUCCESS)
        elif errors:
            self.message_user(request, f"Batch #{batch.id}: {errors}", level=messages.ERROR)
        else:
            self.message_user(request, f"Batch #{batch.id}: import bajarilmadi. Valid rows: {batch.valid_rows}, Imported rows: {batch.imported_rows}", level=messages.ERROR)

        return HttpResponseRedirect(reverse("admin:debts_debtimportbatch_changelist"))

    @admin.action(description="1) Faylni tekshirish / Preview")
    def preview_import(self, request, queryset):
        for batch in queryset:
            self._run_preview(batch)
        self.message_user(request, "Preview bajarildi.", level=messages.SUCCESS)

    @admin.action(description="2) Importni bajarish")
    def execute_import(self, request, queryset):
        for batch in queryset:
            self.execute_view(request, batch.pk)


# =========================
# AUDIT
# =========================
@admin.register(DebtAuditLog)
class DebtAuditLogAdmin(StoreRestrictedAdminMixin, admin.ModelAdmin):
    list_display = ("id", "ledger_entry", "customer_name", "store_name", "action_type", "performed_by", "created_at")
    search_fields = (
        "ledger_entry__external_debt_id",
        "ledger_entry__sap_id",
        "ledger_entry__customer__full_name",
        "ledger_entry__customer__sap_id",
        "ledger_entry__store__store_code",
        "ledger_entry__store__store_name",
    )
    list_filter = ("action_type", "ledger_entry__store", "created_at")

    def get_queryset(self, request):
        qs = super().get_queryset(request).select_related(
            "ledger_entry",
            "ledger_entry__customer",
            "ledger_entry__store",
            "performed_by",
        )
        return self.filter_by_allowed_stores(request, qs, store_path="ledger_entry__store_id")

    def customer_name(self, obj):
        if obj.ledger_entry and obj.ledger_entry.customer:
            return obj.ledger_entry.customer
        return "-"

    customer_name.short_description = "Customer"

    def store_name(self, obj):
        if obj.ledger_entry and obj.ledger_entry.store:
            return obj.ledger_entry.store
        return "-"

    store_name.short_description = "Store"









# ===== Debt admin customer name/phone display fix =====
def _debt_customer_name(obj):
    customer = getattr(obj, "customer", None)
    if customer:
        return getattr(customer, "full_name", "") or "-"
    return "-"

_debt_customer_name.short_description = "Mijoz"


def _debt_customer_phone(obj):
    customer = getattr(obj, "customer", None)
    if customer:
        return getattr(customer, "phone", "") or "-"
    return "-"

_debt_customer_phone.short_description = "Telefon"


def _dispute_debt_id(obj):
    entry = getattr(obj, "ledger_entry", None)
    if entry:
        return getattr(entry, "external_debt_id", "") or "-"
    return "-"

_dispute_debt_id.short_description = "Qarz ID"


DebtLedgerEntryAdmin.customer_name_display = staticmethod(_debt_customer_name)
DebtLedgerEntryAdmin.customer_phone_display = staticmethod(_debt_customer_phone)
DebtLedgerEntryAdmin.list_display = (
    "id",
    "external_debt_id",
    "customer_name_display",
    "customer_phone_display",
    "store",
    "tx_type",
    "amount_usd",
    "status",
    "tx_date",
)
DebtLedgerEntryAdmin.search_fields = (
    "external_debt_id",
    "sap_id",
    "customer__full_name",
    "customer__phone",
    "customer__sap_id",
    "store__store_code",
    "store__store_name",
)


DebtDisputeAdmin.debt_id_display = staticmethod(_dispute_debt_id)
DebtDisputeAdmin.customer_name_display = staticmethod(_debt_customer_name)
DebtDisputeAdmin.customer_phone_display = staticmethod(_debt_customer_phone)
DebtDisputeAdmin.list_display = (
    "id",
    "debt_id_display",
    "customer_name_display",
    "customer_phone_display",
    "store",
    "status",
    "action_buttons",
)
DebtDisputeAdmin.search_fields = (
    "ledger_entry__external_debt_id",
    "ledger_entry__sap_id",
    "customer__full_name",
    "customer__phone",
    "customer__sap_id",
    "store__store_code",
    "store__store_name",
)

# ===== Debt Analytics Dashboard =====
from datetime import timedelta
from django.core.exceptions import PermissionDenied
from django.db.models import Sum, Count, Q
from django.template.response import TemplateResponse
from stores.models import Store, StoreUserAccess


def _money(v):
    if not v:
        return "0"
    return f"{int(float(v)):,}".replace(",", " ")


def _sum_count(qs):
    a = qs.aggregate(total=Sum("amount_usd"), count=Count("id"))
    return {
        "total": _money(a["total"] or 0),
        "count": a["count"] or 0,
    }


def _build_debt_analytics_data(request=None):
    today = timezone.localdate()

    active = DebtLedgerEntry.objects.filter(
        tx_type=DebtLedgerEntry.TX_TYPE_DEBT
    ).exclude(status__in=[
        DebtLedgerEntry.STATUS_CANCELLED,
        DebtLedgerEntry.STATUS_REJECTED,
    ])

    current_store = ""
    date_from = ""
    date_to = ""

    allowed_store_ids = None

    if request and not request.user.is_superuser:
        allowed_store_ids = list(
            StoreUserAccess.objects.filter(
                user=request.user,
                is_active=True,
                store__is_active=True,
            ).values_list("store_id", flat=True)
        )
        active = active.filter(store_id__in=allowed_store_ids) if allowed_store_ids else active.none()

    if request:
        current_store = request.GET.get("store", "")
        date_from = request.GET.get("from", "")
        date_to = request.GET.get("to", "")

        if current_store:
            if request.user.is_superuser or int(current_store) in (allowed_store_ids or []):
                active = active.filter(store_id=current_store)
            else:
                active = active.none()

        if date_from:
            active = active.filter(tx_date__gte=date_from)
        if date_to:
            active = active.filter(tx_date__lte=date_to)

    pending_qs = active.filter(status=DebtLedgerEntry.STATUS_PENDING_CUSTOMER)
    over30_qs = active.filter(tx_date__lt=today - timedelta(days=30))
    overdue = active.filter(due_date__lt=today)

    by_store_raw = (
        active.values("store__store_code", "store__store_name")
        .annotate(
            total=Sum("amount_usd"),
            customers=Count("customer_id", distinct=True),
            pending=Count("id", filter=Q(status=DebtLedgerEntry.STATUS_PENDING_CUSTOMER)),
            confirmed=Count("id", filter=Q(status=DebtLedgerEntry.STATUS_CONFIRMED)),
            overdue=Count("id", filter=Q(due_date__lt=today)),
            overdue_sum=Sum("amount_usd", filter=Q(due_date__lt=today)),
            over_30=Count("id", filter=Q(tx_date__lt=today - timedelta(days=30))),
        )
        .order_by("-total")
    )

    by_store = []
    for r in by_store_raw:
        r["total"] = _money(r.get("total") or 0)
        r["overdue_sum"] = _money(r.get("overdue_sum") or 0)
        by_store.append(r)

    top_customers_raw = (
        active.values(
            "customer__full_name",
            "customer__phone",
            "customer__sap_id",
            "store__store_code",
            "store__store_name",
        )
        .annotate(total=Sum("amount_usd"))
        .order_by("-total")[:15]
    )

    top_customers = []
    for r in top_customers_raw:
        r["total"] = _money(r.get("total") or 0)
        top_customers.append(r)

    return {
        "total_debt": _money(active.aggregate(total=Sum("amount_usd"))["total"] or 0),
        "customer_count": active.values("customer_id").distinct().count(),

        "pending_count": pending_qs.count(),
        "pending_sum": _money(pending_qs.aggregate(total=Sum("amount_usd"))["total"] or 0),

        "over_30_count": over30_qs.count(),
        "over_30_sum": _money(over30_qs.aggregate(total=Sum("amount_usd"))["total"] or 0),

        "overdue_count": overdue.count(),
        "overdue_sum": _money(overdue.aggregate(total=Sum("amount_usd"))["total"] or 0),

        "by_store": by_store,
        "top_customers": top_customers,
        "stores": Store.objects.filter(is_active=True, id__in=allowed_store_ids).order_by("store_code") if (request and not request.user.is_superuser) else Store.objects.filter(is_active=True).order_by("store_code"),
        "current_store": current_store,
        "date_from": date_from,
        "date_to": date_to,

        "due_1": _sum_count(active.filter(
            due_date=today + timedelta(days=1),
        )),
        "due_5": _sum_count(active.filter(
            due_date__gt=today + timedelta(days=1),
            due_date__lte=today + timedelta(days=5),
        )),
        "due_10": _sum_count(active.filter(
            due_date__gt=today + timedelta(days=5),
            due_date__lte=today + timedelta(days=10),
        )),
        "due_20": _sum_count(active.filter(
            due_date__gt=today + timedelta(days=10),
            due_date__lte=today + timedelta(days=20),
        )),

        "overdue_1": _sum_count(overdue.filter(due_date__gte=today - timedelta(days=1))),
        "overdue_10": _sum_count(overdue.filter(due_date__lt=today - timedelta(days=1), due_date__gte=today - timedelta(days=10))),
        "overdue_30": _sum_count(overdue.filter(due_date__lt=today - timedelta(days=10), due_date__gte=today - timedelta(days=30))),
        "overdue_1m": _sum_count(overdue.filter(due_date__lt=today - timedelta(days=30), due_date__gte=today - timedelta(days=60))),
        "overdue_2m": _sum_count(overdue.filter(due_date__lt=today - timedelta(days=60), due_date__gte=today - timedelta(days=90))),
        "overdue_3m": _sum_count(overdue.filter(due_date__lt=today - timedelta(days=90), due_date__gte=today - timedelta(days=120))),
        "overdue_4m": _sum_count(overdue.filter(due_date__lt=today - timedelta(days=120), due_date__gte=today - timedelta(days=150))),
        "overdue_5m": _sum_count(overdue.filter(due_date__lt=today - timedelta(days=150), due_date__gte=today - timedelta(days=180))),
        "overdue_6m": _sum_count(overdue.filter(due_date__lt=today - timedelta(days=180), due_date__gte=today - timedelta(days=210))),
        "overdue_7m": _sum_count(overdue.filter(due_date__lt=today - timedelta(days=210), due_date__gte=today - timedelta(days=240))),
        "overdue_8m": _sum_count(overdue.filter(due_date__lt=today - timedelta(days=240), due_date__gte=today - timedelta(days=270))),
        "overdue_9m": _sum_count(overdue.filter(due_date__lt=today - timedelta(days=270), due_date__gte=today - timedelta(days=300))),
        "overdue_10m": _sum_count(overdue.filter(due_date__lt=today - timedelta(days=300), due_date__gte=today - timedelta(days=330))),
        "overdue_11m": _sum_count(overdue.filter(due_date__lt=today - timedelta(days=330), due_date__gte=today - timedelta(days=365))),
        "overdue_1y": _sum_count(overdue.filter(due_date__lt=today - timedelta(days=365), due_date__gte=today - timedelta(days=730))),
        "overdue_2y": _sum_count(overdue.filter(due_date__lt=today - timedelta(days=730), due_date__gte=today - timedelta(days=1095))),
        "overdue_3y": _sum_count(overdue.filter(due_date__lt=today - timedelta(days=1095))),
    }


def _debt_analytics_view(self, request):
    if not request.user.is_staff:
        raise PermissionDenied
    return TemplateResponse(
        request,
        "admin/debts/analytics.html",
        {"title": "Qarzdorlik analitikasi", "data": _build_debt_analytics_data(request)},
    )


_old_debt_ledger_get_urls = DebtLedgerEntryAdmin.get_urls


def _debt_ledger_get_urls(self):
    custom = [
        path("analytics/", self.admin_site.admin_view(self.analytics_view), name="debt_analytics"),
    ]
    return custom + _old_debt_ledger_get_urls(self)


DebtLedgerEntryAdmin.analytics_view = _debt_analytics_view
DebtLedgerEntryAdmin.get_urls = _debt_ledger_get_urls

