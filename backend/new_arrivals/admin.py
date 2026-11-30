from django.contrib import admin, messages
from django.shortcuts import render, redirect
from django.urls import path
from django.http import HttpResponse
import openpyxl
from django.utils import timezone

from .models import NewArrival, NewArrivalHomeSettings
from django import forms
from django.core.exceptions import PermissionDenied
from django.template.response import TemplateResponse
from django.urls import reverse
from .availability import retail_stock_product_ids, visible_new_products
from .forms import NewArrivalImportForm
from products.models import Product


class HomeDisplayForm(forms.ModelForm):
    class Meta:
        model = NewArrivalHomeSettings
        fields = ("enabled",)


@admin.register(NewArrival)
class NewArrivalAdmin(admin.ModelAdmin):
    list_display = (
        "product",
        "sap_id",
        "category",
        "status",
        "start_date",
        "end_date",
        "is_badge_active",
        "created_by",
        "created_at",
    )
    list_filter = (
        "status",
        "start_date",
        "end_date",
        "product__category",
        "created_at",
    )
    search_fields = (
        "product__name",
        "product__sap_id",
        "note",
    )
    autocomplete_fields = ("product", "created_by")
    readonly_fields = ("created_at", "updated_at")
    date_hierarchy = "created_at"
    actions = ("activate_badge", "deactivate_badge")
    change_list_template = "admin/new_arrivals/change_list.html"

    fieldsets = (
        ("Mahsulot", {
            "fields": ("product", "status")
        }),
        ("Yangilik badge muddati", {
            "fields": ("start_date", "end_date")
        }),
        ("Qo'shimcha", {
            "fields": ("note", "created_by", "created_at", "updated_at")
        }),
    )


    def get_queryset(self, request):
        # Receiving-warehouse-only drafts stay hidden until distributed.
        return super().get_queryset(request).filter(product_id__in=retail_stock_product_ids())

    def get_urls(self):
        urls = super().get_urls()
        custom_urls = [
            path("home-display/", self.admin_site.admin_view(self.home_display_view), name="new_arrivals_home_display"),
            path("import-excel/", self.admin_site.admin_view(self.import_excel_view), name="new_arrivals_newarrival_import_excel"),
            path("download-template/", self.admin_site.admin_view(self.download_template_view), name="new_arrivals_newarrival_download_template"),
        ]
        return custom_urls + urls

    def home_display_view(self, request):
        if not self.has_change_permission(request):
            raise PermissionDenied
        obj, _ = NewArrivalHomeSettings.objects.get_or_create(pk=1)
        form = HomeDisplayForm(request.POST if request.method == "POST" else None, instance=obj)
        if request.method == "POST" and form.is_valid():
            form.save()
            self.log_change(request, obj, "Bosh ekrandagi yangi mahsulotlar bo‘limining ko‘rinishi o‘zgartirildi.")
            messages.success(request, "Bosh ekran sozlamasi saqlandi.")
            return redirect("admin:new_arrivals_home_display")
        return TemplateResponse(request, "admin/new_arrivals/home_display.html", {
            **self.admin_site.each_context(request), "opts": self.model._meta,
            "title": "Yangi mahsulotlar — bosh ekran", "form": form,
            "back_url": reverse("admin:new_arrivals_newarrival_changelist"),
        })

    def download_template_view(self, request):
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = "new_arrivals"
        ws.append(["sap_id", "start_date", "end_date", "status", "note"])
        ws.append(["NB2092", "2026-06-29", "2026-07-10", "active", "Lenyes chegirma"])

        response = HttpResponse(
            content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        )
        response["Content-Disposition"] = 'attachment; filename="new_arrivals_template.xlsx"'
        wb.save(response)
        return response

    def import_excel_view(self, request):
        if request.method == "POST":
            form = NewArrivalImportForm(request.POST, request.FILES)
            if form.is_valid():
                wb = openpyxl.load_workbook(form.cleaned_data["excel_file"])
                ws = wb.active

                headers = {}
                for idx, cell in enumerate(ws[1], start=1):
                    if cell.value:
                        headers[str(cell.value).strip().lower()] = idx

                sap_col = headers.get("sap_id") or headers.get("sap id") or headers.get("sap")
                if not sap_col:
                    messages.error(request, "Excelda sap_id ustuni topilmadi.")
                    return redirect(".")

                created = updated = not_found = 0
                default_start = timezone.localdate()
                default_end = None

                for row in range(2, ws.max_row + 1):
                    sap_id = ws.cell(row=row, column=sap_col).value
                    if not sap_id:
                        continue

                    sap_id = str(sap_id).strip()

                    product = Product.objects.filter(sap_id=sap_id).first()
                    if not product:
                        not_found += 1
                        continue

                    start_date = default_start
                    end_date = default_end
                    status = NewArrival.Status.ACTIVE
                    note = ""

                    if headers.get("start_date"):
                        val = ws.cell(row=row, column=headers["start_date"]).value
                        if val:
                            start_date = val.date() if hasattr(val, "date") else val

                    if headers.get("end_date"):
                        val = ws.cell(row=row, column=headers["end_date"]).value
                        if val:
                            end_date = val.date() if hasattr(val, "date") else val

                    if headers.get("status"):
                        val = ws.cell(row=row, column=headers["status"]).value
                        if val:
                            status = str(val).strip().lower()

                    if headers.get("note"):
                        val = ws.cell(row=row, column=headers["note"]).value
                        note = str(val).strip() if val else ""

                    obj, was_created = NewArrival.objects.update_or_create(
                        product=product,
                        defaults={
                            "status": status,
                            "start_date": start_date,
                            "end_date": end_date,
                            "note": note,
                            "created_by": request.user,
                        },
                    )

                    if was_created:
                        created += 1
                    else:
                        updated += 1

                messages.success(
                    request,
                    f"Import tugadi. Qo'shildi: {created}, yangilandi: {updated}, topilmadi: {not_found}."
                )
                return redirect("..")
        else:
            form = NewArrivalImportForm()

        return render(request, "admin/new_arrivals/import_excel.html", {"form": form})


    def sap_id(self, obj):
        return getattr(obj.product, "sap_id", "-") if obj.product else "-"

    sap_id.short_description = "SAP ID"

    def category(self, obj):
        return obj.product.category if obj.product else "-"

    category.short_description = "Kategoriya"

    def is_badge_active(self, obj):
        return bool(obj.product_id and visible_new_products().filter(pk=obj.product_id).exists())

    is_badge_active.boolean = True
    is_badge_active.short_description = "Badge aktivmi?"

    def save_model(self, request, obj, form, change):
        if not obj.created_by:
            obj.created_by = request.user
        super().save_model(request, obj, form, change)

    @admin.action(description="✅ Tanlangan mahsulotlarni Yangilik sifatida aktiv qilish")
    def activate_badge(self, request, queryset):
        updated = queryset.update(
            status=NewArrival.Status.ACTIVE,
            start_date=timezone.localdate(),
        )
        self.message_user(request, f"{updated} ta mahsulot aktiv qilindi.")

    @admin.action(description="❌ Yangilik badge ni o'chirish")
    def deactivate_badge(self, request, queryset):
        updated = queryset.update(status=NewArrival.Status.EXPIRED)
        self.message_user(request, f"{updated} ta mahsulot tugatilgan holatga o'tkazildi.")

