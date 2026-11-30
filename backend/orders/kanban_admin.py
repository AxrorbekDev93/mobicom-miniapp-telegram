from django.contrib import admin
from django.template.response import TemplateResponse
from django.core.exceptions import PermissionDenied
from django.urls import path

from .models import Order
from .kanban_selectors import get_order_kanban_data
from .kanban_filters import KanbanFilterForm, filtered_orders, get_store_choices
from .kanban_export import build_workbook
from django.http import HttpResponse, HttpResponseBadRequest, HttpResponseNotAllowed
from django.utils import timezone


def _patch_order_admin():
    order_admin = admin.site._registry.get(Order)
    if not order_admin:
        return

    base_cls = order_admin.__class__
    if getattr(base_cls, "_kanban_patched", False):
        return

    class OrderAdminKanbanPatched(base_cls):
        _kanban_patched = True

        def get_urls(self):
            urls = super().get_urls()
            custom_urls = [
                path("kanban/export/", self.admin_site.admin_view(self.kanban_export_view), name="orders_order_kanban_export"),
                path(
                    "kanban/",
                    self.admin_site.admin_view(self.kanban_view),
                    name="orders_order_kanban",
                ),
            ]
            return custom_urls + urls

        def kanban_view(self, request):
            if not request.user.is_superuser:
                raise PermissionDenied
            form = KanbanFilterForm(request.GET)
            valid = form.is_valid()
            filters = form.cleaned_data if valid else {}
            store_code = filters.get('store') or ''
            q = filters.get('q') or ''
            if valid:
                data = get_order_kanban_data(store_code=store_code or None, q=q or None,
                    start_date=filters.get('start'), end_date=filters.get('end'))
            else:
                data = {'columns': [], 'store_choices': get_store_choices(), 'total_orders': '—', 'total_amount_display': '—'}

            context = {
                **self.admin_site.each_context(request),
                "opts": self.model._meta,
                "title": "Orders Kanban",
                "filter_form": form,
                "current_start": request.GET.get('start',''),
                "current_end": request.GET.get('end',''),
                "current_layout": filters.get('layout') or 'single',
                "columns": data["columns"],
                "store_choices": data["store_choices"],
                "current_store": store_code,
                "current_q": q,
                "total_orders": data["total_orders"],
                "total_amount_display": data["total_amount_display"],
            }
            return TemplateResponse(request, "admin/orders/kanban.html", context, status=200 if valid else 400)

        def kanban_export_view(self, request):
            if not request.user.is_superuser:
                raise PermissionDenied
            if request.method != 'GET':
                return HttpResponseNotAllowed(['GET'])
            form = KanbanFilterForm(request.GET)
            if not form.is_valid():
                return HttpResponseBadRequest('Filtrlarni tekshiring: '+form.errors.as_text(), content_type='text/plain; charset=utf-8')
            filters = form.cleaned_data
            as_of = timezone.now()
            orders = list(filtered_orders(store_code=filters.get('store'), q=filters.get('q'),
                start_date=filters.get('start'), end_date=filters.get('end')).order_by('created_at','id')[:50001])
            if len(orders) > 50000:
                return HttpResponseBadRequest('50 000 dan ortiq buyurtma. Sana yoki do‘kon filtri bilan kichikroq davr tanlang.', content_type='text/plain; charset=utf-8')
            content = build_workbook(orders, filters, as_of)
            response = HttpResponse(content, content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
            response['Content-Disposition'] = 'attachment; filename="mobicom-orders-'+timezone.localtime(as_of).strftime('%Y%m%d-%H%M%S')+'.xlsx"'
            response['Cache-Control'] = 'private, no-store'
            return response

    order_admin.__class__ = OrderAdminKanbanPatched


_patch_order_admin()
