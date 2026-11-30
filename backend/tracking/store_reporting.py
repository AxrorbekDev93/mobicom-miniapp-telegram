"""Store sales and buyer cohorts from completed Mini App orders."""
from collections import defaultdict
from datetime import timedelta
from decimal import Decimal
from itertools import groupby
from types import SimpleNamespace

from django.conf import settings
from django.core.paginator import Paginator
from django.db.models import Count, Max, Q

from orders.models import Order, OrderItem
from stores.models import Store

from .dimensions import allocate_amount
from .p1_reporting import ReportLimit, bounded


DORMANT_DAYS = 90


def store_sales(items, start, seller_codes):
    """Allocate saved order totals across seller lines in their original currency."""
    selected_orders = items.filter(order__created_at__gte=start).values('order_id')
    lines = OrderItem.objects.filter(order_id__in=selected_orders).order_by('order_id', 'pk').values(
        'pk', 'order_id', 'store_code', 'line_total', 'order__total_amount', 'order__currency',
    )
    limit = getattr(settings, 'ANALYTICS_P2_MAX_CORRECTION_LINES', 50000)
    lines = bounded(lines, limit, 'Do‘kon savdosi')
    sales = defaultdict(lambda: {'orders': 0, 'amounts': defaultdict(Decimal)})
    for _, order_lines in groupby(lines, key=lambda row: row['order_id']):
        order_lines = list(order_lines)
        first = order_lines[0]
        total = first['order__total_amount']
        if sum(line['line_total'] for line in order_lines) == total:
            allocated = {line['pk']: line['line_total'] for line in order_lines}
        else:
            try:
                allocated = allocate_amount(
                    total, [SimpleNamespace(pk=line['pk'], line_total=line['line_total']) for line in order_lines],
                )
            except ValueError as exc:
                raise ReportLimit('Buyurtma summasini do‘konlarga ajratib bo‘lmadi.') from exc
        shares = defaultdict(Decimal)
        for line in order_lines:
            code = line['store_code']
            if seller_codes is None or code in seller_codes:
                shares[code] += allocated[line['pk']]
        for code, amount in shares.items():
            sales[code]['orders'] += 1
            sales[code]['amounts'][first['order__currency']] += amount
    return sales


def store_report(focus, url):
    items = OrderItem.objects.filter(
        order__status=Order.STATUS_COMPLETED, order__created_at__lt=focus.period_end,
    )
    seller_codes = None if focus.codes is None else set(focus.codes)
    if focus.codes is not None:
        items = items.filter(order__customer__store_code__in=focus.codes)
    if focus.branch:
        seller_codes = {focus.branch}
    stores = Store.objects.all()
    if seller_codes is not None:
        items = items.filter(store_code__in=seller_codes)
        stores = stores.filter(store_code__in=seller_codes)

    cutoff = focus.period_end - timedelta(days=DORMANT_DAYS)
    cohorts = {
        row['store_code']: row
        for row in items.order_by().values('store_code').annotate(
            name=Max('store_name'),
            buyers=Count('order__customer_id', distinct=True),
            active=Count(
                'order__customer_id', distinct=True, filter=Q(order__created_at__gte=cutoff),
            ),
        )
    }
    sales = store_sales(items, focus.period_start, seller_codes)
    names = {row['store_code']: row for row in stores.values('store_code', 'store_name', 'is_active')}
    codes = set(cohorts) | {code for code, row in names.items() if row['is_active']}
    if focus.branch and focus.branch in names:
        codes.add(focus.branch)

    rows = []
    for code in codes:
        cohort = cohorts.get(code, {})
        name = names.get(code, {}).get('store_name') or cohort.get('name') or code or 'Do‘kon ko‘rsatilmagan'
        active = cohort.get('active', 0)
        dormant = cohort.get('buyers', 0) - active
        totals = sales.get(code, {})
        amounts = totals.get('amounts', {})
        money = [
            {'amount': amount, 'unit': 'so‘m' if currency == 'UZS' else currency}
            for currency, amount in sorted(amounts.items(), key=lambda pair: (pair[0] != 'USD', pair[0]))
        ]
        rows.append({
            'name': name, 'code': code, 'orders': totals.get('orders', 0), 'money': money,
            'active': active, 'dormant': dormant,
            'href': url('branches/', branch=code) if code else '',
            'active_href': url('branches/', branch=code, store_segment='active') + '#store-customers' if code and active else '',
            'dormant_href': url('branches/', branch=code, store_segment='dormant') + '#store-customers' if code and dormant else '',
        })
    rows.sort(key=lambda row: row['name'].casefold())

    segment = focus.request.GET.get('store_segment', '')
    if segment not in ('', 'active', 'dormant'):
        raise ValueError('Mijoz segmenti noto‘g‘ri.')
    details = None
    if segment and focus.branch:
        customers = items.order_by().values(
            'order__customer_id', 'order__customer__full_name', 'order__customer__sap_id',
        ).annotate(last_purchase=Max('order__created_at'))
        if segment == 'active':
            customers = customers.filter(last_purchase__gte=cutoff)
        else:
            customers = customers.filter(last_purchase__lt=cutoff)
        page = Paginator(customers.order_by('-last_purchase', 'order__customer_id'), 25).get_page(
            focus.request.GET.get('store_page', 1),
        )
        details = {
            'label': 'Faol mijozlar' if segment == 'active' else 'Qotib qolgan mijozlar',
            'store': rows[0]['name'] if rows else focus.branch,
            'page': page,
            'back': url('branches/', branch=''),
        }
        for key, number in (
            ('prev', page.previous_page_number() if page.has_previous() else None),
            ('next', page.next_page_number() if page.has_next() else None),
        ):
            if number is not None:
                details[key] = url('branches/', store_segment=segment, store_page=number) + '#store-customers'
    return {'rows': rows, 'details': details, 'dormant_days': DORMANT_DAYS}
