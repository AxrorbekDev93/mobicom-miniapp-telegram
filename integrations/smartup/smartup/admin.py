from django.contrib import admin
from .models import (SmartupOrderSync, SmartupOrderItemSnapshot, SmartupSyncAttempt,
                     SmartupStoreMapping, SmartupOrderItemComparison)


class ReadOnlyAdmin(admin.ModelAdmin):
    actions = None

    def get_readonly_fields(self, request, obj=None):
        return tuple(field.name for field in self.model._meta.fields)

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


class ReadOnlyInline(admin.TabularInline):
    extra = 0
    can_delete = False

    def get_readonly_fields(self, request, obj=None):
        return tuple(field.name for field in self.model._meta.fields)

    def has_add_permission(self, request, obj=None):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


class SnapshotInline(ReadOnlyInline):
    model = SmartupOrderItemSnapshot


class AttemptInline(ReadOnlyInline):
    model = SmartupSyncAttempt


@admin.register(SmartupOrderSync)
class SmartupOrderSyncAdmin(ReadOnlyAdmin):
    list_display = ("mini_app_order_number", "status", "smartup_order_id", "attempt_count",
                    "last_error_message", "created_at", "synced_at", "compare_after",
                    "stores_display", "customer_display", "price_display", "stock_display", "payload_validated_at")
    list_filter = ("status", "created_at", "synced_at")
    search_fields = ("mini_app_order_number", "smartup_order_id")
    ordering = ("-created_at",)
    inlines = (SnapshotInline, AttemptInline)

    @admin.display(description="Filial")
    def stores_display(self, obj):
        return ", ".join(sorted(set(obj.original_items.values_list("store_code", flat=True))))

    @admin.display(description="Mijoz")
    def customer_display(self, obj):
        return str(obj.source_order.customer)

    @admin.display(description="Narx mosligi")
    def price_display(self, obj):
        matched = (obj.validation_report or {}).get("price_match")
        return "Mos" if matched is True else "Mos emas" if matched is False else "Tekshirilmagan"

    @admin.display(description="Qoldiq holati")
    def stock_display(self, obj):
        sufficient = (obj.validation_report or {}).get("stock_ok")
        return "Yetarli" if sufficient is True else "Yetarli emas" if sufficient is False else "Tekshirilmagan"

    def get_queryset(self, request):
        return super().get_queryset(request).select_related("order__customer", "parent__order__customer").prefetch_related("original_items")


@admin.register(SmartupSyncAttempt)
class SmartupSyncAttemptAdmin(ReadOnlyAdmin):
    list_display = ("sync", "number", "outcome", "error_message", "started_at", "finished_at")
    list_filter = ("outcome",)
    search_fields = ("sync__mini_app_order_number",)


@admin.register(SmartupOrderItemSnapshot)
class SmartupOrderItemSnapshotAdmin(ReadOnlyAdmin):
    list_display = ("sync", "product_sap_id", "product_name", "store_code", "quantity", "line_total")
    search_fields = ("sync__mini_app_order_number", "product_sap_id", "store_code")


@admin.register(SmartupStoreMapping)
class SmartupStoreMappingAdmin(admin.ModelAdmin):
    list_display = ("store", "smartup_workplace_code", "smartup_warehouse_code",
                    "smartup_representative_code", "is_active")
    list_filter = ("is_active",)
    search_fields = ("store__store_code", "smartup_workplace_code", "smartup_warehouse_code")


@admin.register(SmartupOrderItemComparison)
class SmartupOrderItemComparisonAdmin(ReadOnlyAdmin):
    list_display = ("sync", "product_identifier", "store_code", "original_quantity",
                    "final_quantity", "difference", "change_type")
    list_filter = ("change_type",)

from .models import SmartupCustomerMapping, SmartupArchiveSnapshot


@admin.register(SmartupCustomerMapping)
class SmartupCustomerMappingAdmin(admin.ModelAdmin):
    list_display = ("customer", "smartup_person_id", "smartup_name", "verified_at", "is_active")
    search_fields = ("customer__sap_id", "smartup_person_id")
    list_filter = ("is_active",)


@admin.register(SmartupArchiveSnapshot)
class SmartupArchiveSnapshotAdmin(ReadOnlyAdmin):
    list_display = ("sync", "smartup_order_id", "captured_at", "quantity_policy")



from .models import SmartupSentSnapshot

@admin.register(SmartupSentSnapshot)
class SmartupSentSnapshotAdmin(ReadOnlyAdmin):
    list_display = ("sync", "attempt_number", "payload_hash", "created_at")


from .models import SmartupReconciliation, SmartupCorrection, SmartupReconciliationEvent


@admin.register(SmartupReconciliation)
class SmartupReconciliationAdmin(ReadOnlyAdmin):
    list_display = ('deal_id', 'sync', 'state', 'archive_check_attempt', 'next_check_at', 'last_error')
    list_filter = ('state',)
    search_fields = ('deal_id', 'sync__mini_app_order_number')


@admin.register(SmartupCorrection)
class SmartupCorrectionAdmin(ReadOnlyAdmin):
    list_display = ('correction_id', 'order', 'correction_type', 'refund_amount', 'status', 'loyalty_transaction_id')
    list_filter = ('status', 'correction_type')
    search_fields = ('order__order_number', 'reconciliation__deal_id', 'idempotency_key')


@admin.register(SmartupReconciliationEvent)
class SmartupReconciliationEventAdmin(ReadOnlyAdmin):
    list_display = ('reconciliation', 'event', 'created_at', 'notification_pending', 'notified_at')
    list_filter = ('event', 'notification_pending')
