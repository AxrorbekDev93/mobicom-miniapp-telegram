from datetime import timedelta
from django import forms
from django.utils import timezone

STATUSES = [('', 'Barchasi'), ('unchanged', 'O‘zgarishsiz'), ('changed', 'O‘zgartirilgan'),
            ('cancelled', 'Bekor qilingan'), ('manual', 'Manual review')]
CHANGES = [('', 'Barchasi'), ('removed', 'Olib tashlangan'), ('reduced', 'Quantity kamaygan'),
           ('increased', 'Quantity oshgan'), ('added', 'Qo‘shilgan'), ('discount', 'Discount o‘zgargan')]


class AnalyticsFilter(forms.Form):
    period = forms.ChoiceField(label='Davr', choices=[('today', 'Bugun'), ('7', '7 kun'), ('30', '30 kun'), ('custom', 'Custom')], required=False)
    start = forms.DateField(label='Boshlanish', required=False, widget=forms.DateInput(attrs={'type': 'date'}))
    end = forms.DateField(label='Tugash', required=False, widget=forms.DateInput(attrs={'type': 'date'}))
    store = forms.CharField(label='Filial kodi', max_length=40, required=False)
    status = forms.ChoiceField(label='Holat', choices=STATUSES, required=False)
    change = forms.ChoiceField(label='O‘zgarish turi', choices=CHANGES, required=False)
    sku = forms.CharField(label='SKU', max_length=100, required=False)
    customer = forms.CharField(label='Mijoz', max_length=150, required=False)
    q = forms.CharField(label='Order / Smartup ID', max_length=100, required=False)

    def clean(self):
        data = super().clean()
        today = timezone.localdate()
        period = data.get('period') or '30'
        if period == 'custom':
            if not data.get('start') or not data.get('end'):
                raise forms.ValidationError('Custom davr uchun ikkala sanani kiriting.')
        else:
            data['start'], data['end'] = today - timedelta(days={'today': 0, '7': 6, '30': 29}[period]), today
        if data.get('start') and data.get('end'):
            if data['start'] > data['end']:
                raise forms.ValidationError('Boshlanish sanasi tugashdan keyin bo‘lmasin.')
            if (data['end'] - data['start']).days > 365:
                raise forms.ValidationError('Bir so‘rovda ko‘pi bilan 366 kunni tanlang.')
        data['period'] = period
        return data
