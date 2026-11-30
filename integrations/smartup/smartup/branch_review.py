"""Connector quarantine: exact READ checks, audited local order rebind, fenced retry."""
from datetime import timedelta
from decimal import Decimal
from types import SimpleNamespace
from django.db import transaction
from django.utils import timezone
from smartup_analytics.models import BranchReview,BranchReviewEvent
from smartup_analytics.branch_review import publish,TERMINAL
from .errors import ValidationIssue
CODES=('customer_room_missing','store_customer_mismatch')

def membership(client,person,expected):
    model=client.get_add_model()[1]
    from .models import SmartupStoreMapping
    allowed=set(map(str,model.get('room_ids',[])))
    result=[]
    for m in SmartupStoreMapping.objects.filter(is_active=True).order_by('store_id'):
        if m.smartup_workplace_code not in allowed:continue
        found=client.search_customer(person,m.smartup_workplace_code)
        if found.get('count')==1 and len(found.get('rows',[]))==1 and str(found['rows'][0].get('person_id'))==str(person):
            result.append({'store_code':str(m.store_id),'room_id':m.smartup_workplace_code,'name':m.smartup_workplace_name})
    return result

def evidence(job,client=None):
    from stores.models import Store
    customer=job.source_order.customer
    data=dict(job.validation_report or {})
    data.update(order_number=job.mini_app_order_number,customer_name=customer.full_name,mini_store=str(customer.store_code),
        mini_store_name=Store.objects.filter(store_code=customer.store_code).values_list('store_name',flat=True).first() or customer.store_code,
        order_stores=sorted(set(job.original_items.values_list('store_code',flat=True))))
    return data

def is_held(job):
    return BranchReview.objects.filter(order_id=job.source_order.pk).exclude(status__in=TERMINAL).exists()

def route_review(job):
    from notifications.services import delete_sale_group_order_message
    from notifications.models import OrderTelegramMessage
    from .models import SmartupOrderSync
    job.refresh_from_db();order=job.source_order
    if order.status=='cancelled' or order.smartup_restore_hold:
        r=BranchReview.objects.filter(sync_id=job.pk).first()
        if r:r.status='CANCELLED';r.save(update_fields=['status','updated_at']);publish(r)
        return False
    if job.write_started_at or job.smartup_order_id:return False
    with transaction.atomic():
        r,created=BranchReview.objects.select_for_update().get_or_create(sync_id=job.pk,defaults={'order_id':order.pk,'evidence':evidence(job)})
        if created:BranchReviewEvent.objects.create(review=r,event='quarantined',data=r.evidence)
        elif job.last_error_code in CODES:
            r.evidence={**r.evidence,**evidence(job)};r.save(update_fields=['evidence','updated_at'])
        elif job.last_error_code:
            r.error=job.last_error_code;r.save(update_fields=['error','updated_at'])
    if created and not r.evidence.get('smartup_rooms'):
        try:
            from .client import SmartupBiruniClient
            from .models import SmartupStoreMapping
            client=SmartupBiruniClient()
            mapping=SmartupStoreMapping.objects.get(store_id=order.customer.store_code,is_active=True)
            client.validate_automation_identity(room_id=mapping.smartup_workplace_code)
            person=str(order.customer.smartup_id or r.evidence.get('person_id') or '')
            if person.isdigit():
                r.evidence=dict(r.evidence,person_id=person,smartup_rooms=membership(client,person,mapping.smartup_workplace_code))
                r.save(update_fields=['evidence','updated_at'])
        except Exception:pass
    # Remove previously routed order cards before declaring quarantine delivered.
    if OrderTelegramMessage.objects.filter(order=order).exists():
        if not delete_sale_group_order_message(order):return False
    ok=publish(r)
    if ok:SmartupOrderSync.objects.filter(pk=job.pk).update(telegram_next_attempt_at=None)
    return ok

def apply_source(job):
    """Only reviewed local-order changes use fresh rows; frozen originals stay untouched."""
    r=BranchReview.objects.filter(sync_id=job.pk,status='RETRY_QUEUED').first()
    if not r:return
    guard_review(job)
    if not (r.evidence.get('rebound') or r.evidence.get('repriced')):return
    from .financial_source import capture_source,validate_source
    from .discovery import SNAPSHOT_FIELDS
    items=list(job.source_order.items.order_by('pk'))
    source=capture_source(job.source_order,items);validate_source(source,items)
    job._fresh_originals=job._fresh_items=[SimpleNamespace(source_order_item_id=i.pk,**{f:getattr(i,f) for f in SNAPSHOT_FIELDS}) for i in items]
    job._fresh_financial_source=source

def rebind(order,target,review):
    """Move an unsent local order, never change customer records or frozen prices."""
    from stores.models import Store,ProductStock
    from products.models import Product
    from stores.stock_sources import stock_store_code
    from loyalty.models import OrderCashback
    from loyalty.services import policy_map,policy_for
    items=list(order.items.order_by('pk'))
    if order.status!='new' or not items or any(i.source_type!='local' for i in items):raise ValidationIssue('branch_order_requires_manual_review')
    if len({i.store_code for i in items})!=1:raise ValidationIssue('multi_store_unsupported')
    if {i.store_code for i in items}=={target}:return False
    logical=Store.objects.get(store_code=target,is_active=True)
    physical=Store.objects.get(store_code=stock_store_code(target),is_active=True)
    products={p.sap_id:p for p in Product.objects.filter(sap_id__in=[i.product_sap_id for i in items],is_active=True)}
    if len(products)!=len({i.product_sap_id for i in items}):raise ValidationIssue('product_not_found')
    rules=policy_map([p.pk for p in products.values()]);record=OrderCashback.objects.select_for_update().filter(order=order).first()
    if record:
        snapshot=record.snapshot
        if snapshot.get('earned_state')!='pending':raise ValidationIssue('branch_order_requires_manual_review')
        rows={str(row['order_item_id']):row for row in snapshot.get('items',[])}
        for item in items:
            row=rows.get(str(item.pk));rule=policy_for(rules,products[item.product_sap_id].pk,logical.pk)
            if row is None or Decimal(str(row.get('cashback_percent',0)))!=(rule.percent if rule else Decimal(0)):
                raise ValidationIssue('branch_cashback_policy_changed')
    oldcodes={i.stock_store_code or i.store_code for i in items}
    stocks=list(ProductStock.objects.select_for_update(of=('self',)).select_related('store').filter(
        product_id__in=[p.pk for p in products.values()],store__store_code__in=oldcodes|{physical.store_code}).order_by('pk'))
    by={(s.product_id,s.store.store_code):s for s in stocks};deltas={}
    for i in items:
        pid=products[i.product_sap_id].pk;old=(pid,i.stock_store_code or i.store_code);new=(pid,physical.store_code)
        if old not in by or new not in by:raise ValidationIssue('insufficient_stock')
        deltas[old]=deltas.get(old,0)+i.quantity;deltas[new]=deltas.get(new,0)-i.quantity
    if any(by[k].quantity+v<0 for k,v in deltas.items()):raise ValidationIssue('insufficient_stock')
    before=[{'id':i.pk,'store_code':i.store_code,'stock_store_code':i.stock_store_code} for i in items]
    for key,delta in deltas.items():
        if delta:stock=by[key];stock.quantity+=delta;stock.save(update_fields=['quantity','updated_at'])
    for item in items:
        item.store_code=target;item.store_name=logical.store_name;item.stock_store_code=physical.store_code
        item.save(update_fields=['store_code','store_name','stock_store_code'])
    if record:
        import copy
        snapshot=copy.deepcopy(record.snapshot)
        for row in snapshot.get('items',[]):
            item=next(i for i in items if i.pk==row['order_item_id']);rule=policy_for(rules,products[item.product_sap_id].pk,logical.pk)
            row['store_code']=target;row['policy_id']=rule.pk if rule else None
        record.snapshot=snapshot;record.save(update_fields=['snapshot'])
    BranchReviewEvent.objects.create(review=review,event='order_rebound',actor_id=review.actor_id,
        data={'before':before,'target_store':target,'stock_deltas':[{ 'product_id':k[0],'store':k[1],'delta':v} for k,v in deltas.items()],'prices_unchanged':True})
    return True

def process_pending(client,limit=5):
    from .models import SmartupOrderSync,SmartupStoreMapping,SmartupSentSnapshot,SyncStatus
    from .customers import resolve_customer
    from orders.models import Order
    from customers.models import Customer
    now=timezone.now()
    due=BranchReview.objects.filter(status__in=['VERIFY_PENDING','PRICE_ACCEPT_PENDING'])
    # Recover verifier crashes. No remote writes occur until a later queue claim.
    BranchReview.objects.filter(status='VERIFYING',lease_until__lt=now).update(status='VERIFY_PENDING')
    for pk in list(due.order_by('updated_at').values_list('pk',flat=True)[:limit]):
        with transaction.atomic():
            r=BranchReview.objects.select_for_update().get(pk=pk)
            if r.status not in ('VERIFY_PENDING','PRICE_ACCEPT_PENDING'):continue
            r.status='VERIFYING';r.lease_until=now+timedelta(minutes=5);r.save(update_fields=['status','lease_until','updated_at'])
        try:
            job=SmartupOrderSync.objects.get(pk=r.sync_id);order=job.source_order
            if order.status=='cancelled' or order.smartup_restore_hold:raise ValidationIssue('order_restore_hold')
            if job.parent_id or job.children.exists() or job.write_started_at or job.smartup_order_id:raise ValidationIssue('branch_order_requires_manual_review')
            customer=order.customer;target=str(customer.store_code)
            mapping=SmartupStoreMapping.objects.get(store_id=target,is_active=True)
            from .store_coverage import require_store
            require_store(target)
            client.validate_automation_identity(room_id=mapping.smartup_workplace_code)
            person=resolve_customer(customer,mapping.smartup_workplace_code,client,persist=False)
            from smartup_analytics.price_consent import ensure as ensure_price
            quote=ensure_price(r,order,target)
            if quote is False:
                publish(r)
                continue
            # Identity/store values checked remotely must still match after locks.
            checked=(customer.pk,customer.smartup_id,customer.store_code)
            with transaction.atomic():
                fresh=Customer.objects.select_for_update().get(pk=customer.pk)
                order=Order.objects.select_for_update().get(pk=order.pk)
                job=SmartupOrderSync.objects.select_for_update().get(pk=job.pk)
                r=BranchReview.objects.select_for_update().get(pk=pk)
                if (fresh.pk,fresh.smartup_id,fresh.store_code)!=checked:raise ValidationIssue('branch_customer_changed_during_check')
                if order.status=='cancelled' or order.smartup_restore_hold or job.write_started_at or job.smartup_order_id or job.lock_token or SmartupSentSnapshot.objects.filter(sync=job).exists():raise ValidationIssue('branch_order_requires_manual_review')
                if quote is not None:
                    from smartup_analytics.price_consent import apply as apply_price
                    apply_price(r,order,quote)
                if r.side=='mini':
                    rebound=rebind(order,target,r)
                    r.evidence=dict(r.evidence,rebound=r.evidence.get('rebound',False) or rebound)
                elif set(order.items.values_list('store_code',flat=True))!={target}:
                    raise ValidationIssue('store_customer_mismatch')
                r.evidence.update(verified_customer={'id':fresh.pk,'smartup_id':fresh.smartup_id,'store_code':fresh.store_code},verified_person_id=person,
                    mini_store=target,mini_store_name=mapping.smartup_workplace_name,person_id=person,
                    smartup_rooms=[{'store_code':target,'room_id':mapping.smartup_workplace_code,'name':mapping.smartup_workplace_name}])
                r.status='RETRY_QUEUED';r.error='';r.lease_until=None;r.save()
                job.status=SyncStatus.RETRY;job.next_attempt_at=timezone.now();job.save(update_fields=['status','next_attempt_at','updated_at'])
                BranchReviewEvent.objects.create(review=r,event='verified_retry_queued',actor_id=r.actor_id,data={'side':r.side,'target_store':target,'request':r.request_count})
        except Exception as exc:
            code=getattr(exc,'code',None) or ('price_no_available_items' if str(exc)=='PRICE_CONSENT_NO_AVAILABLE_ITEMS' else None) or ('insufficient_stock' if type(exc).__name__=='ValueError' and str(exc)=='PRICE_CONSENT_STOCK_SHORTAGE' else None) or ('price_confirmation_requires_manual_review' if type(exc).__name__=='ValueError' else 'branch_verification_failed')
            if hasattr(exc,'report') and isinstance(exc.report,dict):
                r.evidence={**r.evidence,**exc.report}
            r.status='CANCELLED' if code=='order_cancelled' else 'OPEN';r.error=code;r.lease_until=None;r.save()
            BranchReviewEvent.objects.create(review=r,event='verification_failed',actor_id=r.actor_id,data={'code':code})
        publish(r)

def complete(job):
    if not job.smartup_order_id:return
    r=BranchReview.objects.filter(sync_id=job.pk).exclude(status__in=TERMINAL).first()
    if r:
        r.status='RESOLVED';r.delivery_state='EDIT_PENDING';r.error='';r.evidence=dict(r.evidence,deal_id=job.smartup_order_id);r.save()
        BranchReviewEvent.objects.create(review=r,event='sent',data={'deal_id':job.smartup_order_id})
        publish(r)


def seed_reviews(limit=10):
    from .models import SmartupOrderSync
    # Cover existing unsent mismatches, not unrelated historical/terminal orders.
    rows=SmartupOrderSync.objects.filter(last_error_code__in=CODES,write_started_at__isnull=True,smartup_order_id='',
        status='blocked',order__status__in=['new','confirmed']).exclude(pk__in=BranchReview.objects.values('sync_id'))
    for job in rows.order_by('pk')[:limit]:route_review(job)
    for r in BranchReview.objects.filter(delivery_state__in=['PENDING','EDIT_PENDING']).order_by('updated_at')[:limit]:publish(r)
    from orders.models import Order
    from smartup_analytics.branch_review import telegram
    for r in BranchReview.objects.exclude(status__in=TERMINAL).filter(order_id__in=Order.objects.filter(status='cancelled').values('pk'))[:limit]:
        r.status='CANCELLED';r.delivery_state='EDIT_PENDING';r.save(update_fields=['status','delivery_state','updated_at']);publish(r)
        p=r.evidence.get('price_proposal',{})
        if p.get('message_id'):telegram('editMessageReplyMarkup',{'chat_id':p['customer_chat_id'],'message_id':p['message_id'],'reply_markup':{'inline_keyboard':[]}})
    from smartup_analytics.price_consent import publish as publish_price
    for r in BranchReview.objects.filter(status='WAIT_CUSTOMER').order_by('updated_at')[:limit]:
        p=r.evidence.get('price_proposal',{})
        if not p.get('wait_for_customer') and p.get('expires',0)<timezone.now().timestamp():
            r.status='PRICE_EXPIRED';r.save(update_fields=['status','updated_at']);publish(r)
        else:
            publish_price(r)
            from smartup_analytics.price_consent import remind
            remind(r)


def guard_review(job,payload=None):
    if BranchReview.objects.filter(order_id=job.source_order.pk,evidence__mini_app_removed=True).exists():
        raise ValidationIssue('operator_order_removed')
    r=BranchReview.objects.filter(sync_id=job.pk,status='RETRY_QUEUED').first()
    if not r:return
    from customers.models import Customer
    from .models import SmartupStoreMapping
    customer=Customer.objects.get(pk=job.source_order.customer_id)
    expected=r.evidence.get('verified_customer')
    actual={'id':customer.pk,'smartup_id':customer.smartup_id,'store_code':customer.store_code}
    if actual!=expected:raise ValidationIssue('store_customer_mismatch',{'reason':'customer_changed_after_verification'})
    if payload is not None:
        mapping=SmartupStoreMapping.objects.get(store_id=customer.store_code,is_active=True)
        if str(payload.get('room_id'))!=mapping.smartup_workplace_code or str(payload.get('person_id'))!=str(r.evidence.get('verified_person_id')):
            raise ValidationIssue('store_customer_mismatch')
