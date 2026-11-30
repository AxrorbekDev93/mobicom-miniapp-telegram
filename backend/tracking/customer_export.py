from core.currency import amount_expr, convert, display, default_currency
"""Read-only monthly sales export for the existing customer cohorts."""
from datetime import timedelta
from decimal import Decimal

from django import forms
from django.db.models import Q, Sum
from django.db.models.functions import TruncMonth
from django.http import HttpResponse, HttpResponseBadRequest, HttpResponseNotAllowed
from django.utils import timezone
from stores.models import Store

from .focused_insights import decline_data, usd_rate
from .customer_workbook import build_workbook

SEGMENTS = [('all', 'Barcha mijozlar'), ('inactive', '90 kun xaridsiz'),
            ('returning', 'Qayta xarid qilgan'), ('once', 'Bir marta olgan'),
            ('viewed', 'Ko‘rib olmagan'), ('cart', 'Savatda qoldirgan'),
            ('never', 'Hali xarid qilmagan')]
KINDS = [('decline', 'Savdosi pasaygan'), ('attention', 'E’tiborga molik mijozlar'),
         ('inactive', '90 kun xaridsiz'), ('current', 'Joriy segment'),
         ('all', 'Barcha mijozlar')]
CURRENCIES = [('uzs', 'So‘m'), ('usd', 'USD ekvivalenti')]
MAX_CUSTOMERS = 20000
ZERO = Decimal('0')
MONTHS = ('Yanvar', 'Fevral', 'Mart', 'Aprel', 'May', 'Iyun',
          'Iyul', 'Avgust', 'Sentabr', 'Oktabr', 'Noyabr', 'Dekabr')


class ExportForm(forms.Form):
    kind = forms.ChoiceField(choices=KINDS)
    window = forms.TypedChoiceField(choices=[(30, 'Oxirgi 30 kun'), (90, 'Oxirgi 90 kun')], coerce=int)
    segment = forms.ChoiceField(choices=SEGMENTS)
    currency = forms.ChoiceField(choices=CURRENCIES)
    branch = forms.ChoiceField(required=False)
    q = forms.CharField(required=False, max_length=100)

    def __init__(self, *args, stores=(), **kwargs):
        super().__init__(*args, **kwargs)
        if default_currency() == 'USD':self.fields['currency'].choices=[('usd','USD')]
        self.fields['branch'].choices = [('', 'Barcha filiallar')] + [
            (s['store_code'], s['store_name']) for s in stores]

    def clean(self):
        cleaned = super().clean()
        if cleaned.get('kind') == 'attention' and cleaned.get('window') != 30:
            raise forms.ValidationError('Ekrandagi e’tibor ro‘yxati 30 kunlik davrga asoslangan.')
        return cleaned


def stores_for(focus):
    stores = Store.objects.all()
    if focus.codes is not None:
        stores = stores.filter(store_code__in=focus.codes)
    return list(stores.order_by('store_code').values('store_code', 'store_name'))


def export_context(request, focus):
    return {'kinds': KINDS, 'currencies': [('usd','USD')] if default_currency() == 'USD' else CURRENCIES, 'segments': SEGMENTS,
            'stores': stores_for(focus), 'segment': request.GET.get('segment', 'all'),
            'q': request.GET.get('q', '')[:100], 'window': 90 if focus.days == 90 else 30,
            'branch': focus.branch, 'action': request.path}


def month_starts(now):
    """Twelve calendar months including the current, partially completed month."""
    first = timezone.localtime(now).replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    index = first.year * 12 + first.month - 1
    return [first.replace(year=(index + offset) // 12, month=(index + offset) % 12 + 1)
            for offset in range(-11, 1)]


def sales_status(previous, recent):
    if previous > 0:
        change = (recent - previous) / previous
        return ('Savdosi pasaygan' if change < 0 else 'Savdosi oshgan' if change > 0
                else 'O‘zgarmagan'), change
    if recent > 0:
        return 'Yangi savdo', None
    return 'Savdo yo‘q', None


def collect(focus, options):
    orders, clients, _, filters, _ = focus.audience_population()
    if options['kind'] != 'all':
        clients = clients.filter(filters[options['segment']])
    search = options.get('q', '').strip()
    if search:
        clients = clients.filter(Q(full_name__icontains=search) | Q(sap_id__icontains=search)
                                 | Q(smartup_id__icontains=search) | Q(smartup_name__icontains=search)
                                 | Q(phone__icontains=search))
    stats = decline_data(focus, clients, options['window'])
    if options['kind'] == 'decline':
        clients = clients.filter(pk__in=stats['sales_drop'])
    elif options['kind'] == 'attention':
        clients = clients.filter(pk__in=set(stats['sales_drop']) | stats['visit_drop'])
    elif options['kind'] == 'inactive':
        clients = clients.filter(last_purchase__lt=focus.now - timedelta(days=90))
    customers = list(clients.order_by('pk')[:MAX_CUSTOMERS + 1])
    if len(customers) > MAX_CUSTOMERS:
        raise ValueError('Mijozlar soni 20 000 dan oshdi. Filial yoki segmentni tanlang.')
    ids = [c.pk for c in customers]
    months = month_starts(focus.now)
    monthly = {}
    # The base orders queryset already excludes cancellations and future orders.
    grouped = orders.filter(customer_id__in=ids, created_at__gte=months[0]).order_by().annotate(
        month=TruncMonth('created_at', tzinfo=focus.local.tzinfo)
    ).values('customer_id', 'month').annotate(amount=Sum(amount_expr('total_amount','currency')))
    for item in grouped:
        monthly[(item['customer_id'], item['month'].strftime('%Y-%m'))] = item['amount']
    names = dict(Store.objects.values_list('store_code', 'store_name'))
    rows = []
    for customer in customers:
        amounts = stats['by_id'].get(customer.pk, {})
        previous = amounts.get('previous') or ZERO
        recent = amounts.get('recent') or ZERO
        status, change = sales_status(previous, recent)
        rows.append({'id': str(customer.pk), 'name': customer.full_name or customer.smartup_name,
                     'sap_id': customer.sap_id, 'smartup_id': customer.smartup_id,
                     'phone': customer.phone, 'branch_code': customer.store_code,
                     'branch_name': names.get(customer.store_code) or customer.store_code,
                     'status': status, 'change': change, 'previous_amount': previous,
                     'recent_amount': recent, 'difference': recent - previous,
                     'monthly': [monthly.get((customer.pk, month.strftime('%Y-%m')), ZERO)
                                 for month in months]})
    rows.sort(key=lambda row: (row['difference'], row['name'], row['id']))
    fx = usd_rate(focus.now) if options['currency'] == 'usd' else None
    if options['currency'] == 'usd' and fx is None:
        raise ValueError('USD kursi mavjud emas. So‘mni tanlang.')
    meta = {'now': focus.now, 'options': options, 'months': months, 'fx': fx,
            'previous': stats['previous'], 'recent': stats['recent'], 'end': stats['end'],
            'branch_name': names.get(focus.branch, 'Barcha filiallar'),
            'kind_name': dict(KINDS)[options['kind']]}
    return rows, meta


def export_response(request, focus):
    from .p1_views import authorize
    authorize(request)
    if request.method != 'GET':
        return HttpResponseNotAllowed(['GET'])
    if request.GET.get('export') != 'xlsx':
        return HttpResponseBadRequest('Eksport formati noto‘g‘ri.')
    form = ExportForm(request.GET, stores=stores_for(focus))
    if not form.is_valid():
        return HttpResponseBadRequest('Filtrlarni tekshiring: ' + '; '.join(
            str(error) for values in form.errors.values() for error in values))
    try:
        rows, meta = collect(focus, form.cleaned_data)
        payload = build_workbook(rows, meta)
    except ValueError as exc:
        return HttpResponseBadRequest(str(exc))
    response = HttpResponse(payload, content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
    response['Content-Disposition'] = 'attachment; filename="mobicom-mijozlar-' + timezone.localtime(meta['now']).strftime('%Y%m%d-%H%M%S') + '.xlsx"'
    response['Cache-Control'] = 'private, no-store, max-age=0'
    response['X-Content-Type-Options'] = 'nosniff'
    return response
