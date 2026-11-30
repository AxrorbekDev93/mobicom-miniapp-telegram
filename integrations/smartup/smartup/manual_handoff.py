"""Operator-requested READ verification -> canonical Connector 2 handoff.
No Smartup write, no OrderItem reconstruction, no alternative cashback calculator.
"""
import hashlib,json
from datetime import datetime,timedelta
from zoneinfo import ZoneInfo
from django.db import transaction,IntegrityError
from django.db.models import Q
from django.utils import timezone
from smartup_analytics.models import ManualHandoff
from .models import SmartupOrderSync,SmartupSentSnapshot,SmartupReconciliation,SmartupReconciliationEvent,SmartupStoreMapping,SyncStatus
from .errors import ValidationIssue
from .payload import number


def digest(value):return hashlib.sha256(json.dumps(value,sort_keys=True,default=str,separators=(',',':')).encode()).hexdigest()

def eligible(order_id,lock=False):
    qs=SmartupOrderSync.objects.select_related('order__customer')
    if lock:qs=qs.select_for_update(of=('self',))
    job=qs.filter(order_id=order_id).first()
    if (not job or job.status!=SyncStatus.BLOCKED or job.last_error_code!='customer_mapping_missing'
        or job.write_started_at or job.smartup_order_id or job.lock_token or job.children.exists()
        or job.source_order.smartup_restore_hold or job.source_order.status=='cancelled' or SmartupSentSnapshot.objects.filter(sync=job).exists()
        or SmartupReconciliation.objects.filter(sync=job).exists()):
        raise ValidationIssue('manual_order_not_eligible')
    items=list(job.original_items.order_by('source_order_item_id'))
    if not items or len({i.store_code for i in items})!=1:raise ValidationIssue('manual_single_store_required')
    from .financial_source import validate_source
    validate_source(job.original_amounts,items)
    if job.original_amounts.get('earned_calculation_version')!='archive-earn-v1' or job.original_amounts.get('earned_state')!='pending':
        raise ValidationIssue('manual_legacy_evidence_missing')
    return job,items


def identity(row,job,detail,mapping):
    h=detail.get('deal_data',{})
    if detail.get('services_present') or any(str(h.get(k,''))!=str(v) for k,v in
       [('deal_id',row.deal_id),('person_id',row.customer_id),('room_id',mapping.smartup_workplace_code)]):
        raise ValidationIssue('manual_remote_identity_mismatch')
    # Same customer/store/date alone is insufficient: require an exact order correlation.
    expected='Mini App | '+job.mini_app_order_number
    notes=[h.get('note','')]+[n.get('note','') for n in detail.get('order_notes',[])]
    if expected not in [str(n).strip() for n in notes]:raise ValidationIssue('manual_order_reference_missing')
    raw=h.get('deal_time') or h.get('deal_date')
    try:
        remote=datetime.strptime(raw,'%d.%m.%Y %H:%M:%S').replace(tzinfo=ZoneInfo('Asia/Tashkent'))
    except (ValueError,TypeError):raise ValidationIssue('manual_order_date_missing') from None
    if remote<job.source_order.created_at-timedelta(minutes=5) or remote>timezone.now()+timedelta(minutes=5):
        raise ValidationIssue('manual_order_date_mismatch')


def verify(row,client):
    job,items=eligible(row.order_id)
    if SmartupOrderSync.objects.filter(smartup_order_id=row.deal_id).exists() or SmartupReconciliation.objects.filter(deal_id=row.deal_id).exists():
        raise ValidationIssue('manual_deal_already_linked')
    from .store_coverage import require_store
    require_store(items[0].store_code)
    mapping=SmartupStoreMapping.objects.filter(store_id=items[0].store_code,is_active=True).first()
    if not mapping:raise ValidationIssue('store_mapping_missing')
    client.validate_automation_identity(room_id=mapping.smartup_workplace_code)
    found=None
    for kind in ('live','archive','deleted'):
        if getattr(client,'find_'+kind+'_order_by_id')(row.deal_id) is not None:
            found=kind;break
    if not found:raise ValidationIssue('manual_deal_not_found')
    detail=client.get_deleted_order_detail(row.deal_id) if found=='deleted' else client.get_order_detail(row.deal_id)
    identity(row,job,detail,mapping)
    # Exact SKU IDs only. Smartup current quantities/prices never become original SENT.
    products=client.get_products(deal_id=None,room_id=mapping.smartup_workplace_code,person_id=row.customer_id,
        warehouse_id=mapping.smartup_warehouse_code,price_type_id=mapping.price_type_id,similar_product_id=None,
        inn_product_type_id=None,delivery_date=detail['deal_data'].get('delivery_date'),split_card='N',ignore_ids=[],ignore_balance='Y')
    product_ids=[str(client.resolve_product_by_code(products,i.product_sap_id)['product_id']) for i in items]
    price_types=client.get_price_types(room_id=mapping.smartup_workplace_code,person_id=row.customer_id,warehouse_id=mapping.smartup_warehouse_code)
    currencies={str(p['currency_id']) for p in price_types if str(p['id'])==mapping.price_type_id}
    if len(currencies)!=1:raise ValidationIssue('price_type_missing')
    from .discounts import allocate_discount
    source=job.original_amounts
    plan=allocate_discount([{'requested_qty':i.quantity,'sent_qty':i.quantity,'catalog_price':i.base_price} for i in items],number(source['total_amount']),precision=2)
    report={k:str(v) for k,v in plan.items() if k!='lines'}
    report['lines']=[dict({k:str(v) for k,v in r.items()},source_order_item_id=str(i.source_order_item_id),code=i.product_sap_id,payload_indices=[n]) for n,(i,r) in enumerate(zip(items,plan['lines']))]
    payload={'source':'MANUAL_MINI_APP_EVIDENCE','person_id':row.customer_id,'room_id':mapping.smartup_workplace_code,
             'user_id':mapping.smartup_representative_code,'product_ids':product_ids,'payment':{'currency_id':currencies.pop()}}
    from .sent_contract import enrich_report
    enrich_report(job,payload,report,source)
    c=report['sent_contract']
    c.update(source='MANUAL',linked_by_id=row.linked_by_id,linked_by=row.linked_by.get_username(),manual_request_id=str(row.pk))
    evidence={'found_in':found,'verified_at':timezone.now().isoformat(),'deal_header':detail['deal_data'],
        'source_digest':digest([source,list(job.original_items.order_by("source_order_item_id").values())]),'payload':payload,'report':report}
    return evidence


def consume(row_id,client):
    now=timezone.now()
    due=ManualHandoff.objects.filter(pk=row_id,status__in=['VERIFY_PENDING','LINK_PENDING']).filter(Q(lease_until__isnull=True)|Q(lease_until__lte=now))
    if not due.update(lease_until=now+timedelta(minutes=3)):return False
    row=ManualHandoff.objects.select_related('linked_by').get(pk=row_id)
    claimed_until=row.lease_until
    try:
        user=row.linked_by
        if not user.is_active or not user.is_staff or not user.has_perm('smartup_analytics.link_manual_smartup_order'):raise ValidationIssue('manual_permission_denied')
        if row.expires_at<=now:raise ValidationIssue('manual_verification_expired')
        evidence=verify(row,client)
        if row.status=='VERIFY_PENDING':
            ManualHandoff.objects.filter(pk=row.pk,status='VERIFY_PENDING',lease_until=row.lease_until).update(status='VERIFIED',evidence=evidence,error='',lease_until=None)
            return True
        # Confirm always re-verifies remote identity, and must match the reviewed original evidence.
        if row.evidence.get('source_digest')!=evidence['source_digest']:raise ValidationIssue('manual_source_changed')
        from orders.models import Order
        with transaction.atomic():
            row=ManualHandoff.objects.select_for_update().get(pk=row.pk)
            if row.status!='LINK_PENDING' or row.lease_until!=claimed_until or row.lease_until<=timezone.now():return False
            if row.expires_at<=timezone.now():raise ValidationIssue('manual_verification_expired')
            from django.contrib.auth import get_user_model
            actor=get_user_model().objects.get(pk=row.linked_by_id)
            if not actor.is_active or not actor.is_staff or not actor.has_perm('smartup_analytics.link_manual_smartup_order'):raise ValidationIssue('manual_permission_denied')
            Order.objects.select_for_update().get(pk=row.order_id)
            job,items=eligible(row.order_id,lock=True)
            if digest([job.original_amounts,list(job.original_items.order_by("source_order_item_id").values())])!=evidence['source_digest']:raise ValidationIssue('manual_source_changed')
            if SmartupOrderSync.objects.filter(smartup_order_id=row.deal_id).exists():raise ValidationIssue('manual_deal_already_linked')
            linked=timezone.now();report=evidence['report'];report['sent_contract']['linked_at']=linked.isoformat()
            SmartupSentSnapshot.objects.create(sync=job,payload=evidence['payload'],report=report,payload_hash=digest(evidence['payload']),source_hash=evidence['source_digest'],attempt_number=0)
            job.status=SyncStatus.SYNCED;job.smartup_order_id=row.deal_id;job.synced_at=linked
            job.last_error_code='';job.last_error_message='';job.telegram_next_attempt_at=None
            job.save(update_fields=['status','smartup_order_id','synced_at','last_error_code','last_error_message','telegram_next_attempt_at','updated_at'])
            from .sent_contract import enqueue_confirmed
            rec=enqueue_confirmed(job,row.deal_id,linked)
            rec.checked_at=linked;rec.save(update_fields=['checked_at'])
            SmartupReconciliationEvent.objects.create(reconciliation=rec,event='manual_handoff',data={'request_id':str(row.pk),'linked_by':row.linked_by_id,'verification':{'found_in':evidence['found_in'],'verified_at':evidence['verified_at'],'deal_header':evidence['deal_header']}})
            row.status='LINKED';row.linked_at=linked;row.evidence=evidence;row.reconciliation_id=rec.pk;row.lease_until=None
            row.save(update_fields=['status','linked_at','evidence','reconciliation_id','lease_until'])
        return True
    except (ValidationIssue,IntegrityError) as exc:
        code=exc.code if isinstance(exc,ValidationIssue) else 'manual_duplicate_conflict'
    except Exception:
        code='manual_verification_failed'
    ManualHandoff.objects.filter(pk=row.pk,lease_until=claimed_until,status__in=['VERIFY_PENDING','LINK_PENDING']).update(status='FAILED',error=code,lease_until=None)
    return True


def process_pending(client,limit=1):
    ids=ManualHandoff.objects.filter(status__in=['VERIFY_PENDING','LINK_PENDING']).filter(Q(lease_until__isnull=True)|Q(lease_until__lte=timezone.now())).order_by('created_at').values_list('pk',flat=True)[:limit]
    return sum(bool(consume(pk,client)) for pk in list(ids))
