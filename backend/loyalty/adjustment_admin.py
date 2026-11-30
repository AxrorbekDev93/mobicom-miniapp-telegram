"""Account-scoped admin views; every mutating endpoint checks explicit permissions."""
import uuid
from decimal import Decimal

from django import forms
from django.contrib import messages
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.paginator import Paginator
from django.db import IntegrityError
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect
from django.template.response import TemplateResponse
from django.urls import path, reverse
from django.utils.html import format_html
from django.utils.http import content_disposition_header

from orders.models import Order
from .adjustments import adjust_balance, require_permission
from .models import AdjustmentEvidence, ManualAdjustment


class MultipleFileInput(forms.ClearableFileInput):
    allow_multiple_selected = True


class MultipleFilesField(forms.FileField):
    widget = MultipleFileInput

    def clean(self, data, initial=None):
        if not data:
            return []
        values = data if isinstance(data, (list, tuple)) else [data]
        return [super(MultipleFilesField, self).clean(value, initial) for value in values]


class OrderChoice(forms.ModelChoiceField):
    def label_from_instance(self, obj):
        return obj.order_number


class AdjustmentForm(forms.Form):
    key = forms.UUIDField(widget=forms.HiddenInput)
    direction = forms.ChoiceField(label='Amal', choices=[('credit', 'Balans qo‘shish'), ('debit', 'Balans yechish')])
    amount = forms.DecimalField(label='Summa', max_digits=14, decimal_places=2, min_value=Decimal('.01'))
    reason = forms.ChoiceField(label='Sabab', choices=[('', 'Sababni tanlang')] + ManualAdjustment.REASONS[:-1])
    note = forms.CharField(label='Izoh', max_length=4000, strip=True, widget=forms.Textarea(attrs={'rows': 4}))
    order = OrderChoice(label='Buyurtma', queryset=Order.objects.none(), required=False,
                        help_text='Buyurtma yoki qaytarish bo‘yicha tuzatish uchun majburiy.')
    evidence = MultipleFilesField(label='Dalil fayllari', required=False,
                                  help_text='PDF, PNG, JPEG · 5 tagacha · har biri 5 MB, jami 10 MB.')

    def __init__(self, *args, account, reversal=False, **kwargs):
        super().__init__(*args, **kwargs)
        if reversal:
            for name in ('direction', 'amount', 'reason', 'order'):
                del self.fields[name]
        else:
            self.fields['order'].queryset = Order.objects.filter(customer_id=account.customer_id).order_by('-pk')

    def clean(self):
        data = super().clean()
        if data.get('reason') in ManualAdjustment.ORDER_REQUIRED and not data.get('order'):
            self.add_error('order', 'Tanlangan sabab uchun buyurtma majburiy.')
        return data


class AdjustmentAdminMixin:
    change_form_template = 'admin/loyalty/account_change.html'

    def get_list_display(self, request):
        def operations(obj):
            return format_html('<a href="{}">Balans / tarix</a>', reverse('admin:loyalty_account_history', args=[obj.pk]))
        operations.short_description = 'Amallar'
        return [*super().get_list_display(request), operations]

    def save_model(self, request, obj, form, change):
        # The account form only edits status. Never write its stale balance back.
        from customers.models import Customer
        from django.db import transaction
        from .models import LoyaltyAccount
        with transaction.atomic():
            Customer.objects.select_for_update().get(pk=obj.customer_id)
            current = LoyaltyAccount.objects.select_for_update().get(pk=obj.pk)
            obj.balance = current.balance
            obj.save(update_fields=['status', 'updated_at'])

    def get_urls(self):
        return [
            path('<int:account_id>/adjust/', self.admin_site.admin_view(self.adjustment_view), name='loyalty_account_adjust'),
            path('<int:account_id>/history/', self.admin_site.admin_view(self.adjustment_history), name='loyalty_account_history'),
            path('<int:account_id>/reverse/<int:adjustment_id>/', self.admin_site.admin_view(self.adjustment_view), name='loyalty_account_reverse'),
            path('<int:account_id>/evidence/<int:evidence_id>/', self.admin_site.admin_view(self.evidence_download), name='loyalty_adjustment_evidence'),
        ] + super().get_urls()

    def scoped_account(self, request, account_id):
        account = self.get_object(request, str(account_id))
        if account is None:
            raise Http404
        if not self.has_view_permission(request, account):
            raise PermissionDenied
        return account

    def view_context(self, request, account, title):
        return {**self.admin_site.each_context(request), 'opts': self.model._meta,
                'account': account, 'title': title, 'has_view_permission': True}

    def adjustment_view(self, request, account_id, adjustment_id=None):
        if request.method not in ('GET', 'POST'):
            from django.http import HttpResponseNotAllowed
            return HttpResponseNotAllowed(['GET', 'POST'])
        require_permission(request.user, reversal=adjustment_id is not None)
        account = self.scoped_account(request, account_id)
        original = None
        if adjustment_id is not None:
            original = get_object_or_404(ManualAdjustment.objects.select_related('ledger'),
                                         pk=adjustment_id, ledger__account=account, reverses__isnull=True)
        form = AdjustmentForm(request.POST if request.method == 'POST' else None,
                              request.FILES if request.method == 'POST' else None,
                              account=account, reversal=original is not None,
                              initial={'key': uuid.uuid4()})
        if request.method == 'POST' and form.is_valid():
            data = form.cleaned_data
            try:
                change = adjust_balance(
                    account_id=account.pk, operator=request.user, key=data['key'],
                    amount=(data['amount'] if data['direction'] == 'credit' else -data['amount']) if not original else None,
                    reason=data.get('reason'), note=data['note'],
                    order_id=data['order'].pk if data.get('order') else None,
                    uploads=data['evidence'], reversal_id=original.pk if original else None)
            except ValidationError as exc:
                form.add_error(None, exc)
            except IntegrityError:
                form.add_error(None, 'Operatsiya parallel so‘rov bilan to‘qnashdi. Shu formani qayta yuboring yoki tarixni tekshiring.')
            else:
                self.message_user(request, f'Operatsiya #{change.pk} saqlandi.', messages.SUCCESS)
                return redirect('admin:loyalty_account_history', account.pk)
        account.refresh_from_db()
        context = self.view_context(request, account, 'O‘zgarishni bekor qilish' if original else 'Balansni qo‘lda o‘zgartirish')
        context.update(form=form, original_adjustment=original)
        return TemplateResponse(request, 'admin/loyalty/adjustment_form.html', context)

    def adjustment_history(self, request, account_id):
        account = self.scoped_account(request, account_id)
        can_view = request.user.has_perm('loyalty.view_manualadjustment')
        context = self.view_context(request, account, 'Loyalty balans amallari')
        history = ManualAdjustment.objects.filter(ledger__account=account).select_related('ledger__order', 'reverses', 'reversed_by').prefetch_related('evidence')
        context.update(
            can_adjust=request.user.has_perm('loyalty.adjust_balance'),
            can_reverse=request.user.has_perm('loyalty.reverse_adjustment'),
            can_view_audit=can_view,
            page=Paginator(history if can_view else history.none(), 50).get_page(request.GET.get('page')))
        return TemplateResponse(request, 'admin/loyalty/adjustment_history.html', context)

    def evidence_download(self, request, account_id, evidence_id):
        self.scoped_account(request, account_id)
        if not request.user.has_perm('loyalty.view_manualadjustment'):
            raise PermissionDenied
        evidence = get_object_or_404(AdjustmentEvidence, pk=evidence_id, adjustment__ledger__account_id=account_id)
        response = HttpResponse(bytes(evidence.content), content_type=evidence.content_type)
        response['Content-Disposition'] = content_disposition_header(True, evidence.filename)
        response['X-Content-Type-Options'] = 'nosniff'
        response['Content-Security-Policy'] = "sandbox; default-src 'none'"
        response['Cache-Control'] = 'private, no-store'
        return response
