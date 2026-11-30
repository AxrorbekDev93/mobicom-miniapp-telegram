from copy import copy
from django import forms
from django.contrib import messages
from django.core.exceptions import PermissionDenied,ValidationError
from django.core.paginator import Paginator
from django.db.models import Count,Q,Min,Max
from django.http import HttpResponseNotAllowed,JsonResponse,Http404
from django.shortcuts import render,redirect
from django.urls import reverse,path
from django.utils.html import strip_tags
from .models import BroadcastMessage,BroadcastLog
from .audience import select_customers,select_pending_customers
from .broadcast_jobs import enqueue

STATUS={'draft':'Qoralama','queued':'Navbatda','sending':'Yuborilmoqda','sent':'Yakunlangan','failed':'Xatolik'}
CART={'all':'Savat bo‘yicha cheklov yo‘q','nonempty':'Faqat savatida mahsulot borlar','empty':'Savatida mahsulot borlar chiqarilgan'}

def build_console_form(base):
    class ConsoleForm(base):
        audience_scope=forms.ChoiceField(label='Asosiy auditoriya',choices=[('active','Barcha faol mijozlar'),('ordered','Buyurtmasi bor faol mijozlar'),('single','Bitta mijoz')])
        def __init__(self,*args,**kwargs):
            if args and args[0] is not None:
                data=args[0].copy()
                if data.get('audience_scope') not in ('single','legacy'):data['customer']=''
                args=(data,*args[1:])
            elif kwargs.get('data') is not None:
                data=kwargs['data'].copy()
                if data.get('audience_scope') not in ('single','legacy'):data['customer']=''
                kwargs['data']=data
            super().__init__(*args,**kwargs)
            self._legacy_flags={k:getattr(self.instance,k) for k in ('target_all','target_active','target_has_orders')}
            legacy=bool(self.instance.pk and not self.instance.customer_id and not self.instance.target_all and not self.instance.target_active)
            if legacy:self.fields['audience_scope'].choices=[*self.fields['audience_scope'].choices,('legacy','Saqlangan eski auditoriya')]
            self.initial['audience_scope']='legacy' if legacy else 'single' if self.instance.customer_id else 'ordered' if self.instance.target_has_orders else 'active'
            labels={'title':'Ichki sarlavha','message':'Xabar matni','image':'Rasm · ixtiyoriy','customer':'Mijoz','include_webapp_button':'Mini app tugmasini qo‘shish','webapp_destination':'Tugma qayerga ochilsin?','webapp_product':'Mahsulot','cart_filter':'Savat bo‘yicha tanlash'}
            for name,field in self.fields.items():
                field.widget.attrs.pop('style',None)
                if name in labels:field.label=labels[name]
                if name in ('target_all','target_active','target_has_orders'):field.widget=forms.HiddenInput()
                widget=field.widget
                for flag in ('can_add_related','can_change_related','can_delete_related','can_view_related'):
                    if hasattr(widget,flag):setattr(widget,flag,False)
            self.fields['image'].widget.attrs['accept']='image/*'
            self.fields['cart_filter'].widget=forms.RadioSelect(choices=self.fields['cart_filter'].choices)
        def clean(self):
            data=super().clean()
            if self.instance.pk and self.instance.status in ('queued','sending','sent'):
                raise forms.ValidationError('Navbatdagi yoki yakunlangan xabarni tahrirlash uchun nusxa yarating.')
            scope=data.get('audience_scope')
            if scope=='legacy':data.update(self._legacy_flags)
            elif scope in ('active','ordered','single'):
                data.update(target_all=True,target_active=False,target_has_orders=scope=='ordered')
                if scope!='single':data['customer']=None
                elif not data.get('customer'):self.add_error('customer','Bitta mijozni tanlang.')
            return data
    return ConsoleForm

class BroadcastConsoleMixin:
    change_form_template='admin/notifications/broadcastmessage/console_form.html'
    def get_queryset(self,request):
        return super().get_queryset(request).select_related('customer').annotate(
            sent_count=Count('logs__telegram_id',distinct=True,filter=Q(logs__status='sent')),
            failed_count=Count('logs__telegram_id',distinct=True,filter=Q(logs__status='failed')),
            last_delivery=Max('logs__sent_at')).order_by('-created_at','-pk')

    def console_object(self,obj):
        obj.status_label=STATUS.get(obj.status,obj.status);obj.cart_label=CART.get(obj.cart_filter,'Noto‘g‘ri filtr')
        obj.audience_label='Bitta mijoz' if obj.customer_id else 'Buyurtmasi bor mijozlar' if obj.target_has_orders else 'Faol mijozlar' if obj.target_all or obj.target_active else 'Saqlangan auditoriya'
        return obj

    def changelist_view(self,request,extra_context=None):
        if request.method!='GET':return super().changelist_view(request,extra_context=extra_context)
        if not self.has_view_or_change_permission(request):raise PermissionDenied
        q=request.GET.get('q','').strip()[:200];status=request.GET.get('status','');cart=request.GET.get('cart','')
        queryset=self.get_queryset(request)
        counts=queryset.aggregate(total=Count('pk',distinct=True),draft=Count('pk',distinct=True,filter=Q(status='draft')),sent=Count('pk',distinct=True,filter=Q(status='sent')),busy=Count('pk',distinct=True,filter=Q(status__in=['sending','queued'])))
        if q:queryset=queryset.filter(Q(title__icontains=q)|Q(message__icontains=q))
        if status:
            if status not in STATUS:return JsonResponse({'error':'INVALID_STATUS'},status=400)
            queryset=queryset.filter(status=status)
        if cart:
            if cart not in CART:return JsonResponse({'error':'INVALID_CART_FILTER'},status=400)
            queryset=queryset.filter(cart_filter=cart)
        page=Paginator(queryset,12).get_page(request.GET.get('page',1))
        rows=[self.console_object(obj) for obj in page]
        context={**self.admin_site.each_context(request),'title':'Broadcastlar','rows':rows,'counts':counts,'page':page,'q':q,'chosen_status':status,'chosen_cart':cart,'status_choices':STATUS.items(),'cart_choices':CART.items(),'can_add':self.has_add_permission(request),'opts':self.model._meta}
        for key,delta in [('prev',-1),('next',1)]:
            n=page.number+delta
            if 1<=n<=page.paginator.num_pages:
                query=request.GET.copy();query['page']=n;context[key]='?'+query.urlencode()
        return render(request,'admin/notifications/broadcastmessage/change_list.html',context)

    def changeform_view(self,request,object_id=None,form_url='',extra_context=None):
        obj=self.get_object(request,object_id) if object_id else None
        if object_id and obj is None:raise Http404
        context=dict(extra_context or {})
        context.update(console_original=self.console_object(obj) if obj else None,
                       audience_preview_html=self.audience_preview(obj),title='Broadcastni tahrirlash' if obj else 'Yangi broadcast')
        return super().changeform_view(request,object_id,form_url,extra_context=context)

    def console_urls(self):
        return [path('<int:object_id>/duplicate/',self.admin_site.admin_view(self.duplicate_view),name='notifications_broadcast_duplicate'),
                path('<int:object_id>/delivery-status/',self.admin_site.admin_view(self.delivery_status),name='notifications_broadcast_status')]

    def delivery_status(self,request,object_id):
        if request.method!='GET':return HttpResponseNotAllowed(['GET'])
        obj=self.get_object(request,str(object_id))
        if obj is None:raise Http404
        if not self.has_view_or_change_permission(request,obj):raise PermissionDenied
        r=JsonResponse({'status':obj.status,'label':STATUS.get(obj.status,obj.status),'sent':obj.sent_count,'failed':obj.failed_count})
        r['Cache-Control']='no-store, private';return r

    def duplicate_view(self,request,object_id):
        if request.method!='POST':return HttpResponseNotAllowed(['POST'])
        obj=self.get_object(request,str(object_id))
        if obj is None:raise Http404
        if not self.has_view_or_change_permission(request,obj) or not self.has_add_permission(request):raise PermissionDenied
        values={f.name:getattr(obj,f.name) for f in self.model._meta.fields if f.name not in ('id','status','created_at','sent_at')}
        values['title']=(obj.title+' · nusxa')[:255]
        clone=self.model.objects.create(**values,status='draft')
        return redirect(reverse('admin:notifications_broadcastmessage_change',args=[clone.pk]))

    def send_now_view(self,request,object_id):return self.confirm_queue(request,object_id,False)
    def retry_send_view(self,request,object_id):return self.confirm_queue(request,object_id,True)
    def confirm_queue(self,request,object_id,retry):
        obj=self.get_object(request,str(object_id))
        if obj is None:raise Http404
        if not self.has_change_permission(request,obj):raise PermissionDenied
        if request.method not in ('GET','POST'):return HttpResponseNotAllowed(['GET','POST'])
        error=''
        if request.method=='POST':
            if request.POST.get('confirm')!=str(obj.pk):return JsonResponse({'error':'CONFIRMATION_REQUIRED'},status=400)
            try:enqueue(obj.pk,retry=retry)
            except ValidationError as exc:error=' '.join(exc.messages)
            else:
                self.message_user(request,'Broadcast navbatga olindi. Yuborish fonda davom etadi. Ro‘yxatdan holatini ko‘rishingiz mumkin.',level=messages.SUCCESS)
                return redirect(reverse('admin:notifications_broadcastmessage_change',args=[obj.pk]))
        count=select_pending_customers(obj).count()
        matching=select_customers(obj).count()
        return render(request,'admin/notifications/broadcastmessage/confirm.html',{**self.admin_site.each_context(request),'title':'Yuborishni tekshirish','obj':self.console_object(obj),'count':count,'matching':matching,'already_sent':matching-count,'error':error,'retry':retry,'opts':self.model._meta})

    def enqueue_selected(self,request,queryset,retry=False):
        if not self.has_change_permission(request):raise PermissionDenied
        queued=0;skipped=0
        for obj in queryset:
            try:enqueue(obj.pk,retry=retry);queued+=1
            except ValidationError:skipped+=1
        self.message_user(request,f'Navbatga olindi: {queued}. O‘tkazib yuborildi: {skipped}.')
