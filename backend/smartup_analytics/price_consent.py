from core.currency import label
"""Customer-bound consent for canonical Mini App repricing of quarantined orders."""
import copy,hashlib,json,uuid
from datetime import timedelta
from decimal import Decimal
from types import SimpleNamespace
from django.db import transaction,connection
from django.utils import timezone
from .models import BranchReview,BranchReviewEvent
from .branch_review import telegram

def digest(value):
    return hashlib.sha256(json.dumps(value,sort_keys=True,ensure_ascii=False,default=str,separators=(',',':')).encode()).hexdigest()

def money(value):return format(Decimal(str(value)),',.2f').replace(',',' ').replace('.',',')

def calculate(order,target):
    from core.currency import default_currency
    if order.currency != default_currency():
        raise ValueError('PRICE_CONSENT_LEGACY_CURRENCY_MANUAL_REVIEW')
    from pricing.services import build_price_maps,calculate_final_price
    from pricing.first_purchase import apply_first_purchase,checkout_breakdown
    from loyalty.services import quote
    from loyalty.models import OrderCashback,LoyaltyLedger
    from loyalty.services import remaining_redemption
    from products.models import Product
    from stores.models import Store,ProductStock
    if order.status!='new' or order.discount_breakdown.get('promo'):raise ValueError('PRICE_CONSENT_MANUAL_REVIEW')
    store=Store.objects.get(store_code=target,is_active=True)
    customer=copy.copy(order.customer);customer.region=store.region
    items=list(order.items.order_by('pk'))
    if not items or any(i.source_type!='local' for i in items):raise ValueError('PRICE_CONSENT_MANUAL_REVIEW')
    products={p.sap_id:p for p in Product.objects.filter(sap_id__in=[i.product_sap_id for i in items],is_active=True)}
    if len(products)!=len({i.product_sap_id for i in items}):raise ValueError('PRICE_CONSENT_PRODUCT_UNAVAILABLE')
    previous=OrderCashback.objects.get(order=order).snapshot
    if previous.get('earned_state')!='pending':raise ValueError('PRICE_CONSENT_MANUAL_REVIEW')
    from stores.stock_sources import stock_store_code
    physical=stock_store_code(target)
    stocks=dict(ProductStock.objects.filter(store__store_code=physical,product_id__in=[p.pk for p in products.values()]).values_list('product_id','quantity'))
    required={};own={}
    for item in items:
        pid=products[item.product_sap_id].pk;required[pid]=required.get(pid,0)+item.quantity
        if (item.stock_store_code or item.store_code)==physical:own[pid]=own.get(pid,0)+item.quantity
    short={pid for pid,qty in required.items() if stocks.get(pid,0)+own.get(pid,0)<qty}
    removed=[{'id':i.pk,'sap_id':i.product_sap_id,'name':i.product_name,'quantity':i.quantity,
        'available':max(0,stocks.get(products[i.product_sap_id].pk,0)+own.get(products[i.product_sap_id].pk,0))}
        for i in items if products[i.product_sap_id].pk in short]
    kept=[i for i in items if products[i.product_sap_id].pk not in short]
    if not kept:raise ValueError('PRICE_CONSENT_NO_AVAILABLE_ITEMS')
    if (Decimal(previous['final_payable'])!=order.total_amount or
        sum((i.line_total for i in items),Decimal(0))!=Decimal(previous['amount_before_cashback']) or
        Decimal(previous['amount_before_cashback'])-Decimal(previous['cashback_spent'])!=order.total_amount):
        raise ValueError('PRICE_CONSENT_MANUAL_REVIEW')
    entries=list(LoyaltyLedger.objects.filter(order=order,kind='SPEND',reversal__isnull=True).select_related('account'))
    if (any(e.account.customer_id!=order.customer_id for e in entries) or
        sum((remaining_redemption(e) for e in entries),Decimal(0))!=Decimal(previous['cashback_spent']) or
        LoyaltyLedger.objects.filter(order=order,kind='EARN').exists()):raise ValueError('PRICE_CONSENT_MANUAL_REVIEW')
    maps=build_price_maps([p.pk for p in products.values()],customer)
    virtual=[];rows=[]
    for i in kept:
        product=products[i.product_sap_id];pricing=calculate_final_price(product,customer,price_maps=maps)
        if pricing['base_price']<=0 or pricing['final_price']<=0:raise ValueError('PRICE_CONSENT_PRODUCT_UNAVAILABLE')
        virtual.append(SimpleNamespace(pk=i.pk,product=product,product_id=product.pk,store=store,store_id=store.pk,source_type=i.source_type,quantity=i.quantity))
        rows.append({'id':i.pk,'sap_id':i.product_sap_id,'quantity':i.quantity,'source_type':i.source_type,'store_code':target,
            'pricing':pricing,'line_total':pricing['final_price']*i.quantity})
    promotion=apply_first_purchase(customer,rows,reserved_order=order)
    breakdown=checkout_breakdown(rows,promotion)
    loyalty=quote(customer,virtual,rows,bool(previous.get('use_cashback')),reserved_order=order)
    for row,old in zip(rows,kept):
        row['order_item_id']=old.pk
    body=json.loads(json.dumps({'rows':rows,'removed':removed,'loyalty':loyalty,'breakdown':breakdown,'target':target,'store_name':store.store_name,'customer_id':customer.pk,'customer_telegram_id':customer.telegram_id,'customer_smartup_id':customer.smartup_id},default=str))
    baseline={'order_id':order.pk,'total':str(order.total_amount),'breakdown':order.discount_breakdown,'snapshot':previous,
        'items':[{'id':i.pk,'sku':i.product_sap_id,'qty':i.quantity,'store':i.store_code,'stock':i.stock_store_code,
         'base':str(i.base_price),'final':str(i.final_price),'line':str(i.line_total)} for i in items]}
    significant=copy.deepcopy(body);significant['loyalty'].pop('balance',None)
    body['fingerprint']=digest(significant);body['baseline']=digest(baseline)
    body['old_total']=str(order.total_amount);body['new_total']=loyalty['final_payable']
    body['requires_consent']=bool(removed) or any(Decimal(str(row['pricing']['base_price']))!=i.base_price or Decimal(str(row['pricing']['final_price']))!=i.final_price for row,i in zip(rows,kept)) or Decimal(loyalty['final_payable'])!=order.total_amount or Decimal(loyalty['cashback_to_earn'])!=Decimal(previous.get('cashback_to_earn','0')) or Decimal(loyalty['cashback_spent'])!=Decimal(previous.get('cashback_spent','0'))
    return body

def ensure(review,order,target):
    """Return an approved exact quote, False while waiting, or None if unchanged."""
    body=calculate(order,target)
    old=review.evidence.get('price_proposal',{})
    if not body['requires_consent'] and not old:return None
    same=old.get('fingerprint')==body['fingerprint'] and old.get('baseline')==body['baseline']
    if same and old.get('accepted') and (old.get('wait_for_customer') or timezone.now().timestamp()<old.get('expires',0)):return body
    if not (same and review.status=='WAIT_CUSTOMER' and (old.get('wait_for_customer') or timezone.now().timestamp()<old.get('expires',0))):
        proposal=dict(body,token=uuid.uuid4().hex,expires=(timezone.now()+timedelta(hours=2)).timestamp(),wait_for_customer=True,remind_at=(timezone.now()+timedelta(hours=2)).timestamp(),accepted=False,delivery_state='PENDING',customer_chat_id=order.customer.telegram_id)
        review.evidence=dict(review.evidence,price_proposal=proposal)
        BranchReviewEvent.objects.create(review=review,event='price_proposed',data={'old_total':body['old_total'],'new_total':body['new_total'],'fingerprint':body['fingerprint'],'target_store':target})
    review.status='WAIT_CUSTOMER';review.error='';review.lease_until=None;review.save()
    publish(review)
    return False

def publish(review):
    with transaction.atomic():
        review=BranchReview.objects.select_for_update().get(pk=review.pk)
        p=copy.deepcopy(review.evidence.get('price_proposal',{}))
        if not p or review.status!='WAIT_CUSTOMER':return False
        if p.get('message_id'):return True
        if p.get('next_delivery_at',0)>timezone.now().timestamp():return False
        if p.get('delivery_state')=='SENDING':return False
        p['delivery_state']='SENDING';review.evidence=dict(review.evidence,price_proposal=p);review.save(update_fields=['evidence','updated_at'])
    from orders.models import Order
    order=Order.objects.get(pk=review.order_id)
    if order.status!='new':
        review.status='CANCELLED' if order.status=='cancelled' else 'OPEN';review.delivery_state='EDIT_PENDING';review.save(update_fields=['status','delivery_state','updated_at']);return False
    text=message_text(order,p)
    result=telegram('sendMessage',{'chat_id':p['customer_chat_id'],'text':text,'reply_markup':{'inline_keyboard':[[{'text':'✅ Tasdiqlayman, yig‘ilsin','callback_data':'priceok|'+p['token']+'|yes'}],[{'text':'❌ Tasdiqlamayman','callback_data':'priceok|'+p['token']+'|no'}]]}})
    with transaction.atomic():
        review=BranchReview.objects.select_for_update().get(pk=review.pk);current=copy.deepcopy(review.evidence.get('price_proposal',{}))
        if current.get('token')!=p['token']:return False
        if result.get('ok'):
            current.update(message_id=result['result']['message_id'],delivery_state='SENT');review.error=''
        elif result.get('error_code'):
            current['delivery_state']='PENDING';current['next_delivery_at']=(timezone.now()+timedelta(minutes=5)).timestamp()
            review.error='price_customer_delivery_failed'
        review.delivery_state='EDIT_PENDING';review.evidence=dict(review.evidence,price_proposal=current);review.save(update_fields=['evidence','error','delivery_state','updated_at'])
    return bool(result.get('ok'))

def callback(data):
    cb=data.get('callback_query') or {};raw=cb.get('data','')
    if not raw.startswith('priceok|'):return False
    from notifications.services import _answer_callback_query
    def answer(text):_answer_callback_query(cb.get('id',''),text);return True
    try:
        _,token,choice=raw.split('|');uuid.UUID(hex=token)
        if choice not in ('yes','no'):return answer('Noma’lum amal')
        row=BranchReview.objects.filter(evidence__price_proposal__token=token).first()
        if not row:return answer('Bu taklif eskirgan')
        message=cb.get('message') or {};actor=(cb.get('from') or {}).get('id');p=row.evidence.get('price_proposal',{})
        from orders.models import Order
        order=Order.objects.get(pk=row.order_id)
        if order.status!='new':return answer('Bu buyurtma hozir tasdiqlashni kutmayapti')
        customer=order.customer
        if actor!=customer.telegram_id or str((message.get('chat') or {}).get('id'))!=str(customer.telegram_id) or (message.get('chat') or {}).get('type')!='private' or message.get('message_id') not in [p.get('message_id'),*p.get('reminder_message_ids',[])] or str(p.get('customer_chat_id'))!=str(customer.telegram_id):return answer('Bu taklif faqat buyurtma egasi uchun')
        with transaction.atomic():
            row=BranchReview.objects.select_for_update().get(pk=row.pk);p=copy.deepcopy(row.evidence.get('price_proposal',{}))
            if row.status!='WAIT_CUSTOMER' or p.get('token')!=token:return answer('Javob allaqachon qabul qilingan yoki taklif eskirgan')
            if not p.get('wait_for_customer') and timezone.now().timestamp()>=p.get('expires',0):row.status='PRICE_EXPIRED';row.delivery_state='EDIT_PENDING';row.save(update_fields=['status','delivery_state','updated_at']);return answer('Taklif muddati tugagan. Yangi narxni so‘rang.')
            p['accepted']=choice=='yes';p['responded_at']=timezone.now().isoformat()
            row.delivery_state='EDIT_PENDING';row.evidence=dict(row.evidence,price_proposal=p);row.status='PRICE_ACCEPT_PENDING' if choice=='yes' else 'PRICE_REJECTED';row.save()
            BranchReviewEvent.objects.create(review=row,event='customer_price_accepted' if choice=='yes' else 'customer_price_rejected',actor_id=actor,data={'fingerprint':p['fingerprint'],'new_total':p['new_total'],'token':token})
        for message_id in [p['message_id'],*p.get('reminder_message_ids',[])]:
            telegram('editMessageReplyMarkup',{'chat_id':customer.telegram_id,'message_id':message_id,'reply_markup':{'inline_keyboard':[]}})
        from .branch_review import publish as publish_group
        publish_group(row)
        return answer('Tasdiq qabul qilindi. Narx qayta tekshirilib, buyurtma yig‘ishga yuboriladi.' if choice=='yes' else 'Tasdiqlanmadi. Buyurtma yig‘ishga yuborilmaydi.')
    except Exception:return answer('Javob qabul qilinmadi. Qayta urinib ko‘ring.')

def apply(review,order,body):
    """Caller holds Customer/Order locks. Requote funds append ledger reversals."""
    from loyalty.models import OrderCashback,LoyaltyLedger,LoyaltyAccount
    from loyalty.services import reverse_entry,post_entry
    from customers.models import FirstPurchaseUsage,FirstPurchaseProgress
    from customers.first_purchases import reserve_for_order
    # Serialize physical stock with checkout before validating the accepted proposal.
    from stores.models import ProductStock
    from products.models import Product
    from stores.stock_sources import stock_store_code
    items=list(order.items.select_for_update().order_by('pk'))
    codes={i.stock_store_code or i.store_code for i in items}|{stock_store_code(body['target'])}
    product_ids=dict(Product.objects.filter(sap_id__in=[i.product_sap_id for i in items]).values_list('sap_id','pk'))
    stocks=list(ProductStock.objects.select_for_update().filter(store__store_code__in=codes,product_id__in=product_ids.values()).select_related('store').order_by('pk'))
    stock_by={(st.product_id,st.store.store_code):st for st in stocks}
    fresh=calculate(order,body['target'])
    if fresh['fingerprint']!=body['fingerprint'] or fresh['baseline']!=body['baseline']:raise ValueError('PRICE_QUOTE_CHANGED')
    proposal=review.evidence.get('price_proposal',{})
    if not proposal.get('accepted') or proposal.get('fingerprint')!=body['fingerprint'] or (not proposal.get('wait_for_customer') and timezone.now().timestamp()>=proposal.get('expires',0)):raise ValueError('PRICE_CONSENT_REQUIRED')
    previous=OrderCashback.objects.select_for_update().get(order=order)
    if LoyaltyLedger.objects.filter(order=order,kind='EARN').exists():raise ValueError('PRICE_CONSENT_MANUAL_REVIEW')
    usage=FirstPurchaseUsage.objects.select_for_update().filter(order=order).first();discount=Decimal(body['breakdown']['first_purchase_discount']['amount'])
    if usage and (usage.state!='reserved' or discount<=0):raise ValueError('PRICE_CONSENT_MANUAL_REVIEW')
    if usage:usage.discount_amount=discount;usage.save(update_fields=['discount_amount'])
    elif discount>0:reserve_for_order(order,discount)
    original=copy.deepcopy(previous.snapshot)
    for entry in LoyaltyLedger.objects.filter(order=order,kind='SPEND',reversal__isnull=True).select_related('account'):reverse_entry(entry,description='Mijoz tasdiqlagan yangi narx bo‘yicha qayta hisob')
    spend=Decimal(body['loyalty']['cashback_spent'])
    if spend:
        account=LoyaltyAccount.objects.select_for_update().get(customer_id=order.customer_id,status='active')
        post_entry(account,'SPEND',-spend,'requote:'+proposal['token']+':spend',order=order,description='Mijoz tasdiqlagan qayta hisob')
    originals={i.pk:i for i in items}
    removed=[]
    for row in body.get('removed',[]):
        item=originals[row['id']]
        key=(product_ids[item.product_sap_id],item.stock_store_code or item.store_code)
        if key not in stock_by:raise ValueError('PRICE_CONSENT_MANUAL_REVIEW')
        stock=stock_by[key];stock.quantity+=item.quantity;stock.save(update_fields=['quantity','updated_at'])
        removed.append({'id':item.pk,'sap_id':item.product_sap_id,'name':item.product_name,'quantity':item.quantity,'stock_store':key[1]})
        item.delete()
    if removed:BranchReviewEvent.objects.create(review=review,event='approved_unavailable_items_removed',actor_id=proposal['customer_chat_id'],data={'items':removed,'fingerprint':body['fingerprint']})
    for row in body['rows']:
        i=originals[row['order_item_id']];p=row['pricing'];i.base_price=Decimal(p['base_price']);i.final_price=Decimal(p['final_price']);i.line_total=Decimal(row['line_total']);i.price_type=p['price_type'];i.discount_percent=Decimal(p['discount_percent'])
        i.save(update_fields=['base_price','final_price','line_total','price_type','discount_percent'])
    snapshot=dict(original,**copy.deepcopy(body['loyalty']));bykey={(r['sap_id'],r['source_type']):r for r in body['rows']}
    for row in snapshot['items']:
        row['order_item_id']=bykey[(row['product_sap_id'],row['source_type'])]['order_item_id'];row['cashback_eligible']=Decimal(row['cashback_percent'])>0
    snapshot['spend_reference']='requote:'+proposal['token']+':spend' if spend else None
    snapshot.update(pricing_summary=dict(body['breakdown'],final_payable=snapshot['final_payable'],cashback_spent=snapshot['cashback_spent'],cashback_earned=snapshot['cashback_to_earn']),earned_state='pending',earned_calculation_version='archive-earn-v1',earned_calculation_source='loyalty.quote')
    previous.snapshot=snapshot;previous.save(update_fields=['snapshot'])
    order.total_qty=sum(r['quantity'] for r in body['rows']);order.discount_breakdown=body['breakdown'];order.total_amount=Decimal(body['new_total']);order.save(update_fields=['total_qty','discount_breakdown','total_amount','updated_at'])
    BranchReviewEvent.objects.create(review=review,event='approved_price_applied',actor_id=proposal['customer_chat_id'],data={'old_snapshot':original,'new_snapshot':snapshot,'old_total':body['old_total'],'new_total':body['new_total'],'fingerprint':body['fingerprint']})
    review.evidence=dict(review.evidence,repriced=True)


def message_text(order,p):
    text=(f"Buyurtma: {order.order_number}\nBuyurtma summasi va shartlari yangilandi.\n"
        f"Do‘kon: {p['store_name']}\nOldingi summa: {money(p['old_total'])} {label()}\n"
        f"Yangi summa: {money(p['new_total'])} {label()}\n"
        f"Ishlatiladigan cashback: {money(p['loyalty']['cashback_spent'])} {label()}\n"
        f"Kutiladigan cashback: {money(p['loyalty']['cashback_to_earn'])} {label()}\n\n"
        "Yangi summa bilan do‘kon buyurtmangizni yig‘ishini tasdiqlaysizmi?\n"
        "Tasdiqlamaguningizcha yig‘ishga yuborilmaydi. 2 soat ichida javob bo‘lmasa, eslatma yuboramiz va tasdiqingizni kutamiz.")
    if p.get('removed'):
        excluded='\n'.join(f"• {r['name']} ({r['sap_id']}) — {r['quantity']} ta; filialda {r['available']} ta" for r in p['removed'])
        remaining='\n'.join(f"• {r['sap_id']} — {r['quantity']} ta" for r in p['rows'])
        text=(f"Buyurtma: {order.order_number}\nDo‘kon: {p['store_name']}\n"
            f"Quyidagi mahsulotlar yetarli emas va buyurtmadan chiqariladi:\n{excluded}\n\n"
            f"Qoladigan mahsulotlar:\n{remaining}\n"
            f"Oldingi summa: {money(p['old_total'])} {label()}\nYangi summa: {money(p['new_total'])} {label()}\n"
            f"Ishlatiladigan cashback: {money(p['loyalty']['cashback_spent'])} {label()}\n"
            f"Kutiladigan cashback: {money(p['loyalty']['cashback_to_earn'])} {label()}\n\n"
            "Qolgan mahsulotlar bilan davom etamizmi?\nTasdiqlamaguningizcha buyurtma o‘zgartirilmaydi va yig‘ishga yuborilmaydi. 2 soat ichida javob bo‘lmasa, eslatma yuboramiz va tasdiqingizni kutamiz.")
    return text


def remind(review):
    """Durable two-hour reminders; acceptance always requotes before any write."""
    from orders.models import Order
    now=timezone.now().timestamp()
    with transaction.atomic():
        row=BranchReview.objects.select_for_update().get(pk=review.pk)
        p=copy.deepcopy(row.evidence.get('price_proposal',{}))
        if row.status!='WAIT_CUSTOMER' or not p.get('wait_for_customer') or not p.get('message_id') or p.get('remind_at',now+1)>now or p.get('reminder_state')=='SENDING':return False
        order=Order.objects.get(pk=row.order_id)
        if order.status!='new':return False
        p['reminder_state']='SENDING';row.evidence=dict(row.evidence,price_proposal=p);row.save(update_fields=['evidence','updated_at'])
    result=telegram('sendMessage',{'chat_id':p['customer_chat_id'],'text':'⏰ Eslatma: buyurtmangiz bo‘yicha javobingizni kutyapmiz.\n\n'+message_text(order,p),'reply_markup':{'inline_keyboard':[[{'text':'✅ Tasdiqlayman, yig‘ilsin','callback_data':'priceok|'+p['token']+'|yes'}],[{'text':'❌ Tasdiqlamayman','callback_data':'priceok|'+p['token']+'|no'}]]}})
    with transaction.atomic():
        row=BranchReview.objects.select_for_update().get(pk=review.pk);current=copy.deepcopy(row.evidence.get('price_proposal',{}))
        if current.get('token')!=p['token']:return False
        if result.get('ok'):
            current['reminder_message_ids']=[*current.get('reminder_message_ids',[]),result['result']['message_id']]
            current['reminder_state']='SENT';current['remind_at']=(timezone.now()+timedelta(hours=2)).timestamp()
            BranchReviewEvent.objects.create(review=row,event='customer_confirmation_reminder_sent',data={'message_id':result['result']['message_id'],'token':p['token']})
        elif result.get('error_code'):
            current['reminder_state']='PENDING';current['remind_at']=(timezone.now()+timedelta(minutes=5)).timestamp()
        row.evidence=dict(row.evidence,price_proposal=current);row.save(update_fields=['evidence','updated_at'])
    if result.get('ok') and row.status!='WAIT_CUSTOMER':
        telegram('editMessageReplyMarkup',{'chat_id':p['customer_chat_id'],'message_id':result['result']['message_id'],'reply_markup':{'inline_keyboard':[]}})
    return bool(result.get('ok'))
