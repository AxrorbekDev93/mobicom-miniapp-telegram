import os
import tempfile
from io import BytesIO

from django.contrib import admin, messages
from django.http import HttpResponseRedirect, HttpResponse
from django.template.response import TemplateResponse
from django.urls import path

from openpyxl import Workbook

from .forms import (
    ProductExcelImportForm,
    PriceExcelImportForm,
    StockExcelImportForm,
    PersonalSaleExcelImportForm,
    GlobalSaleExcelImportForm,
    OutletProductExcelImportForm,
)
from .models import ExcelImportLog
from imports.services.product_excel_importer import import_products_from_excel
from imports.services.price_excel_importer import import_prices_from_excel
from imports.services.stock_excel_importer import import_stocks_from_excel
from imports.services.personal_sale_excel_importer import import_personal_sales_from_excel
from imports.services.global_sale_excel_importer import import_global_sales_from_excel
from imports.services.outlet_product_excel_importer import import_outlet_products_from_excel


def build_excel_response(filename: str, headers: list, sample_rows: list):
    wb = Workbook()
    ws = wb.active
    ws.title = "Template"

    ws.append(headers)
    for row in sample_rows:
        ws.append(row)

    output = BytesIO()
    wb.save(output)
    output.seek(0)

    response = HttpResponse(
        output.read(),
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )
    response["Content-Disposition"] = f'attachment; filename="{filename}"'
    return response


@admin.register(ExcelImportLog)
class ExcelImportLogAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "import_type",
        "filename",
        "status",
        "total_rows",
        "created_count",
        "updated_count",
        "skipped_count",
        "error_count",
        "created_at",
    )
    list_filter = ("import_type", "status", "created_at")
    search_fields = ("filename", "message")
    readonly_fields = (
        "import_type",
        "filename",
        "status",
        "total_rows",
        "created_count",
        "updated_count",
        "skipped_count",
        "error_count",
        "message",
        "created_at",
    )

    change_list_template = "admin/imports/excelimportlog/change_list.html"

    def get_urls(self):
        urls = super().get_urls()
        custom_urls = [
            path("upload-products-excel/", self.admin_site.admin_view(self.upload_products_excel)),
            path("upload-prices-excel/", self.admin_site.admin_view(self.upload_prices_excel)),
            path("upload-stocks-excel/", self.admin_site.admin_view(self.upload_stocks_excel)),
            path("upload-personal-sales-excel/", self.admin_site.admin_view(self.upload_personal_sales_excel)),
            path("upload-global-sales-excel/", self.admin_site.admin_view(self.upload_global_sales_excel)),
            path("upload-outlet-products-excel/", self.admin_site.admin_view(self.upload_outlet_products_excel)),

            path("download-products-template/", self.admin_site.admin_view(self.download_products_template)),
            path("download-prices-template/", self.admin_site.admin_view(self.download_prices_template)),
            path("download-stocks-template/", self.admin_site.admin_view(self.download_stocks_template)),
            path("download-personal-sale-template/", self.admin_site.admin_view(self.download_personal_sale_template)),
            path("download-global-sale-template/", self.admin_site.admin_view(self.download_global_sale_template)),
            path("download-outlet-products-template/", self.admin_site.admin_view(self.download_outlet_products_template)),
        ]
        return custom_urls + urls

    def _handle_upload(self, request, form_class, importer_func, success_prefix):
        if request.method == "POST":
            form = form_class(request.POST, request.FILES)
            if form.is_valid():
                uploaded_file = form.cleaned_data["file"]

                if not uploaded_file.name.lower().endswith(".xlsx"):
                    self.message_user(request, "Only .xlsx files are allowed.", level=messages.ERROR)
                    return HttpResponseRedirect("../")

                with tempfile.NamedTemporaryFile(delete=False, suffix=".xlsx") as tmp:
                    for chunk in uploaded_file.chunks():
                        tmp.write(chunk)
                    temp_file_path = tmp.name

                try:
                    result = importer_func(temp_file_path)

                    if result.get("ok"):
                        self.message_user(
                            request,
                            f"{success_prefix}. Updated: {result['updated_count']}, Created: {result.get('created_count', 0)}, Himoyalangan: {result.get('skipped_count', 0)}",
                            level=messages.SUCCESS,
                        )
                    else:
                        self.message_user(
                            request,
                            f"Import finished with errors. Errors: {result.get('error_count', 0)} | {result.get('error', '')}",
                            level=messages.WARNING,
                        )
                finally:
                    if os.path.exists(temp_file_path):
                        os.remove(temp_file_path)

                return HttpResponseRedirect("../")
        else:
            form = form_class()

        return form

    def upload_products_excel(self, request):
        result = self._handle_upload(request, ProductExcelImportForm, import_products_from_excel, "Products import successful")
        if isinstance(result, HttpResponseRedirect):
            return result
        return TemplateResponse(request, "admin/imports/upload_excel.html", dict(self.admin_site.each_context(request), title="Upload Products Excel", form=result))

    def upload_prices_excel(self, request):
        result = self._handle_upload(request, PriceExcelImportForm, import_prices_from_excel, "Prices import successful")
        if isinstance(result, HttpResponseRedirect):
            return result
        return TemplateResponse(request, "admin/imports/upload_excel.html", dict(self.admin_site.each_context(request), title="Upload Prices Excel", form=result))

    def upload_stocks_excel(self, request):
        result = self._handle_upload(request, StockExcelImportForm, import_stocks_from_excel, "Stocks import successful")
        if isinstance(result, HttpResponseRedirect):
            return result
        return TemplateResponse(request, "admin/imports/upload_excel.html", dict(self.admin_site.each_context(request), title="Upload Stocks Excel", form=result))

    def upload_personal_sales_excel(self, request):
        result = self._handle_upload(request, PersonalSaleExcelImportForm, import_personal_sales_from_excel, "Personal sales import successful")
        if isinstance(result, HttpResponseRedirect):
            return result
        return TemplateResponse(request, "admin/imports/upload_excel.html", dict(self.admin_site.each_context(request), title="Upload Personal Sales Excel", form=result))

    def upload_global_sales_excel(self, request):
        result = self._handle_upload(request, GlobalSaleExcelImportForm, import_global_sales_from_excel, "Global sales import successful")
        if isinstance(result, HttpResponseRedirect):
            return result
        return TemplateResponse(request, "admin/imports/upload_excel.html", dict(self.admin_site.each_context(request), title="Upload Global Sales Excel", form=result))

    def upload_outlet_products_excel(self, request):
        result = self._handle_upload(request, OutletProductExcelImportForm, import_outlet_products_from_excel, "Outlet products import successful")
        if isinstance(result, HttpResponseRedirect):
            return result
        return TemplateResponse(request, "admin/imports/upload_excel.html", dict(self.admin_site.each_context(request), title="Upload Outlet Products Excel", form=result))

    def download_products_template(self, request):
        headers = ["sap_id", "store_code", "old_price", "new_price", "percent", "starts_at", "ends_at"]
        sample_rows = [
            ["AA0001", "31", 11000, 10000, 10, "2026-04-10", "2026-04-20"],
            ["AA0001", "55", 11000, 9500, 13, "2026-04-10", "2026-04-20"],
        ]
        return build_excel_response("products_template.xlsx", headers, sample_rows)

    def download_prices_template(self, request):
        from core.currency import default_currency
        if default_currency()=='USD':
            headers=['sap_id','price_tashkent_usd','price_tashkent_uzs','price_navoiy_usd','price_navoiy_uzs','price_viloyat_usd','price_viloyat_uzs']
            sample_rows=[['AA0001',2.38,28600,2.38,28600,2.38,28600]]
            return build_excel_response('prices_template.xlsx',headers,sample_rows)
        headers = ["sap_id", "price_tashkent", "price_navoiy", "price_viloyat"]
        sample_rows = [["AA0001", 11000, 10500, 10000], ["AA0002", 21000, 20500, 20000]]
        return build_excel_response("prices_template.xlsx", headers, sample_rows)

    def download_stocks_template(self, request):
        headers = ["sap_id", "11", "31", "40", "44", "50", "51", "55", "60", "61", "70", "77", "80", "85", "90"]
        sample_rows = [
            ["AA0001", 100, 12, 8, 0, 0, 0, 5, 0, 0, 0, 0, 0, 20, 0],
            ["AA0002", 150, 0, 0, 0, 0, 0, 5, 0, 0, 0, 0, 0, 0, 0],
        ]
        return build_excel_response("stocks_template.xlsx", headers, sample_rows)

    def download_personal_sale_template(self, request):
        headers = ["customer_sap_id", "sap_id", "old_price", "new_price", "percent", "starts_at", "ends_at"]
        sample_rows = [
            ["A001", "AA0001", 11000, 10000, 10, "2026-03-10", "2026-03-20"],
            ["A002", "AA0002", 21000, 19000, 9.5, "2026-03-10", "2026-03-20"],
        ]
        return build_excel_response("personal_sale_template.xlsx", headers, sample_rows)

    def download_global_sale_template(self, request):
        headers = ["sap_id", "old_price", "new_price", "percent", "starts_at", "ends_at"]
        sample_rows = [
            ["AA0001", 11000, 10000, 10, "2026-04-10", "2026-04-20"],
            ["AA0002", 25000, 19900, 20, "2026-04-10", "2026-04-20"],
        ]
        return build_excel_response("global_sale_template.xlsx", headers, sample_rows)

    def download_outlet_products_template(self, request):
        from core.currency import default_currency

        currency = default_currency()
        headers = ["sap_id", "product_name", "old_price", "new_price", "percent", "category", "currency"]
        prices = [(10, 8.5, 15), (25, 20, 20)] if currency == "USD" else [(100000, 85000, 15), (250000, 200000, 20)]
        sample_rows = [
            ["AA0001", "Outlet Power bank", *prices[0], "Outlet", currency],
            ["AA0002", "Outlet Airpods Pro", *prices[1], "Outlet", currency],
        ]
        return build_excel_response("outlet_products_template.xlsx", headers, sample_rows)
