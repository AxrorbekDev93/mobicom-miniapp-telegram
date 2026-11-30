from django import forms
from django.contrib import admin, messages
from django.contrib.admin import helpers
from django.db import transaction
from django.db.models import Count, Q
from django.http import HttpResponseRedirect
from django.template.response import TemplateResponse
from django.urls import reverse, path
from django.utils.html import format_html
from unfold.admin import ModelAdmin
from unfold.widgets import UnfoldAdminSelectWidget
from stores.models import StoreUserAccess
from .models import Customer, FirstPurchaseProgress, FirstPurchaseUsage
from .first_purchases import set_admin_baseline
from openpyxl import load_workbook

CHOICES = [(n, str(n)) for n in range(4)]


def allowed_customers(request):
    queryset = Customer.objects.all()
    if request.user.is_superuser:
        return queryset
    stores = StoreUserAccess.objects.filter(user=request.user, is_active=True, store__is_active=True).values_list('store__store_code', flat=True)
    return queryset.filter(store_code__in=stores)


class BaselineForm(forms.ModelForm):
    initial_used_count = forms.TypedChoiceField(label='Boshlang‘ich ishlatilgan xaridlar', choices=CHOICES, coerce=int, widget=UnfoldAdminSelectWidget,
        help_text='Faqat boshlang‘ich hisob tuzatiladi. Haqiqiy yakunlangan va band xaridlar saqlanadi; jami 3 dan oshishi mumkin emas.')

    class Meta:
        model = FirstPurchaseProgress
        fields = ('customer', 'initial_used_count')

    def clean(self):
        data = super().clean()
        if self.instance.pk and 'initial_used_count' in data:
            active = self.instance.usages.filter(state__in=['reserved', 'consumed']).count()
            if data['initial_used_count'] + active > 3:
                self.add_error('initial_used_count', 'Boshlang‘ich + yakunlangan + band qilingan xaridlar 3 dan oshmasligi kerak.')
        return data


class UsedFilter(admin.SimpleListFilter):
    title = 'Ishlatilgan'
    parameter_name = 'used'
    def lookups(self, request, model_admin):
        return [(str(n), f'{n} ta ishlatilgan') for n in range(4)]
    def queryset(self, request, queryset):
        return queryset.filter(used_count=int(self.value())) if self.value() in ['0','1','2','3'] else queryset


class ActiveFilter(admin.SimpleListFilter):
    title = 'Holati'
    parameter_name = 'active'
    def lookups(self, request, model_admin):
        return [('yes', 'Faol'), ('no', 'Tugagan')]
    def queryset(self, request, queryset):
        if self.value() == 'yes': return queryset.filter(used_count__lt=3)
        if self.value() == 'no': return queryset.filter(used_count=3)
        return queryset


class BulkBaselineForm(forms.Form):
    initial = forms.TypedChoiceField(label='Boshlang‘ich ishlatilgan xaridlar', choices=CHOICES, coerce=int, widget=UnfoldAdminSelectWidget)


@admin.register(FirstPurchaseProgress)
class FirstPurchaseProgressAdmin(ModelAdmin):
    form = BaselineForm
    list_display = ('customer_name', 'phone', 'sap_id', 'used_label', 'remaining', 'reserved_label', 'activity', 'updated_label')
    list_filter = (UsedFilter, ActiveFilter)
    search_fields = ('customer__full_name', 'customer__store_name', 'customer__phone', 'customer__sap_id')
    autocomplete_fields = ('customer',)
    readonly_fields = ('used_count', 'remaining', 'reserved_count', 'successful', 'activity', 'initialized_at', 'updated_at')
    fields = ('customer', 'initial_used_count', *readonly_fields)
    actions = ('set_initial_progress',)
    list_per_page = 50

    change_list_template = 'admin/customers/firstpurchaseprogress/change_list.html'

    def get_urls(self):
        urls = super().get_urls()
        custom_urls = [
            path(
                'import-excel/',
                self.admin_site.admin_view(self.import_excel_view),
                name='customers_firstpurchaseprogress_import_excel',
            ),
        ]
        return custom_urls + urls

    def import_excel_view(self, request):
        if not self.has_change_permission(request):
            from django.core.exceptions import PermissionDenied
            raise PermissionDenied

        result = None

        if request.method == 'POST' and request.FILES.get('excel_file'):
            uploaded = request.FILES['excel_file']

            try:
                wb = load_workbook(uploaded, read_only=True, data_only=True)
                ws = wb.active

                excel_data = {}

                for row_number, row in enumerate(ws.iter_rows(values_only=True), start=1):
                    if row_number == 1:
                        continue

                    if not row or row[0] is None:
                        continue

                    smartup_id = str(row[0]).strip()
                    if smartup_id.endswith('.0'):
                        smartup_id = smartup_id[:-2]

                    excel_name = str(row[1] or '').strip()

                    try:
                        used_count = int(row[2])
                    except (TypeError, ValueError, IndexError):
                        continue

                    if used_count < 0 or used_count > 3:
                        continue

                    # Bir ID bir necha qatorda bo'lsa eng katta progress olinadi.
                    previous = excel_data.get(smartup_id)
                    if not previous or used_count > previous['used_count']:
                        excel_data[smartup_id] = {
                            'name': excel_name,
                            'used_count': used_count,
                        }

                updated = 0
                not_found = []
                errors = []

                allowed = allowed_customers(request)

                for smartup_id, data in excel_data.items():
                    customer = allowed.filter(smartup_id=smartup_id).first()

                    if not customer:
                        not_found.append({
                            'smartup_id': smartup_id,
                            'name': data['name'],
                            'used_count': data['used_count'],
                        })
                        continue

                    try:
                        progress, old = set_admin_baseline(
                            customer,
                            data['used_count'],
                        )

                        progress._baseline_old = old
                        self.log_change(request, progress, '')
                        updated += 1

                    except ValueError as error:
                        errors.append({
                            'smartup_id': smartup_id,
                            'name': customer.full_name or customer.store_name,
                            'phone': customer.phone,
                            'error': str(error),
                        })

                result = {
                    'total': len(excel_data),
                    'updated': updated,
                    'not_found': not_found,
                    'errors': errors,
                }

                if updated:
                    self.message_user(
                        request,
                        f'{updated} ta mijoz progressi Excel orqali yangilandi.',
                        messages.SUCCESS,
                    )

            except Exception as error:
                self.message_user(
                    request,
                    f'Excel faylni o‘qishda xato: {error}',
                    messages.ERROR,
                )

        request.current_app = self.admin_site.name

        return TemplateResponse(
            request,
            'admin/customers/firstpurchaseprogress/import_excel.html',
            {
                **self.admin_site.each_context(request),
                'title': 'Mijozlar progressini Excel orqali yuklash',
                'opts': self.model._meta,
                'result': result,
            },
        )

    def get_queryset(self, request):
        return super().get_queryset(request).filter(customer__in=allowed_customers(request)).select_related('customer').annotate(successful_count=Count('usages', filter=Q(usages__state='consumed')))
    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        if db_field.name == 'customer': kwargs['queryset'] = allowed_customers(request)
        return super().formfield_for_foreignkey(db_field, request, **kwargs)
    def get_readonly_fields(self, request, obj=None):
        return (*self.readonly_fields, 'customer') if obj else self.readonly_fields
    def has_delete_permission(self, request, obj=None): return False

    @admin.display(description='Mijoz', ordering='customer__full_name')
    def customer_name(self, obj): return obj.customer.full_name or obj.customer.store_name
    @admin.display(description='Telefon', ordering='customer__phone')
    def phone(self, obj): return obj.customer.phone
    @admin.display(description='SAP ID', ordering='customer__sap_id')
    def sap_id(self, obj): return obj.customer.sap_id
    @admin.display(description='Ishlatilgan', ordering='used_count')
    def used_label(self, obj): return obj.used_count
    @admin.display(description='Band qilingan', ordering='reserved_count')
    def reserved_label(self, obj): return obj.reserved_count
    @admin.display(description='Oxirgi o‘zgarish', ordering='updated_at')
    def updated_label(self, obj): return obj.updated_at
    @admin.display(description='Qolgan')
    def remaining(self, obj): return 3 - obj.used_count
    @admin.display(description='Haqiqiy yakunlangan xaridlar')
    def successful(self, obj): return obj.usages.filter(state='consumed').count() if obj.pk else 0
    @admin.display(description='Holati')
    def activity(self, obj): return 'Faol' if obj.used_count < 3 else 'Tugagan'

    def save_model(self, request, obj, form, change):
        result, old = set_admin_baseline(obj.customer, form.cleaned_data['initial_used_count'])
        obj.__dict__.update(result.__dict__)
        obj._baseline_old = old
    def log_change(self, request, obj, message):
        super().log_change(request, obj, f'Boshlang‘ich progress: {obj._baseline_old} → {obj.initial_used_count}. Effective used: {obj.used_count}.')
    def log_addition(self, request, obj, message):
        super().log_addition(request, obj, f'Boshlang‘ich progress: mavjud emas → {obj.initial_used_count}.')
    def changeform_view(self, request, object_id=None, form_url='', extra_context=None):
        try:
            return super().changeform_view(request, object_id, form_url, extra_context)
        except ValueError as error:
            # Race-time validation in the locked service rolls back admin's transaction.
            self.message_user(request, str(error), messages.ERROR)
            return HttpResponseRedirect(request.path)

    @admin.action(description='Boshlang‘ich progressni o‘rnatish', permissions=['change'])
    def set_initial_progress(self, request, queryset):
        queryset = queryset.order_by('customer_id')
        form = BulkBaselineForm(request.POST if '_confirm' in request.POST else None)
        if '_confirm' in request.POST and form.is_valid():
            try:
                with transaction.atomic():
                    for obj in queryset:
                        updated, old = set_admin_baseline(obj.customer, form.cleaned_data['initial'])
                        updated._baseline_old = old
                        self.log_change(request, updated, '')
                self.message_user(request, f'{queryset.count()} mijozning boshlang‘ich progressi yangilandi.', messages.SUCCESS)
                return None
            except ValueError as error:
                form.add_error(None, f'Hech bir mijoz o‘zgartirilmadi. {error}')
        request.current_app = self.admin_site.name
        return TemplateResponse(request, 'admin/customers/firstpurchaseprogress/bulk_baseline.html', {
            **self.admin_site.each_context(request), 'title': 'Boshlang‘ich progressni tasdiqlash',
            'opts': self.model._meta, 'form': form, 'objects': queryset,
            'action_checkbox_name': helpers.ACTION_CHECKBOX_NAME,
        })


@admin.register(FirstPurchaseUsage)
class FirstPurchaseUsageAdmin(ModelAdmin):
    list_display = ('order_number', 'customer_name', 'sap_id', 'purchase_label', 'before_amount', 'percent', 'discount_label', 'final_amount', 'state', 'order_status', 'date_label')
    list_filter = ('state', 'order__status', 'created_at')
    search_fields = ('order__order_number', 'order__id', 'progress__customer__full_name', 'progress__customer__store_name', 'progress__customer__sap_id')
    readonly_fields = ('order', 'progress', 'purchase_number', 'before_amount', 'percent', 'discount_amount', 'final_amount', 'state', 'order_status', 'created_at', 'consumed_at', 'released_at')
    fields = readonly_fields
    actions = None
    date_hierarchy = 'created_at'
    def get_queryset(self, request):
        return super().get_queryset(request).filter(progress__customer__in=allowed_customers(request)).select_related('order', 'progress__customer')
    def has_add_permission(self, request): return False
    def has_change_permission(self, request, obj=None): return False
    def has_delete_permission(self, request, obj=None): return False
    @admin.display(description='Xarid raqami', ordering='purchase_number')
    def purchase_label(self, obj): return obj.purchase_number or '—'
    @admin.display(description='Chegirma summasi', ordering='discount_amount')
    def discount_label(self, obj): return obj.discount_amount
    @admin.display(description='Sana', ordering='created_at')
    def date_label(self, obj): return obj.created_at
    @admin.display(description='Order ID', ordering='order__order_number')
    def order_number(self, obj): return obj.order.order_number
    @admin.display(description='Mijoz')
    def customer_name(self, obj): return obj.progress.customer.full_name or obj.progress.customer.store_name
    @admin.display(description='SAP ID')
    def sap_id(self, obj): return obj.progress.customer.sap_id
    @admin.display(description='3% dan oldingi summa')
    def before_amount(self, obj): return obj.order.discount_breakdown.get('amount_before_first_purchase_discount', obj.order.total_amount + obj.discount_amount)
    @admin.display(description='Chegirma foizi')
    def percent(self, obj): return obj.order.discount_breakdown.get('first_purchase_discount', {}).get('percent', 3)
    @admin.display(description='Yakuniy summa')
    def final_amount(self, obj): return obj.order.total_amount
    @admin.display(description='Order status')
    def order_status(self, obj): return obj.order.get_status_display()


class FirstPurchaseCustomerMixin:
    @admin.display(description='Birinchi 3 xarid — 3%')
    def first_purchase_panel(self, obj):
        if not obj or not obj.pk: return 'Avval mijozni saqlang.'
        progress = FirstPurchaseProgress.objects.filter(customer=obj).first()
        if not progress:
            return format_html('Ishlatilgan: 0 / 3<br>Qolgan: 3<br>Holati: Faol<br>Baseline kiritilmagan — avtomatik 0.<br><a href="{}?customer={}">Istisno baseline kiritish</a>', reverse('admin:customers_firstpurchaseprogress_add'), obj.pk)
        return format_html('<div>Ishlatilgan: {} / 3<br>Qolgan: {}<br>Holati: {}<br>Initial/baseline progress: {}<br>Haqiqiy yakunlangan xaridlar: {}<br>Band qilingan: {}<br><a href="{}">Progressni ko‘rish</a></div>',
            progress.used_count, 3-progress.used_count, 'Faol' if progress.used_count < 3 else 'Tugagan', progress.initial_used_count,
            progress.usages.filter(state='consumed').count(), progress.reserved_count,
            reverse('admin:customers_firstpurchaseprogress_change', args=[progress.pk]))
