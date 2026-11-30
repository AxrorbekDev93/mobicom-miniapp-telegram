from django.contrib import admin
from django.utils import timezone

from .models import CRMImportBatch, CRMCustomerRow, CRMIssue, CRMTask, CRMComment
from .services import import_crm_excel


class CRMIssueInline(admin.TabularInline):
    model = CRMIssue
    extra = 0
    fields = (
        "issue_type",
        "status",
        "product",
        "store",
        "assigned_to",
        "deadline_at",
        "created_at",
    )
    readonly_fields = ("created_at",)
    autocomplete_fields = ("product", "store", "assigned_to")


class CRMTaskInline(admin.TabularInline):
    model = CRMTask
    extra = 0
    fields = ("title", "assigned_to", "status", "due_at", "done_at")
    autocomplete_fields = ("assigned_to",)


class CRMCommentInline(admin.TabularInline):
    model = CRMComment
    extra = 0
    fields = ("text", "file", "created_by", "created_at")
    readonly_fields = ("created_at",)
    autocomplete_fields = ("created_by",)


@admin.register(CRMImportBatch)
class CRMImportBatchAdmin(admin.ModelAdmin):

    def workspace_link(self, obj):
        return f'<a href="/admin/crm-workspace/{obj.id}/" target="_blank">Ishlash</a>'
    workspace_link.allow_tags = True

    def save_model(self, request, obj, form, change):
        if not obj.uploaded_by:
            obj.uploaded_by = request.user
        if obj.file and not obj.original_filename:
            obj.original_filename = obj.file.name.split("/")[-1]

        super().save_model(request, obj, form, change)

        if obj.file and obj.status == obj.STATUS_UPLOADED:
            import_crm_excel(obj)

    list_display = (
        "workspace_link",
        "id",
        "title",
        "status",
        "total_rows",
        "imported_rows",
        "invalid_rows",
        "uploaded_by",
        "created_at",
    )
    list_filter = ("status", "created_at")
    search_fields = ("title", "original_filename")
    readonly_fields = ("created_at",)


@admin.register(CRMCustomerRow)
class CRMCustomerRowAdmin(admin.ModelAdmin):
    def save_model(self, request, obj, form, change):
        if not obj.created_by:
            obj.created_by = request.user

        if change and not obj.responsible and not request.user.is_superuser:
            obj.responsible = request.user

        if obj.status in [obj.STATUS_CONTACTED, obj.STATUS_NO_ANSWER, obj.STATUS_PROBLEM, obj.STATUS_RESOLVED, obj.STATUS_CLOSED]:
            if not obj.last_contact_at:
                obj.last_contact_at = timezone.now()

        super().save_model(request, obj, form, change)

    list_display = (
        "sap_id",
        "customer_name",
        "phone",
        "store_name",
        "store_code",
        "region",
        "sales_2025",
        "sales_2026",
        "status",
        "segment",
        "responsible",
        "next_contact_at",
        "updated_at",
    )
    list_filter = (
        "status",
        "segment",
        "region",
        "store_code",
        "responsible",
        "created_at",
        "next_contact_at",
    )
    search_fields = (
        "sap_id",
        "customer_name",
        "phone",
        "store_name",
        "store_code",
        "note",
    )
    autocomplete_fields = ("customer", "responsible", "created_by", "import_batch")
    readonly_fields = ("created_at", "updated_at")
    inlines = [CRMIssueInline, CRMTaskInline, CRMCommentInline]


@admin.register(CRMIssue)
class CRMIssueAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "crm_row",
        "issue_type",
        "status",
        "product",
        "store",
        "assigned_to",
        "deadline_at",
        "resolved_at",
        "created_at",
    )
    list_filter = (
        "issue_type",
        "status",
        "store",
        "assigned_to",
        "deadline_at",
        "created_at",
    )
    search_fields = (
        "crm_row__sap_id",
        "crm_row__customer_name",
        "description",
        "solution_note",
        "customer_response_script",
        "product__sap_id",
        "product__name",
    )
    autocomplete_fields = (
        "crm_row",
        "customer",
        "product",
        "store",
        "assigned_to",
        "created_by",
    )
    readonly_fields = ("created_at", "updated_at")


@admin.register(CRMTask)
class CRMTaskAdmin(admin.ModelAdmin):
    list_display = ("title", "crm_row", "issue", "assigned_to", "status", "due_at", "done_at", "created_at")
    list_filter = ("status", "assigned_to", "due_at", "created_at")
    search_fields = ("title", "description", "crm_row__sap_id", "crm_row__customer_name")
    autocomplete_fields = ("crm_row", "issue", "assigned_to", "created_by")
    readonly_fields = ("created_at",)


@admin.register(CRMComment)
class CRMCommentAdmin(admin.ModelAdmin):
    list_display = ("crm_row", "issue", "created_by", "created_at")
    list_filter = ("created_at", "created_by")
    search_fields = ("text", "crm_row__sap_id", "crm_row__customer_name")
    autocomplete_fields = ("crm_row", "issue", "created_by")
    readonly_fields = ("created_at",)
