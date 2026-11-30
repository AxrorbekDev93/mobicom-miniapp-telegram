"""Shared, read-only filters for Kanban and its current-state Excel export."""
from datetime import datetime, time
from zoneinfo import ZoneInfo
from django import forms
from django.db.models import Q
from .models import Order

TASHKENT = ZoneInfo('Asia/Tashkent')
UNASSIGNED = '__unassigned__'


class KanbanFilterForm(forms.Form):
    q = forms.CharField(required=False, max_length=200, label='Qidiruv')
    store = forms.CharField(required=False, max_length=20, label='Do‘kon')
    start = forms.DateField(required=False, input_formats=['%Y-%m-%d'], label='Boshlanish sanasi')
    end = forms.DateField(required=False, input_formats=['%Y-%m-%d'], label='Tugash sanasi')
    layout = forms.ChoiceField(required=False, choices=[('single','Bitta varaq'),('stores','Do‘konlar alohida varaqlarda')], label='Excel ko‘rinishi')

    def clean(self):
        data = super().clean()
        if data.get('start') and data.get('end') and data['start'] > data['end']:
            raise forms.ValidationError('Boshlanish sanasi tugash sanasidan keyin bo‘lmasin.')
        return data


def filtered_orders(store_code=None, q=None, start_date=None, end_date=None):
    qs = Order.objects.select_related('customer').all()
    if q and q.strip():
        q = q.strip()
        qs = qs.filter(Q(order_number__icontains=q) | Q(customer__full_name__icontains=q)
                       | Q(customer__sap_id__icontains=q) | Q(customer__phone__icontains=q))
    if store_code == UNASSIGNED:
        qs = qs.filter(Q(customer__store_code='') | Q(customer__store_code__isnull=True))
    elif store_code:
        qs = qs.filter(customer__store_code=str(store_code))
    if start_date:
        qs = qs.filter(created_at__gte=datetime.combine(start_date, time.min, tzinfo=TASHKENT))
    if end_date:
        qs = qs.filter(created_at__lte=datetime.combine(end_date, time.max, tzinfo=TASHKENT))
    return qs


def store_names():
    from stores.models import Store
    return dict(Store.objects.values_list('store_code','store_name'))


def get_store_choices():
    names = store_names()
    codes = set(Order.objects.order_by().values_list('customer__store_code', flat=True).distinct())
    rows = [{'store_code':code, 'store_name':names.get(code) or 'Do‘kon '+code}
            for code in sorted(c for c in codes if c)]
    if '' in codes or None in codes:
        rows.append({'store_code':UNASSIGNED,'store_name':'Do‘kon biriktirilmagan'})
    return rows
