from io import BytesIO
from zipfile import ZipFile, BadZipFile

from django import forms
from django.contrib import messages
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.http import HttpResponse, HttpResponseRedirect
from django.template.response import TemplateResponse
from django.urls import path, reverse
from django.utils import timezone
from openpyxl import Workbook, load_workbook

from .models import Product


class ProductConfigForm(forms.Form):
    file = forms.FileField(label='Excel fayl', widget=forms.ClearableFileInput(attrs={'accept': '.xlsx'}))

    def clean_file(self):
        upload = self.cleaned_data['file']
        if not upload.name.lower().endswith('.xlsx') or upload.size > 5 * 1024 * 1024:
            raise ValidationError('5 MB gacha bo‘lgan .xlsx fayl yuklang.')
        return upload


def read_config_rows(upload):
    payload = upload.read()
    try:
        with ZipFile(BytesIO(payload)) as archive:
            if sum(info.file_size for info in archive.infolist()) > 30 * 1024 * 1024:
                raise ValueError('Excel faylining ochilgan hajmi juda katta.')
    except BadZipFile as exc:
        raise ValueError('Excel faylini o‘qib bo‘lmadi. .xlsx fayl yuklang.') from exc
    try:
        book = load_workbook(BytesIO(payload), read_only=True, data_only=False)
    except Exception as exc:
        raise ValueError('Excel faylini o‘qib bo‘lmadi. .xlsx fayl yuklang.') from exc
    try:
        sheet = book.active
        if sheet is None:
            raise ValueError('Excel faylida jadval yo‘q.')
        sheet.reset_dimensions()
        rows = sheet.iter_rows()
        headers = [str(c.value or '').strip().lower() for c in next(rows, ())]
        while headers and not headers[-1]:
            headers.pop()
        if headers not in (['smartup_id', 'name', 'description'], ['sap_id', 'name', 'description']):
            raise ValueError('Ustunlar: smartup_id, name, description. Birinchi ustun sap_id deb nomlansa ham bo‘ladi.')
        result = {}
        for number, row in enumerate(rows, 2):
            if number > 10001:
                raise ValueError('Bir faylda ko‘pi bilan 10 000 qator bo‘lsin.')
            if not any(c.value is not None and str(c.value).strip() for c in row):
                continue
            if any(c.data_type == 'f' or c.data_type == 'e' for c in row):
                raise ValueError(f'{number}-qator: formula yoki Excel xatosi o‘rniga oddiy matn kiriting.')
            if any(c.value is not None for c in row[3:]):
                raise ValueError(f'{number}-qator: faqat uchta ustunni to‘ldiring.')
            values = [str(c.value).strip() if c.value is not None else '' for c in row[:3]]
            values += [''] * (3 - len(values))
            code, name, description = values
            if not code or len(code) > 100:
                raise ValueError(f'{number}-qator: mahsulot kodini to‘g‘ri kiriting.')
            if code in result:
                raise ValueError(f'{number}-qator: {code} kodi takrorlangan.')
            if len(name) > 255:
                raise ValueError(f'{number}-qator: mahsulot nomi 255 belgidan oshmasin.')
            if not name and not description:
                raise ValueError(f'{number}-qator: nom yoki tavsifni kiriting.')
            result[code] = {'row': number, 'values': {k: v for k, v in [('name', name), ('description', description)] if v}}
        if not result:
            raise ValueError('Faylda mahsulotlar yo‘q.')
        return result
    finally:
        book.close()


def apply_config_rows(model_admin, request, rows):
    with transaction.atomic():
        products = {p.sap_id: p for p in Product.objects.select_for_update().filter(sap_id__in=rows)}
        missing = [f"{item['row']}-qator: {code}" for code, item in rows.items() if code not in products]
        if missing:
            raise ValueError('Mahsulot topilmadi: ' + '; '.join(missing[:20]) + '. Hech narsa o‘zgarmadi.')
        changed = 0
        for code, item in rows.items():
            product = products[code]
            if not model_admin.has_change_permission(request, product):
                raise PermissionDenied
            values = {k: v for k, v in item['values'].items() if getattr(product, k) != v}
            if not values:
                continue
            Product.objects.filter(pk=product.pk).update(**values, updated_at=timezone.now())
            for key, value in values.items():
                setattr(product, key, value)
            model_admin.log_change(request, product, [{'changed': {'fields': list(values)}}])
            changed += 1
        return changed


class ProductConfigImportMixin:
    def get_urls(self):
        return [
            path('configuration/', self.admin_site.admin_view(self.product_configuration), name='products_product_configuration'),
            path('configuration/template/', self.admin_site.admin_view(self.product_config_template), name='products_product_config_template'),
        ] + super().get_urls()

    def product_config_template(self, request):
        if not self.has_change_permission(request):
            raise PermissionDenied
        book = Workbook()
        sheet = book.active
        sheet.title = 'Mahsulotlar'
        sheet.append(['smartup_id', 'name', 'description'])
        for col, width in [('A', 24), ('B', 45), ('C', 80)]:
            sheet.column_dimensions[col].width = width
        sheet.freeze_panes = 'A2'
        sheet['A2'].number_format = '@'
        stream = BytesIO()
        book.save(stream)
        book.close()
        response = HttpResponse(stream.getvalue(), content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
        response['Content-Disposition'] = 'attachment; filename="mahsulot-konfiguratsiya.xlsx"'
        return response

    def product_configuration(self, request):
        if not self.has_change_permission(request):
            raise PermissionDenied
        form = ProductConfigForm(request.POST if request.method == 'POST' else None, request.FILES or None)
        if request.method == 'POST' and form.is_valid():
            try:
                rows = read_config_rows(form.cleaned_data['file'])
                changed = apply_config_rows(self, request, rows)
                self.message_user(request, f'{changed} ta mahsulot yangilandi. {len(rows) - changed} ta mahsulotda o‘zgarish yo‘q.', messages.SUCCESS)
                return HttpResponseRedirect(reverse('admin:products_product_changelist'))
            except ValueError as exc:
                form.add_error(None, str(exc))
        return TemplateResponse(request, 'admin/products/product/configuration.html', {
            **self.admin_site.each_context(request), 'opts': self.model._meta,
            'title': 'Mahsulotlar konfiguratsiyasi', 'form': form,
        })
