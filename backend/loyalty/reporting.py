"""Read-only account analytics and separate credit/spending downloads."""
from contextlib import contextmanager
from copy import copy
from datetime import datetime, time, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

from django import forms
from django.core.exceptions import PermissionDenied
from django.contrib.admin.options import IncorrectLookupParameters
from django.db import DatabaseError, connection, transaction
from django.db.models import BooleanField, Case, Count, Exists, OuterRef, Q, Sum, Value, When
from django.http import HttpResponse, HttpResponseBadRequest, HttpResponseNotAllowed
from django.urls import path
from django.utils import timezone

from .models import LoyaltyLedger
from core.currency import ledger_expr, ledger_amount, label
from .report_workbook import build_workbook

TASHKENT = ZoneInfo('Asia/Tashkent')
ZERO = Decimal('0.00')
MAX_ROWS = 50000


@contextmanager
def snapshot():
    already_atomic = connection.in_atomic_block
    with transaction.atomic():
        if connection.vendor == 'postgresql' and not already_atomic:
            with connection.cursor() as cursor:
                cursor.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY')
                cursor.execute("SET LOCAL statement_timeout='5000ms'")
                cursor.execute("SET LOCAL lock_timeout='500ms'")
        yield


def scoped_entries(accounts, now):
    entries = LoyaltyLedger.objects.filter(account_id__in=accounts.order_by().values('pk'), created_at__lte=now)
    spend_order = LoyaltyLedger.objects.filter(
        account_id=OuterRef('account_id'), order_id=OuterRef('order_id'), kind='SPEND', created_at__lte=now)
    entries = entries.annotate(has_spend_order=Exists(spend_order))
    # Mirrors loyalty.statistics / remaining_redemption. A manual debit is not spending.
    spent = (Q(kind='SPEND') | Q(kind='REVERSAL', reversal_of__kind='SPEND') |
             Q(kind='ADJUSTMENT', reference__startswith='smartup-refund:', has_spend_order=True))
    return entries.annotate(is_spending=Case(When(spent, then=Value(True)), default=Value(False), output_field=BooleanField()))


def overview(accounts, now):
    entries = scoped_entries(accounts, now)
    totals = entries.aggregate(
        allocated=Sum(ledger_expr(), filter=Q(is_spending=False)),
        spent=Sum(ledger_expr(), filter=Q(is_spending=True)),
        order_earned=Sum(ledger_expr(), filter=Q(kind='EARN') | Q(kind='REVERSAL', reversal_of__kind='EARN')))
    recipients = entries.filter(is_spending=False).order_by().values('account_id').annotate(
        net=Sum(ledger_expr())).filter(net__gt=0).count()
    balances = accounts.aggregate(total_balance=Sum('balance'), positive=Count('pk', filter=Q(balance__gt=0)))
    allocated = totals['allocated'] or ZERO
    spent = -(totals['spent'] or ZERO) or ZERO
    balance = balances['total_balance'] or ZERO
    earned = totals['order_earned'] or ZERO
    return {'recipients': recipients, 'allocated': allocated, 'balance': balance,
            'positive_accounts': balances['positive'], 'spent': spent, 'order_earned': earned,
            'corrections': allocated - earned, 'difference': balance - (allocated - spent), 'now': now}


class DateForm(forms.Form):
    report_from = forms.DateField(required=False, input_formats=['%Y-%m-%d'])
    report_to = forms.DateField(required=False, input_formats=['%Y-%m-%d'])

    def clean(self):
        data = super().clean()
        start, end = data.get('report_from'), data.get('report_to')
        if start and end and start > end:
            raise forms.ValidationError('Boshlanish sanasi tugash sanasidan keyin bo‘lmasin.')
        if end and end.year >= 9999:
            raise forms.ValidationError('Tugash sanasi noto‘g‘ri.')
        return data


def operation_label(entry):
    if entry.is_spending:
        return 'Cashback ishlatildi' if entry.kind == 'SPEND' else 'Ishlatilgan cashback qaytarildi'
    if entry.kind == 'EARN':
        return 'Buyurtmadan cashback berildi'
    if entry.kind == 'REVERSAL':
        return 'Berilgan cashback bekor qilindi' if entry.amount < 0 else 'Balans kamaytirish bekor qilindi'
    adjustment = getattr(entry, 'manual_adjustment', None)
    return adjustment.get_reason_display() if adjustment else 'Balans qo‘shildi' if entry.amount > 0 else 'Balans kamaytirildi'


def export_rows(entries, report):
    items = list(entries.filter(is_spending=report == 'spent').select_related(
        'account__customer', 'order', 'manual_adjustment').order_by('-created_at', '-pk')[:MAX_ROWS + 1])
    if len(items) > MAX_ROWS:
        raise ValueError('Operatsiyalar 50 000 tadan oshdi. Excel uchun qisqaroq sana oralig‘ini tanlang.')
    return [{'date': entry.created_at, 'customer': entry.account.customer.full_name,
             'sap_id': entry.account.customer.sap_id, 'phone': entry.account.customer.phone,
             'store': entry.account.customer.store_name,
             'order': entry.order.order_number if entry.order_id else 'Buyurtma bog‘lanmagan',
             'order_date': entry.order.created_at if entry.order_id else None,
             'operation': operation_label(entry),
             # Spending is shown positive; refunds are negative, so the total is net used.
             'amount': -ledger_amount(entry) if report == 'spent' else ledger_amount(entry),
             'order_status': entry.order.get_status_display() if entry.order_id else '—'} for entry in items]


class CashbackAnalyticsMixin:
    list_before_template = 'admin/loyalty/account_analytics.html'

    def can_view_cashback_report(self, request):
        return bool(request.user.is_active and request.user.is_staff and self.has_view_permission(request)
                    and request.user.has_perm('loyalty.view_loyaltyledger'))

    def get_urls(self):
        return [path('cashback-export/<str:report>/', self.admin_site.admin_view(self.cashback_export),
                     name='loyalty_account_cashback_export')] + super().get_urls()

    def changelist_view(self, request, extra_context=None):
        response = super().changelist_view(request, extra_context=extra_context)
        context = getattr(response, 'context_data', None)
        if request.method == 'GET' and context and context.get('cl') and self.can_view_cashback_report(request):
            try:
                with timezone.override(TASHKENT), snapshot():
                    context['cashback_currency_label'] = label()
                    context['cashback_overview'] = overview(context['cl'].queryset, timezone.now())
            except DatabaseError:
                context['cashback_report_error'] = 'Cashback analitikasini hozir olib bo‘lmadi. Sahifani yangilang.'
            context['cashback_scope'] = [(name, value) for name, values in request.GET.lists()
                                         if name not in ('p', 'o', 'report_from', 'report_to') for value in values]
            context['cashback_search_active'] = bool(context['cl'].query or context['cl'].has_active_filters)
            context['cashback_export_base'] = request.path.rstrip('/') + '/cashback-export/'
        return response

    def cashback_export(self, request, report):
        if not self.can_view_cashback_report(request):
            raise PermissionDenied
        if request.method != 'GET':
            return HttpResponseNotAllowed(['GET'])
        if report not in ('given', 'spent'):
            return HttpResponseBadRequest('Hisobot turi noto‘g‘ri.')
        form = DateForm(request.GET)
        if not form.is_valid():
            return HttpResponseBadRequest('Sanalarni tekshiring. ' + ' '.join(
                str(error) for errors in form.errors.values() for error in errors))
        clean = copy(request)
        clean.GET = request.GET.copy()
        for key in ('report_from', 'report_to', 'p', 'o'):
            clean.GET.pop(key, None)
        try:
            with timezone.override(TASHKENT), snapshot():
                accounts = self.get_changelist_instance(clean).queryset
                now = timezone.now()
                entries = scoped_entries(accounts, now)
                start, end = form.cleaned_data['report_from'], form.cleaned_data['report_to']
                if start:
                    entries = entries.filter(created_at__gte=datetime.combine(start, time.min, TASHKENT))
                if end:
                    entries = entries.filter(created_at__lt=datetime.combine(end + timedelta(days=1), time.min, TASHKENT))
                rows = export_rows(entries, report)
                payload = build_workbook(rows, report=report, now=now, start=start, end=end,
                                         filtered=bool(clean.GET))
        except IncorrectLookupParameters:
            return HttpResponseBadRequest('Mijoz filtrlarini tekshiring.')
        except ValueError as exc:
            return HttpResponseBadRequest(str(exc))
        except DatabaseError:
            return HttpResponse('Hisobotni hozir olib bo‘lmadi. Qayta urinib ko‘ring.', status=503)
        response = HttpResponse(payload, content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
        name = 'berilgan' if report == 'given' else 'ishlatilgan'
        response['Content-Disposition'] = 'attachment; filename="cashback-' + name + '-' + timezone.localtime(now, TASHKENT).strftime('%Y%m%d-%H%M%S') + '.xlsx"'
        response['Cache-Control'] = 'private, no-store, max-age=0'
        response['X-Content-Type-Options'] = 'nosniff'
        return response
