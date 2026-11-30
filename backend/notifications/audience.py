"""Single recipient query for preview/send/retry. No send or mutation here."""
import re
from django.http import JsonResponse
from django import forms
from customers.models import Customer
from stores.models import Store
from django.db.models import Exists,OuterRef
from cart.models import CartItem

def normalize_region(value):
    value=str(value or '').strip().lower()
    compact=re.sub(r"[\s‘’ʻʼ'`-]",'',value)
    aliases={'toshkent':'tashkent','toshkentshahri':'tashkent','toshkentviloyati':'tashkent_region','qoraqalpogiston':'qoraqalpogiston'}
    for key,label in Store.BROADCAST_REGION_CHOICES:
        aliases[re.sub(r"[\s‘’ʻʼ'`-]",'',label.lower())]=key
    if compact in aliases:return aliases[compact]
    if compact.endswith('viloyati') and compact[:-8] in aliases:return aliases[compact[:-8]]
    return aliases.get(compact,value)

def region_choices(current=None):
    choices=[('','Barcha viloyatlar / hududlar')]+list(Store.BROADCAST_REGION_CHOICES)
    current=normalize_region(current)
    if current and current not in dict(choices):choices.append((current,'Eski qiymat: '+current))
    return choices

def store_choices(current=None):
    rows=[('','Barcha do‘konlar')]+[(s.store_code,f'{s.store_code} — {s.store_name}') for s in Store.objects.filter(is_active=True).order_by('store_name','store_code')]
    current=str(current or '').strip()
    if current and current not in dict(rows):rows.append((current,current+' — eski / faol bo‘lmagan kod'))
    return rows

def select_customers(message):
    qs=Customer.objects.all().order_by('id')
    if message.customer_id:qs=qs.filter(pk=message.customer_id)
    if message.target_all or message.target_active:qs=qs.filter(is_active=True)
    if message.target_has_orders:qs=qs.filter(orders__isnull=False)
    code=str(message.store_code or '').strip()
    store=Store.objects.filter(store_code=code).first() if code else None
    region=normalize_region(message.region)
    # A regionless store always remains an exact store scope, never all customers.
    if store and not store.broadcast_region:region=''
    if region=='viloyat':qs=qs.filter(region__iexact='viloyat') # Existing saved legacy pricing-group scope only.
    elif region in dict(Store.BROADCAST_REGION_CHOICES):qs=qs.filter(store_code__in=Store.objects.filter(broadcast_region=region).values('store_code'))
    elif region:qs=qs.none() # Unknown non-empty input can never broaden a send.
    if code:qs=qs.filter(store_code=code)
    mode=getattr(message,'cart_filter','all')
    if mode not in ('all','nonempty','empty'):return qs.none()
    if mode!='all':
        has_cart=Exists(CartItem.objects.filter(cart__customer_id=OuterRef('pk'),quantity__gt=0))
        qs=qs.filter(has_cart if mode=='nonempty' else ~has_cart)
    return qs.distinct()

def select_pending_customers(message):
    qs=select_customers(message)
    if message.pk:
        from .models import BroadcastLog
        qs=qs.exclude(telegram_id__in=BroadcastLog.objects.filter(broadcast_id=message.pk,status='sent').values('telegram_id'))
    return qs

def preview_response(request):
    if request.method!='GET':return JsonResponse({'error':'METHOD_NOT_ALLOWED'},status=405)
    from .models import BroadcastMessage
    data=request.GET
    if set(data)-{'region','store_code','customer','target_all','target_active','target_has_orders','cart_filter','audience_scope'}:return JsonResponse({'error':'INVALID_FILTER'},status=400)
    region=normalize_region(data.get('region',''));code=data.get('store_code','').strip()
    if region and region not in dict(Store.BROADCAST_REGION_CHOICES) and region!='viloyat':return JsonResponse({'error':'INVALID_REGION'},status=400)
    store=Store.objects.filter(store_code=code).first() if code else None
    if code and store is None:return JsonResponse({'error':'INVALID_STORE'},status=400)
    if store and not store.broadcast_region:region=''
    elif store and region and store.broadcast_region!=region:return JsonResponse({'error':'STORE_REGION_MISMATCH'},status=400)
    customer=data.get('customer','')
    if customer and (not re.fullmatch(r'[1-9][0-9]{0,17}',customer) or not Customer.objects.filter(pk=customer).exists()):return JsonResponse({'error':'INVALID_CUSTOMER'},status=400)
    flags={}
    for key in ['target_all','target_active','target_has_orders']:
        value=data.get(key,'1' if key=='target_all' else '0')
        if value not in ['0','1']:return JsonResponse({'error':'INVALID_FILTER'},status=400)
        flags[key]=value=='1'
    scope=data.get('audience_scope','')
    if scope in ('active','ordered','single'):
        flags={'target_all':True,'target_active':False,'target_has_orders':scope=='ordered'}
        if scope=='single' and not customer:return JsonResponse({'error':'SELECT_CUSTOMER'},status=400)
        if scope!='single':customer=None
    elif scope not in ('','legacy'):return JsonResponse({'error':'INVALID_SCOPE'},status=400)
    cart=data.get('cart_filter','all')
    if cart not in ('all','nonempty','empty'):return JsonResponse({'error':'INVALID_CART_FILTER'},status=400)
    message=BroadcastMessage(region=region,store_code=code,customer_id=customer or None,cart_filter=cart,**flags)
    response=JsonResponse({'count':select_customers(message).count(),'region_applied':bool(region),'store_code':code})
    response['Cache-Control']='private, no-store';return response
