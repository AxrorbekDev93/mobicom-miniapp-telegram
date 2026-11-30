"""Admin request UI: only web models and SELECT-only Connector evidence."""
from datetime import timedelta
from django import forms
from django.core.exceptions import PermissionDenied
from django.db import connection, transaction
from django.shortcuts import redirect, get_object_or_404
from django.template.response import TemplateResponse
from django.urls import reverse
from django.utils import timezone
from orders.models import Order
from .models import ManualHandoff
from .source import parse_json

PERMISSION = 'smartup_analytics.link_manual_smartup_order'
def can_link(user):
    return user.is_active and user.is_staff and user.has_perm(PERMISSION)

class LinkForm(forms.Form):
    order_number = forms.CharField(label='Mini App order', max_length=50)
    deal_id = forms.RegexField(r'^[1-9][0-9]*$', label='Smartup Deal ID', max_length=255)
    customer_id = forms.RegexField(r'^[1-9][0-9]*$', label='Smartup Customer ID', max_length=255)


def summary(order):
    with connection.cursor() as c:
        c.execute('SELECT id,original_amounts FROM smartup_smartupordersync WHERE order_id=%s', [order.pk])
        row=c.fetchone()
        if not row:return {'missing':True}
        c.execute('SELECT product_sap_id,product_name,quantity,base_price,final_price,line_total,store_code FROM smartup_smartuporderitemsnapshot WHERE sync_id=%s ORDER BY source_order_item_id',[row[0]])
        items=[dict(zip([x[0] for x in c.description],v)) for v in c.fetchall()]
    source=parse_json(row[1]) or {}
    return {'items':items,'source':source,'cashback':source.get('cashback',{}),'loyalty_items':source.get('loyalty_items',[]),'missing':not items}


def view(model_admin, request):
    if not can_link(request.user):raise PermissionDenied
    ctx=model_admin.context(request,'Smartup orderini ulash')
    ctx['dashboard_url']=reverse('admin:smartup_analytics_orderchanges_changelist')
    form=LinkForm(request.POST if request.method=='POST' and request.POST.get('action')=='verify' else None,
                  initial={'order_number':request.GET.get('order_number','')})
    row=None;order=None
    if request.method=='POST':
        if request.POST.get('action')=='confirm':
            with transaction.atomic():
                row=get_object_or_404(ManualHandoff.objects.select_for_update(),pk=request.POST.get('request_id'),linked_by=request.user)
                if row.status=='VERIFIED' and row.expires_at>timezone.now():
                    row.status='LINK_PENDING';row.save(update_fields=['status'])
            return redirect(reverse('admin:smartup_analytics_manual_link')+'?request_id='+str(row.pk))
        if form.is_valid():
            order=Order.objects.select_related('customer').filter(order_number=form.cleaned_data['order_number']).first()
            if not order:form.add_error('order_number','Buyurtma topilmadi.')
            else:
                row=ManualHandoff.objects.create(**form.cleaned_data,order_id=order.pk,
                    customer_name=order.customer.full_name or '',linked_by=request.user,expires_at=timezone.now()+timedelta(minutes=15))
                return redirect(reverse('admin:smartup_analytics_manual_link')+'?request_id='+str(row.pk))
    elif request.method not in ('GET','HEAD'):
        from django.http import HttpResponseNotAllowed
        return HttpResponseNotAllowed(['GET','HEAD','POST'])
    if request.GET.get('request_id'):
        row=get_object_or_404(ManualHandoff,pk=request.GET['request_id'],linked_by=request.user)
        order=Order.objects.select_related('customer').filter(pk=row.order_id).first()
    if not order and request.GET.get('order_number'):
        order=Order.objects.select_related('customer').filter(order_number=request.GET['order_number']).first()
        if not order:ctx['search_error']='Buyurtma topilmadi.'
    if order:
        ctx.update(order=order,original_evidence=summary(order),customer_phone=getattr(order.customer,'phone',''),customer_smartup_id=getattr(order.customer,'smartup_id',''))
    ctx.update(form=form,handoff=row,can_confirm=bool(row and row.status=='VERIFIED' and row.expires_at>timezone.now()))
    return TemplateResponse(request,'admin/smartup_analytics/handoff.html',ctx)
