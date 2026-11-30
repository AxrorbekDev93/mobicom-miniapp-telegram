from django.contrib import admin,messages
from django import forms
from django.urls import path,reverse
from django.shortcuts import redirect
from django.template.response import TemplateResponse
from django.core import signing
from django.core.exceptions import ValidationError,PermissionDenied
from django.db import IntegrityError
from unfold.admin import ModelAdmin
from .adjustment_admin import AdjustmentAdminMixin
from .reporting import CashbackAnalyticsMixin
from .models import CashbackPolicy,LoyaltyAccount,LoyaltyLedger,LoyaltySettings,OrderCashback
from .imports import validate_csv,import_csv,HEADERS
from django.http import HttpResponse
import csv,io
from openpyxl import Workbook,load_workbook
def uploaded_policy_text(upload):
    if not upload.name.lower().endswith('.xlsx'):
        # Preserve existing CSV clients while offering Excel in the UI.
        if upload.name.lower().endswith('.csv'):return upload.read().decode('utf-8-sig')
        raise ValidationError('Excel (.xlsx) fayl yuklang.')
    try:
        book=load_workbook(upload,read_only=True,data_only=False)
    except Exception as exc:
        raise ValidationError('Excel faylini o‘qib bo‘lmadi.') from exc
    try:
        rows=book.active.iter_rows(values_only=True)
        header=[str(v or '').strip() for v in next(rows,())]
        while header and not header[-1]:header.pop()
        if header!=HEADERS:raise ValidationError('Excel ustunlari: '+', '.join(HEADERS))
        stream=io.StringIO(newline='');writer=csv.writer(stream);writer.writerow(HEADERS)
        count=0
        for number,row in enumerate(rows,2):
            if not any(v is not None and str(v).strip() for v in row):continue
            count+=1
            if count>10000 or number>10002:raise ValidationError('Ko‘pi bilan 10000 qator bo‘lsin.')
            if any(v is not None and str(v).strip() for v in row[5:]):raise ValidationError(f'{number}-qator: ortiqcha ustun bor.')
            values=[]
            for value in list(row[:5])+[None]*max(0,5-len(row)):
                if isinstance(value,str) and value.startswith('='):raise ValidationError(f'{number}-qator: formulani qiymatga aylantiring.')
                if value is None:value=''
                elif isinstance(value,bool):value='true' if value else 'false'
                elif isinstance(value,float) and value.is_integer():value=int(value)
                values.append(value)
            writer.writerow(values)
        return stream.getvalue()
    finally:book.close()

class Upload(forms.Form):
    file=forms.FileField(label='Excel fayl (.xlsx)')
@admin.register(CashbackPolicy)
class PolicyAdmin(ModelAdmin):
    list_display=['product','scope','store','percent','is_active','valid_from','valid_to']
    search_fields=['product__sap_id','product__name','store__store_code','store__store_name']
    list_filter=['scope','is_active','store'];list_per_page=50
    autocomplete_fields=['product','store']
    change_list_template='admin/loyalty/policy_list.html'
    def get_urls(self):return [path('import/template/',self.admin_site.admin_view(self.import_template),name='loyalty_policy_template'),path('import/',self.admin_site.admin_view(self.import_view),name='loyalty_policy_import')]+super().get_urls()
    def import_template(self,request):
        if not self.has_add_permission(request) or not self.has_change_permission(request):raise PermissionDenied
        book=Workbook()
        sheet=book.active;sheet.title='Cashback'
        sheet.append(HEADERS)
        for column in ['A','B','C','D','E']:sheet.column_dimensions[column].width=24
        sheet.freeze_panes='A2'
        stream=io.BytesIO();book.save(stream);book.close()
        response=HttpResponse(stream.getvalue(),content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
        response['Content-Disposition']='attachment; filename="cashback-template.xlsx"'
        return response
    def import_view(self,request):
        if not self.has_add_permission(request) or not self.has_change_permission(request):raise PermissionDenied
        context={**self.admin_site.each_context(request),'title':'Cashback Excel import','opts':self.model._meta,'form':Upload()}
        if request.method=='POST':
            try:
                if request.POST.get('confirmed'):
                    text=signing.loads(request.POST['confirmed'],salt=f'loyalty-import:{request.user.pk}',max_age=600)
                    count=import_csv(text)
                    from django.contrib.admin.models import LogEntry,ADDITION
                    from django.contrib.contenttypes.models import ContentType
                    LogEntry.objects.create(user_id=request.user.pk,content_type=ContentType.objects.get_for_model(self.model),object_repr='Cashback policy CSV',action_flag=ADDITION,change_message=f'Atomik import: {count} qator')
                    self.message_user(request,f'{count} qator import qilindi',messages.SUCCESS)
                    return redirect('admin:loyalty_cashbackpolicy_changelist')
                form=Upload(request.POST,request.FILES);context['form']=form
                if form.is_valid():
                    f=form.cleaned_data['file']
                    if f.size>2_000_000:raise ValidationError('Fayl 2 MB dan oshmasin')
                    text=uploaded_policy_text(f);rows=validate_csv(text)
                    context.update(count=len(rows),confirmed=signing.dumps(text,salt=f'loyalty-import:{request.user.pk}',compress=True))
            except (ValidationError,IntegrityError,signing.BadSignature,UnicodeError) as exc:
                context['error']='; '.join(exc.messages) if isinstance(exc,ValidationError) else 'Import amalga oshmadi: fayl, tasdiq yoki parallel siyosat o‘zgarishini tekshiring.'
        return TemplateResponse(request,'admin/loyalty/import.html',context)
@admin.register(LoyaltyAccount)
class AccountAdmin(CashbackAnalyticsMixin,AdjustmentAdminMixin,ModelAdmin):
    list_display=['customer_full_name','customer','identifier','balance','status'];search_fields=['customer__full_name','customer__sap_id','customer__phone'];list_filter=['status']
    list_select_related=['customer']

    @admin.display(description='Mijoz ism-familiyasi', ordering='customer__full_name')
    def customer_full_name(self, obj):
        return obj.customer.full_name.strip() or '—'

    readonly_fields=['customer','identifier','balance','created_at','updated_at']
    def has_add_permission(self,request):return False
    def has_delete_permission(self,request,obj=None):return False
@admin.register(LoyaltyLedger)
class LedgerAdmin(ModelAdmin):
    @admin.display(description='Summa')
    def base_amount(self,obj):
        from core.currency import ledger_amount, display
        return display(ledger_amount(obj))
    @admin.display(description='Oldingi balans')
    def base_before(self,obj):
        from core.currency import ledger_balances, display
        return display(ledger_balances(obj)[0])
    @admin.display(description='Keyingi balans')
    def base_after(self,obj):
        from core.currency import ledger_balances, display
        return display(ledger_balances(obj)[1])
    list_display=['account','kind','base_amount','base_before','base_after','order','created_at'];list_filter=['kind','created_at'];search_fields=['account__customer__sap_id','account__customer__full_name','order__order_number','reference']
    def has_add_permission(self,request):return False
    def has_change_permission(self,request,obj=None):return False
    def has_delete_permission(self,request,obj=None):return False
@admin.register(LoyaltySettings)
class SettingsAdmin(ModelAdmin):
    list_display=['redemption_limit','updated_at'];readonly_fields=['updated_at']
    def has_add_permission(self,request):return super().has_add_permission(request) and not LoyaltySettings.objects.exists()
    def has_delete_permission(self,request,obj=None):return False
