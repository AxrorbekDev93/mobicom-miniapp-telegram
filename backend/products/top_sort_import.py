from decimal import Decimal, InvalidOperation
from io import BytesIO

from django import forms
from django.contrib import messages
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.http import HttpResponse, HttpResponseRedirect
from django.template.response import TemplateResponse
from django.urls import path, reverse
from openpyxl import Workbook, load_workbook

from .models import Product

MODES = {'home': ('home_sort_order',), 'category': ('category_sort_order',), 'both': ('home_sort_order', 'category_sort_order')}


class SortImportForm(forms.Form):
    mode = forms.ChoiceField(label='Qaysi tartib?', choices=[('home', 'Bosh ekran'), ('category', 'Kategoriya ichida'), ('both', 'Ikkalasi bir faylda')])
    file = forms.FileField(label='Excel fayl (.xlsx)')

    def clean_file(self):
        f = self.cleaned_data['file']
        if not f.name.lower().endswith('.xlsx') or f.size > 5 * 1024 * 1024:
            raise ValidationError('5 MB gacha bo‘lgan .xlsx fayl yuklang.')
        return f


def read_sort_rows(upload, mode):
    fields = MODES[mode]
    headers = ['sap_id', 'sort_order'] if mode != 'both' else ['sap_id', *fields]
    try:
        payload = upload.read()
        book = load_workbook(BytesIO(payload), read_only=True, data_only=False)
        cached = load_workbook(BytesIO(payload), read_only=True, data_only=True)
    except Exception as exc:
        raise ValueError('Excel faylini o‘qib bo‘lmadi.') from exc
    try:
        sheet = book.active
        rows = sheet.iter_rows(values_only=True)
        actual = [str(v or '').strip().lower() for v in next(rows, ())]
        if actual != headers:
            raise ValueError('Ustunlar aynan shunday bo‘lsin: ' + ', '.join(headers))
        result = {}
        cached_rows = cached.active.iter_rows(min_row=2, values_only=True)
        for number, row in enumerate(rows, 2):
            cached_row = next(cached_rows, ())
            if number > 10001:
                raise ValueError('Bir faylda ko‘pi bilan 10000 qator bo‘lsin.')
            if not any(v is not None and str(v).strip() for v in row):
                continue
            code = str(row[0] or '').strip()
            if not code or code in result:
                raise ValueError(f'{number}-qator: SAP ID bo‘sh yoki takrorlangan: {code}')
            values = {}
            for index, field in enumerate(fields, 1):
                value = row[index] if index < len(row) else None
                if isinstance(value, str) and value.startswith('='):
                    value = cached_row[index] if index < len(cached_row) else None
                    if value is None:
                        raise ValueError(f'{number}-qator ({field}): formula natijasi saqlanmagan. Excelda hisoblab, faylni saqlang va qayta yuklang.')
                if value is None or str(value).strip() == '':
                    continue
                try:
                    if isinstance(value, bool):
                        raise ValueError()
                    n = Decimal(str(value))
                    if not n.is_finite() or n != n.to_integral_value() or not 0 <= n <= 2147483647:
                        raise ValueError()
                except (InvalidOperation, ValueError):
                    raise ValueError(f'{number}-qator: tartib 0 yoki musbat butun son bo‘lsin.')
                values[field] = int(n)
            if not values:
                raise ValueError(f'{number}-qator: tartib sonini kiriting.')
            result[code] = values
        if not result:
            raise ValueError('Faylda mahsulotlar yo‘q.')
        return result
    finally:
        book.close()
        cached.close()


class TopSortImportMixin:
    change_list_template = 'admin/products/producttopsortproxy/change_list.html'

    def get_urls(self):
        return [
            path('import-excel/', self.admin_site.admin_view(self.import_sort_excel), name='products_producttopsortproxy_import_excel'),
            path('download-template/', self.admin_site.admin_view(self.sort_template), name='products_producttopsortproxy_template'),
        ] + super().get_urls()

    def sort_template(self, request):
        if not self.has_change_permission(request):
            raise PermissionDenied
        mode = request.GET.get('mode', 'home')
        if mode not in MODES:
            return HttpResponse('Noto‘g‘ri tartib turi', status=400)
        book = Workbook()
        book.active.title = 'TOP tartibi'
        book.active.append(['sap_id', 'sort_order'] if mode != 'both' else ['sap_id', *MODES[mode]])
        for col in ('A', 'B', 'C'):
            book.active.column_dimensions[col].width = 25
        book.active.freeze_panes = 'A2'
        stream = BytesIO()
        book.save(stream)
        book.close()
        response = HttpResponse(stream.getvalue(), content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
        response['Content-Disposition'] = f'attachment; filename="top-{mode}-template.xlsx"'
        return response

    def import_sort_excel(self, request):
        if not self.has_change_permission(request):
            raise PermissionDenied
        form = SortImportForm(request.POST or None, request.FILES or None)
        if request.method == 'POST' and form.is_valid():
            try:
                changes = read_sort_rows(form.cleaned_data['file'], form.cleaned_data['mode'])
                with transaction.atomic():
                    products = {p.sap_id: p for p in Product.objects.select_for_update().filter(sap_id__in=changes)}
                    missing = sorted(set(changes) - products.keys())
                    for code, product in products.items():
                        values = changes[code]
                        Product.objects.filter(pk=product.pk).update(**values)
                        self.log_change(request, product, [{'changed': {'fields': list(values)}}])
                if products:
                    self.message_user(request, f'{len(products)} ta mahsulot tartibi yangilandi.', messages.SUCCESS)
                if missing:
                    codes = ', '.join(missing[:20])
                    if len(missing) > 20:
                        codes += f' va yana {len(missing) - 20} ta'
                    self.message_user(request, f'{len(missing)} ta mahsulot bazadan topilmadi va o‘tkazib yuborildi. SAP ID: {codes}.', messages.WARNING)
                return HttpResponseRedirect(reverse('admin:products_producttopsortproxy_changelist'))
            except ValueError as exc:
                form.add_error(None, str(exc))
        return TemplateResponse(request, 'admin/products/producttopsortproxy/import_excel.html', {
            **self.admin_site.each_context(request), 'opts': self.model._meta,
            'title': 'TOP tartibini Excel orqali yuklash', 'form': form,
        })
