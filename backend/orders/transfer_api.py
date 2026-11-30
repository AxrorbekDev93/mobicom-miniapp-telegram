"""Owner-only reassignment without changing Order or OrderItem identity."""
import hashlib, json
from django.core import signing
from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from rest_framework.views import APIView
from rest_framework.response import Response
from customers.models import Customer
from stores.models import Store
from products.models import Product
from orders.models import Order, OrderManagerAccess, OrderTransfer, SmartupOrderSync
from orders.services import cancel_order, create_order_from_cart
from cart.services import CartValidationError

class TransferError(ValueError): pass

def actor_for(request):
    return Customer.objects.filter(telegram_id=getattr(request,'telegram_id',None),is_active=True,status='approved',ordermanageraccess__is_active=True).first()

def customer_data(c):
    return dict(id=c.pk,full_name=c.full_name,sap_id=c.sap_id,store_name=c.store_name,store_code=c.store_code)

def order_data(o):
    out=dict(id=o.pk,order_number=o.order_number,status=o.status,customer=customer_data(o.customer),total=str(o.total_amount),currency=o.currency,
        items=list(o.items.values('product_sap_id','product_name','quantity','store_code')))
    from .models import OrderReassignment
    out['transfer_count']=OrderReassignment.objects.filter(order=o).count()
    return out

@transaction.atomic
def perform(actor, order_id, target_id, store_code, note, expected=None, request_key=None):
    from copy import copy
    from decimal import Decimal
    from uuid import uuid4
    from stores.models import ProductStock
    from stores.stock_sources import stock_store_code
    from cart.models import CartItem
    from cart.snapshots import cart_snapshot
    from cart.services import lock_and_validate_stock
    from loyalty.models import OrderCashback,LoyaltyLedger
    from customers.models import FirstPurchaseUsage,FirstPurchaseProgress
    from customers.first_purchases import reserve_for_order
    from notifications.models import OrderNotificationJob
    from .models import OrderReassignment
    from core.currency import default_currency,money
    request_key=request_key or uuid4()
    old_customer_id=Order.objects.values_list('customer_id',flat=True).get(pk=order_id)
    list(Customer.objects.select_for_update().filter(pk__in=sorted({old_customer_id,target_id})).order_by('pk'))
    jobs=list(OrderNotificationJob.objects.select_for_update().filter(order_id=order_id))
    original=Order.objects.select_for_update().get(pk=order_id)
    if original.smartup_restore_hold:raise TransferError('Tiklangan buyurtmaning mijozini yoki omborini almashtirish bloklangan. Avval rezervni alohida solishtiring.')
    if original.customer_id!=old_customer_id:raise TransferError('Buyurtma o‘zgargan. Qayta oching.')
    previous=OrderReassignment.objects.filter(request_key=request_key).first()
    if previous:
        latest=OrderReassignment.objects.filter(order=original).order_by('-pk').first()
        if previous.order_id==original.pk and previous.pk==latest.pk and previous.actor_id==actor.pk and previous.to_customer_id_snapshot==target_id and previous.destination_store_code==store_code:
            return original,previous
        raise TransferError('Bu tasdiqlashdan keyin buyurtma yana o‘zgargan. Qayta oching.')
    if original.status not in ('new','confirmed') or original.archived_at:raise TransferError('Faqat yangi yoki tasdiqlangan buyurtmani o‘tkazish mumkin.')
    if original.currency!=default_currency():raise TransferError('Buyurtma valyutasi amaldagi valyutadan farq qiladi.')
    if any(j.group_state=='uncertain' or j.private_state=='uncertain' for j in jobs):raise TransferError('Telegram yetkazish holati noaniq. Avval xabarni tekshiring.')
    if LoyaltyLedger.objects.filter(order=original,kind='EARN').exists():raise TransferError('Keshbek allaqachon hisoblangan buyurtma. Avval hisobini tekshirish kerak.')
    if SmartupOrderSync.objects.filter(order=original).exclude(status='pending').exists():raise TransferError('Smartupga yuborilgan buyurtmani bu yerdan o‘tkazib bo‘lmaydi.')
    from django.db import connection
    with connection.cursor() as cursor:
        cursor.execute("SELECT status,write_started_at,smartup_order_id FROM smartup_smartupordersync WHERE order_id=%s FOR UPDATE",[original.pk])
        sync=cursor.fetchone()
        if sync and (sync[1] or sync[2] or sync[0] in ('processing','synced','unknown_write_result')):
            raise TransferError('Smartupga yuborish boshlangan. Bu buyurtmani qo‘lda tekshiring.')
    from django.conf import settings
    if not settings.DIRECT_ORDER_GROUP_ROUTING:raise TransferError('Buyurtma yo‘nalishi hozir o‘tkazishni qo‘llamaydi.')
    target=Customer.objects.get(pk=target_id,is_active=True,status='approved')
    if target.sap_id.startswith('LOADTEST50-'):raise TransferError('Test mijoziga o‘tkazib bo‘lmaydi.')
    store=Store.objects.get(store_code=store_code,is_active=True,sale_group__is_active=True)
    if not store.sale_group.get_topic_id_for_status(original.status):raise TransferError('Tanlangan do‘konning buyurtma guruhi sozlanmagan.')
    old_items=list(original.items.order_by('pk'))
    if not old_items:raise TransferError('Buyurtmada mahsulot yo‘q.')
    if target_id==original.customer_id and {i.store_code for i in old_items}=={store_code}:raise TransferError('Mijoz yoki do‘konni o‘zgartiring.')
    products={p.sap_id:p for p in Product.objects.filter(sap_id__in=[i.product_sap_id for i in old_items],is_active=True)}
    if len(products)!=len({i.product_sap_id for i in old_items}):raise TransferError('Buyurtmadagi ayrim mahsulotlar faol emas.')
    before=json.loads(json.dumps(dict(customer_id=original.customer_id,status=original.status,total=str(original.total_amount),updated_at=original.updated_at.isoformat(),
        items=list(original.items.order_by('pk').values()),discount=original.discount_breakdown,
        first_purchase=list(FirstPurchaseUsage.objects.filter(order=original).values()),
        cashback=list(OrderCashback.objects.filter(order=original).values()),
        promo=list(original.promo_usage.__class__.objects.filter(order=original).values()) if hasattr(original,'promo_usage') else []),default=str))
    # Lock the union first, in global row order, including aliases sharing stock.
    codes={i.stock_store_code or i.store_code for i in old_items}|{stock_store_code(store_code)}
    list(ProductStock.objects.select_for_update().filter(product__sap_id__in=products,store__store_code__in=codes).order_by('pk'))
    # Canonical release stays inside this transaction; no cancelled state is exposed.
    cancel_order(original)
    FirstPurchaseUsage.objects.filter(order=original).delete() # prior immutable snapshot retained in audit
    virtual=copy(target);virtual.store_code=store_code;virtual.region=store.region
    items=[CartItem(id=i.pk,product=products[i.product_sap_id],store=store,source_type='local',quantity=i.quantity) for i in old_items]
    stocks=lock_and_validate_stock([(i.product,store,'local',i.quantity) for i in items])
    snapshot=cart_snapshot(virtual,items,use_cashback=False,promo_code='',strict_promo=True)
    progress=FirstPurchaseProgress.objects.filter(customer=target).first()
    if snapshot['first_purchase_discount']['amount']>0 and progress and original.pk<=progress.cycle_after_order_id:
        raise TransferError('Bu buyurtma mijozning chegirma hisoblash davridan oldin ochilgan. Chegirmani alohida tekshirish kerak.')
    after=json.loads(json.dumps(dict(customer_id=target_id,store_code=store_code,total=str(snapshot['total_amount']),discount=snapshot['discount_breakdown'],items=snapshot['items'],loyalty=snapshot['loyalty']),default=str))
    digest=hashlib.sha256(json.dumps(dict(order_id=original.pk,before=before,after=after),sort_keys=True).encode()).hexdigest()
    if expected is not None and digest!=expected:raise TransferError('Narx, chegirma yoki buyurtma o‘zgardi. Qayta tekshirib tasdiqlang.')
    prices={row['id']:row for row in snapshot['items']}
    for item in old_items:
        fake=next(i for i in items if i.pk==item.pk);stock=stocks[fake.product_id,store.pk]
        stock.quantity-=item.quantity;stock.save(update_fields=['quantity','updated_at'])
        row=prices[item.pk];price=row['pricing']
        item.store_code=store_code;item.store_name=store.store_name;item.stock_store_code=stock.store.store_code;item.source_type='local'
        item.price_type=price['price_type'];item.base_price=price['base_price'];item.final_price=price['final_price'];item.discount_percent=price['discount_percent'];item.line_total=money(row['line_total'])
        item.save(update_fields=['store_code','store_name','stock_store_code','source_type','price_type','base_price','final_price','discount_percent','line_total'])
    # Keep PK, order number, creation time, status and item IDs exactly as before.
    Order.objects.filter(pk=original.pk).update(customer=target,status=before['status'],total_amount=snapshot['total_amount'],total_qty=snapshot['total_qty'],discount_breakdown=snapshot['discount_breakdown'],updated_at=timezone.now())
    original.refresh_from_db()
    reserve_for_order(original,snapshot['first_purchase_discount']['amount'])
    frozen=dict(snapshot['loyalty'])
    ordered=sorted(items,key=lambda i:(i.product.sap_id,i.store_id,i.source_type,i.pk))
    frozen['items']=[dict(row,order_item_id=item.pk,cashback_eligible=Decimal(str(row.get('cashback_percent',0)))>0) for row,item in zip(frozen['items'],ordered)]
    frozen.update(earned_calculation_version='archive-earn-v1',earned_calculation_source='loyalty.quote',earned_state='pending',
        pricing_summary={**snapshot['discount_breakdown'],'cashback_spent':frozen['cashback_spent'],'final_payable':frozen['final_payable'],'cashback_earned':frozen['cashback_to_earn']})
    OrderCashback.objects.update_or_create(order=original,defaults={'snapshot':frozen})
    event=OrderReassignment.objects.create(order=original,actor=actor,request_key=request_key,from_customer_id_snapshot=old_customer_id,to_customer_id_snapshot=target_id,destination_store_code=store_code,note=note,before=before,after=after)
    OrderNotificationJob.objects.update_or_create(order=original,defaults=dict(group_state='pending',private_state='pending',group_attempts=0,private_attempts=0,private_message_id=None,group_sent_at=None,private_sent_at=None,next_attempt_at=timezone.now(),done=False,last_error=''))
    original.transfer_digest=digest
    return original,event

class OrderManagementAPI(APIView):
    def get(self,request):
        actor=actor_for(request)
        if not actor:return Response({'detail':'Bu bo‘limga ruxsat yo‘q.'},status=403)
        mode=request.query_params.get('mode','orders');q=request.query_params.get('q','').strip()[:100]
        if mode=='options':
            return Response({'stores':list(Store.objects.filter(is_active=True,sale_group__is_active=True).values('store_code','store_name'))})
        if mode=='customers':
            if len(q)<2:return Response({'customers':[]})
            rows=Customer.objects.filter(is_active=True,status='approved').exclude(sap_id__startswith='LOADTEST50-').filter(Q(full_name__icontains=q)|Q(sap_id__icontains=q)|Q(store_name__icontains=q))
            if q.isdigit():rows=Customer.objects.filter(is_active=True,status='approved').exclude(sap_id__startswith='LOADTEST50-').filter(Q(pk=int(q))|Q(sap_id__icontains=q)|Q(phone__icontains=q))
            return Response({'customers':[customer_data(c) for c in rows[:30]]})
        rows=Order.objects.select_related('customer').prefetch_related('items').filter(status__in=['new','confirmed'],archived_at__isnull=True).exclude(customer__sap_id__startswith='LOADTEST50-')
        if q:rows=rows.filter(Q(order_number__icontains=q)|Q(customer__full_name__icontains=q)|Q(customer__sap_id__icontains=q))
        return Response({'orders':[order_data(o) for o in rows.order_by('-pk')[:50]]})

    def post(self,request):
        actor=actor_for(request)
        if not actor:return Response({'detail':'Bu bo‘limga ruxsat yo‘q.'},status=403)
        data=request.data
        try:
            if not isinstance(data,dict):raise TransferError('Noto‘g‘ri so‘rov.')
            order_id=int(data['order_id']);target_id=int(data['customer_id']);store=str(data['store_code']);note=str(data.get('note','')).strip()[:500]
            if not (0<order_id<2**63 and 0<target_id<2**63):raise TransferError('ID noto‘g‘ri.')
            if not note:raise TransferError('O‘tkazish sababini yozing.')
            if data.get('action')=='preview':
                with transaction.atomic():
                    from uuid import uuid4
                    request_key=str(uuid4())
                    order,transfer=perform(actor,order_id,target_id,store,note,request_key=request_key)
                    if not hasattr(order,'transfer_digest'):raise TransferError('Buyurtma allaqachon o‘tkazilgan.')
                    result=order_data(order)
                    token=signing.dumps(dict(actor=actor.pk,order=order_id,target=target_id,store=store,digest=order.transfer_digest,note=note,request_key=request_key),salt='order-reassignment-v2')
                    transaction.set_rollback(True)
                return Response({'preview':result,'token':token})
            if data.get('action')!='confirm':raise TransferError('Noma’lum amal.')
            token=signing.loads(data.get('token',''),salt='order-reassignment-v2',max_age=300)
            if any(token[k]!=v for k,v in dict(actor=actor.pk,order=order_id,target=target_id,store=store,note=note).items()):raise TransferError('Tasdiqlash ma’lumoti mos emas.')
            order,transfer=perform(actor,order_id,target_id,store,note,token['digest'],token['request_key'])
            return Response({'order':order_data(order),'original_order_id':order_id,'detail':'Buyurtma o‘tkazildi.'})
        except signing.BadSignature:return Response({'detail':'Tasdiqlash muddati tugagan. Qayta tekshiring.'},status=409)
        except CartValidationError as exc:return Response({'detail':'Yangi do‘konda qoldiq yoki narx mos emas. Buyurtma o‘zgarmadi.','issues':exc.response()},status=409)
        except (KeyError,TypeError,ValueError,Order.DoesNotExist,Customer.DoesNotExist,Store.DoesNotExist) as exc:
            return Response({'detail':str(exc) if isinstance(exc,TransferError) else 'Mijoz, buyurtma yoki do‘konni tekshiring. O‘zgarish saqlanmadi.'},status=409)
