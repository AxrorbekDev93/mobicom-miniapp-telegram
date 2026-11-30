"""Owner's Django admin UI for transferring an existing order in place."""
from uuid import uuid4
from django import forms
from django.contrib import messages
from django.core import signing
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Q
from django.http import JsonResponse, HttpResponseNotAllowed
from django.shortcuts import get_object_or_404, redirect
from django.template.response import TemplateResponse
from django.urls import path, reverse
from django.utils.html import format_html
from customers.models import Customer
from stores.models import Store
from orders.models import Order,OrderReassignment
from orders.transfer_api import perform,TransferError,order_data
from cart.services import CartValidationError

SALT='admin-order-reassignment-v1'
def can_transfer(user):
    return bool(user.is_active and user.is_staff and user.is_superuser and user.pk==1 and user.username=='najimov')

def eligible_customers():
    return Customer.objects.filter(is_active=True,status='approved').exclude(sap_id__startswith='LOADTEST50-')

class TransferForm(forms.Form):
    customer_id=forms.IntegerField(label='Mijoz IDsi',min_value=1,max_value=2**63-1,widget=forms.NumberInput(attrs={'autocomplete':'off'}))
    store=forms.ModelChoiceField(label='Jo‘natadigan do‘kon',queryset=Store.objects.none(),empty_label='Do‘konni tanlang')
    note=forms.CharField(label='O‘tkazish sababi',max_length=500,widget=forms.Textarea(attrs={'rows':3,'placeholder':'Masalan: buyurtma noto‘g‘ri mijozga tushgan'}))
    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs)
        self.fields['store'].queryset=Store.objects.filter(is_active=True,sale_group__is_active=True).order_by('store_name')
    def clean_customer_id(self):
        pk=self.cleaned_data['customer_id']
        if not eligible_customers().filter(pk=pk).exists():raise forms.ValidationError('Faol, ro‘yxatdan o‘tgan mijozni tanlang.')
        return pk

class OrderTransferAdminMixin:
    change_form_template='admin/orders/order/transfer_change_form.html'
    def get_urls(self):
        return [path('transfer/customers/',self.admin_site.admin_view(self.transfer_customers),name='orders_order_transfer_customers'),
            path('<int:object_id>/transfer/',self.admin_site.admin_view(self.transfer_view),name='orders_order_transfer')]+super().get_urls()
    def get_list_display(self,request):
        fields=tuple(super().get_list_display(request))
        return fields+('transfer_action',) if can_transfer(request.user) else fields
    def transfer_action(self,obj):
        if obj.status not in ('new','confirmed') or obj.archived_at or obj.smartup_restore_hold:return '—'
        return format_html('<a class="ot-order-link" href="{}">Mijoz / do‘konga o‘tkazish</a>',reverse('admin:orders_order_transfer',args=[obj.pk]))
    transfer_action.short_description='Buyurtmani o‘tkazish'
    def change_view(self,request,object_id,form_url='',extra_context=None):
        obj=self.get_object(request,object_id)
        ctx=dict(extra_context or {})
        if obj and can_transfer(request.user) and obj.status in ('new','confirmed') and not obj.archived_at and not obj.smartup_restore_hold:
            ctx['order_transfer_url']=reverse('admin:orders_order_transfer',args=[obj.pk])
        return super().change_view(request,object_id,form_url,ctx)
    def transfer_customers(self,request):
        if not can_transfer(request.user):raise PermissionDenied
        if request.method!='GET':return HttpResponseNotAllowed(['GET'])
        q=request.GET.get('q','').strip()[:100]
        if len(q)<2:return JsonResponse({'customers':[]})
        match=Q(full_name__icontains=q)|Q(sap_id__icontains=q)|Q(store_name__icontains=q)|Q(phone__icontains=q)
        if q.isdigit() and len(q)<19:match|=Q(pk=int(q))
        rows=eligible_customers().filter(match).order_by('full_name')[:30]
        return JsonResponse({'customers':[dict(id=c.pk,label=f'{c.full_name} · ID {c.pk} · {c.sap_id} · {c.store_name}',store_code=c.store_code) for c in rows]})
    def transfer_view(self,request,object_id):
        if not can_transfer(request.user):raise PermissionDenied
        if request.method not in ('GET','POST'):return HttpResponseNotAllowed(['GET','POST'])
        order=get_object_or_404(self.get_queryset(request).select_related('customer').prefetch_related('items'),pk=object_id)
        if not self.has_change_permission(request,order):raise PermissionDenied
        stores=list(order.items.values_list('store_code',flat=True).distinct())
        initial_store=Store.objects.filter(store_code=stores[0]).first() if len(stores)==1 else None
        form=TransferForm(request.POST if request.method=='POST' else None,initial=dict(customer_id=order.customer_id,store=initial_store))
        preview=None;token='';target=None;destination=None
        if request.method=='POST' and form.is_valid():
            target=eligible_customers().get(pk=form.cleaned_data['customer_id']);destination=form.cleaned_data['store'];note=form.cleaned_data['note']
            actor=Customer.objects.get(pk=1,full_name='Alisher Najimov',is_active=True,status='approved')
            try:
                if request.POST.get('action')=='preview':
                    with transaction.atomic():
                        key=str(uuid4())
                        moved,event=perform(actor,order.pk,target.pk,destination.store_code,note,request_key=key)
                        preview=order_data(moved)
                        token=signing.dumps(dict(user=request.user.pk,actor=actor.pk,order=order.pk,target=target.pk,store=destination.store_code,note=note,key=key,digest=moved.transfer_digest),salt=SALT)
                        transaction.set_rollback(True)
                elif request.POST.get('action')=='confirm':
                    bound=signing.loads(request.POST.get('token',''),salt=SALT,max_age=300)
                    expected=dict(user=request.user.pk,actor=actor.pk,order=order.pk,target=target.pk,store=destination.store_code,note=note)
                    if any(bound.get(k)!=v for k,v in expected.items()):raise TransferError('Tasdiqlash ma’lumoti mos emas. Qayta tekshiring.')
                    with transaction.atomic():
                        already=OrderReassignment.objects.filter(request_key=bound['key']).exists()
                        moved,event=perform(actor,order.pk,target.pk,destination.store_code,note,bound['digest'],bound['key'])
                        if not already:self.log_change(request,moved,f'Buyurtma raqami saqlanib o‘tkazildi. Mijoz ID: {event.from_customer_id_snapshot} → {target.pk}. Do‘kon: {destination.store_code}. Sabab: {note}')
                    self.message_user(request,f'{moved.order_number} buyurtmasi {target.full_name} mijozga o‘tkazildi. Buyurtma raqami va IDsi saqlandi.',messages.SUCCESS)
                    return redirect('admin:orders_order_change',object_id=moved.pk)
                else:raise TransferError('Avval summani va qoldiqni tekshiring.')
            except signing.BadSignature:form.add_error(None,'Tasdiqlash muddati tugagan. Qayta tekshiring.')
            except CartValidationError as exc:
                text='Tanlangan do‘konda qoldiq yoki narx mos emas. Buyurtma o‘zgarmadi.'
                for row in exc.items:text+=f" {row.get('sap_id','')}: {row.get('available_quantity','mavjud emas')} ta qoldi."
                form.add_error(None,text)
            except (TransferError,ValueError,KeyError) as exc:
                form.add_error(None,str(exc) if isinstance(exc,TransferError) else 'Hisobni qayta tekshiring. Buyurtma o‘zgarmadi.')
        if target is None:
            raw=form['customer_id'].value()
            if str(raw or '').isdigit() and len(str(raw))<19:target=eligible_customers().filter(pk=int(raw)).first()
        return TemplateResponse(request,'admin/orders/transfer.html',{
            **self.admin_site.each_context(request),'title':'Buyurtmani boshqa mijoz / do‘konga o‘tkazish','opts':self.model._meta,
            'original':order,'order':order,'form':form,'preview':preview,'token':token,'target':target,'destination':destination,
            'search_url':reverse('admin:orders_order_transfer_customers'),'back_url':reverse('admin:orders_order_change',args=[order.pk]),
            'reset_url':reverse('admin:orders_order_transfer',args=[order.pk]),
        })
