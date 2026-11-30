"""Authenticated, transactionally consistent generic telemetry; no sales writes."""
import hashlib
import json
import uuid
from datetime import timedelta
from django.db import transaction
from django.utils import timezone
from rest_framework import serializers
from .models import AnalyticsReceipt, AnalyticsOwnerLock, MiniAppEvent, MiniAppSession

KINDS = ['collection_view', 'miniapp_open', 'heartbeat', 'product_view', 'add_to_cart', 'order_created', 'shortcut_click', 'category_view', 'checkout_started', 'engagement', 'feed_banner_impression', 'feed_banner_click']
class EventPayload(serializers.Serializer):
    event_type = serializers.ChoiceField(choices=KINDS)
    session_id = serializers.RegexField(r'^[A-Za-z0-9][A-Za-z0-9_.:-]*(?:__[A-Za-z0-9_.:-]+)?$', max_length=128)
    event_id = serializers.UUIDField(required=False)
    schema_version = serializers.ChoiceField(choices=[2, 3], required=False)
    occurred_at = serializers.DateTimeField(required=False)
    campaign_token = serializers.CharField(max_length=1000,required=False,write_only=True)
    banner_id = serializers.IntegerField(min_value=1,max_value=9223372036854775807,required=False)
    banner_kind = serializers.ChoiceField(choices=['home','feed'],required=False)
    collection_id = serializers.IntegerField(min_value=1,max_value=9007199254740991,required=False)
    category_id = serializers.IntegerField(min_value=1, required=False)
    category_context_id = serializers.IntegerField(min_value=1, required=False)
    active_ms = serializers.IntegerField(min_value=0, max_value=30000, required=False, default=0)
    path = serializers.CharField(max_length=255, required=False, allow_blank=True, default='')
    product_sap_id = serializers.CharField(max_length=100, required=False, allow_blank=True, default='')
    order_number = serializers.CharField(max_length=64, required=False, allow_blank=True, default='')
    meta = serializers.JSONField(required=False, default=dict)
    def validate(self, data):
        from .banner_events import BANNER_KINDS,banner_snapshot
        if data['event_type'] in BANNER_KINDS:
            if data.get('schema_version')!=3 or not data.get('banner_id') or not data.get('banner_kind'):raise serializers.ValidationError('BANNER_REQUIRED')
            snapshot=banner_snapshot(data['banner_kind'],data['banner_id'])
            if data['event_type']=='feed_banner_click' and snapshot['target_kind']=='none':raise serializers.ValidationError('BANNER_NOT_CLICKABLE')
        elif data.get('banner_id') or data.get('banner_kind'):raise serializers.ValidationError('BANNER_FIELDS_NOT_ALLOWED')
        if data['event_type']=='collection_view':
            from products.feed_api import eligible
            if data.get('schema_version')!=3 or not eligible().filter(pk=data.get('collection_id'),destination_type='collection').exists():
                raise serializers.ValidationError('INVALID_COLLECTION')
        elif data.get('collection_id'):raise serializers.ValidationError('COLLECTION_FIELDS_NOT_ALLOWED')
        if data.get('campaign_token') and (data['event_type']!='miniapp_open' or data.get('schema_version')!=3):
            raise serializers.ValidationError('CAMPAIGN_LAUNCH_ONLY')
        if data.get('schema_version') in [2, 3] and 'event_id' not in data:
            raise serializers.ValidationError('EVENT_ID_REQUIRED')
        if data.get('schema_version') == 3:
            occurred = data.get('occurred_at')
            if not occurred or not -60 <= (timezone.now()-occurred).total_seconds() <= 300:
                raise serializers.ValidationError('INVALID_OCCURRED_AT')
        elif data['event_type'] in ['collection_view','category_view', 'checkout_started', 'engagement']:
            raise serializers.ValidationError('V3_REQUIRED')
        if data['event_type'] == 'category_view':
            from products.models import Category
            if not Category.objects.filter(pk=data.get('category_id'), is_active=True).exists():
                raise serializers.ValidationError('INVALID_CATEGORY')
        if data.get('category_context_id'):
            from products.models import Category
            if not Category.objects.filter(pk=data['category_context_id']).exists():
                raise serializers.ValidationError('INVALID_CATEGORY_CONTEXT')
        if data['active_ms'] and data['event_type'] != 'engagement':
            raise serializers.ValidationError('INVALID_ACTIVE_EVENT')
        meta = data['meta']
        if not isinstance(meta, dict) or len(json.dumps(meta, ensure_ascii=False).encode()) > 2048:
            raise serializers.ValidationError('INVALID_META')
        # Deliberately reject unrestricted URLs, credentials and arbitrary PII.
        if set(meta) - {'source', 'quantity', 'shortcut', 'analytics_source'}:
            raise serializers.ValidationError('UNSUPPORTED_META')
        for key, value in meta.items():
            if key == 'quantity':
                if type(value) is not int or not 1 <= value <= 2147483647:
                    raise serializers.ValidationError('INVALID_QUANTITY')
            elif not isinstance(value, str) or len(value) > 100:
                raise serializers.ValidationError('INVALID_META_VALUE')
        if data['event_type'] in ['product_view', 'add_to_cart'] and not data['product_sap_id']:
            raise serializers.ValidationError('PRODUCT_REQUIRED')
        # Route only: do not store query strings, referral tokens or search text.
        data['path'] = data['path'].split('?', 1)[0]
        if data['path'].startswith(('http:', 'https:')):
            raise serializers.ValidationError('INVALID_PATH')
        if data['product_sap_id']:
            from products.models import Product
            if not Product.objects.filter(sap_id=data['product_sap_id']).exists():
                raise serializers.ValidationError('INVALID_PRODUCT')
        return data


def session_prefix(customer, client_id, version=2):
    base = client_id.split('__', 1)[0]
    digest = hashlib.sha256(f'{customer.pk}:{base}'.encode()).hexdigest()
    return f'a{version}:{digest}:'


def current_session(customer, client_id, now, version=2):
    # Client base and owner are hashed together; arbitrary prefixes never match.
    canonical = MiniAppSession.objects.select_for_update().filter(customer=customer, session_id=client_id).first() if client_id.startswith(f'a{version}:') else None
    prefix = canonical.session_id.rsplit(':', 1)[0] + ':' if canonical else session_prefix(customer, client_id, version)
    existing = MiniAppSession.objects.select_for_update().filter(
        customer=customer, session_id__startswith=prefix
    ).order_by('-last_seen_at', '-pk').first()
    if existing and now - existing.last_seen_at <= timedelta(minutes=30) and now-existing.started_at < timedelta(hours=24) and existing.branch_code in (None, customer.store_code):
        return existing
    return MiniAppSession.objects.create(session_id=prefix + uuid.uuid4().hex,
        customer=customer, telegram_id=customer.telegram_id, started_at=now, last_seen_at=now)


@transaction.atomic
def record(customer, data):
    # Locks serialise first-event/session creation and replay without advisory/cache locks.
    owner, _ = AnalyticsOwnerLock.objects.get_or_create(customer=customer)
    AnalyticsOwnerLock.objects.select_for_update().get(pk=owner.pk)
    event_uuid = data.get('event_id')
    digest = hashlib.sha256(json.dumps(data, sort_keys=True, default=str).encode()).hexdigest()
    if event_uuid:
        receipt = AnalyticsReceipt.objects.select_related('event__miniapp_session').filter(
            customer=customer, client_event_id=event_uuid).first()
        if receipt:
            if receipt.payload_hash != digest:
                raise serializers.ValidationError('EVENT_ID_CONFLICT')
            return receipt.event, True
    now = timezone.now()
    version = data.get('schema_version', 2 if event_uuid else 1)
    session = current_session(customer, data['session_id'], now, 3 if version==3 else 2)
    dimensions = {}
    meta=data['meta'];banner_fields={}
    from .banner_events import BANNER_KINDS,banner_snapshot,SOURCE
    if data['event_type'] in BANNER_KINDS:
        # Owner lock above serializes semantic dedup as well as UUID retries.
        # One impression per banner/canonical session; deliberate clicks use a
        # 500ms duplicate-tap guard, while UUID retry stays idempotent. Legacy feed events stay separate.
        key=f"{data['banner_kind']}:{data['banner_id']}"
        existing_q=MiniAppEvent.objects.filter(customer=customer,miniapp_session=session,schema_version=3,event_type=data['event_type'],meta__source=SOURCE,meta__banner_key=key)
        if data['event_type']=='feed_banner_click':existing_q=existing_q.filter(created_at__gte=now-timedelta(milliseconds=500))
        existing=existing_q.order_by('pk').first()
        if existing:return existing,True
        meta=banner_snapshot(data['banner_kind'],data['banner_id'])
        if data['banner_kind']=='feed':banner_fields={'feed_banner_id':data['banner_id']}
    if data['event_type']=='collection_view':
        meta={'source':'collection_v1','banner_key':f"feed:{data['collection_id']}",'collection_id':data['collection_id']}
    if data.get('campaign_token'):
        from notifications.marketing_links import resolve_campaign
        meta=resolve_campaign(data['campaign_token'],customer,now)
        from datetime import datetime
        if data['occurred_at']<datetime.fromisoformat(meta['sent_at']):raise serializers.ValidationError('CAMPAIGN_BEFORE_SEND')
        existing=MiniAppEvent.objects.filter(customer=customer,miniapp_session=session,schema_version=3,event_type='miniapp_open',meta__source='marketing_v1',meta__campaign_key=meta['campaign_key']).first()
        if existing:return existing,True
    if version == 3:
        from products.models import Product
        from .dimensions import category_snapshot
        product = Product.objects.filter(sap_id=data['product_sap_id']).values('name', 'category_id').first() if data['product_sap_id'] else None
        path, labels = category_snapshot(data.get('category_id') if data['event_type']=='category_view' else (product or {}).get('category_id'))
        dimensions = dict(occurred_at=data['occurred_at'], branch_code=customer.store_code, branch_name=customer.store_name,
            category_path=path, category_labels=labels, product_name=(product or {}).get('name',''),
            category_context_id=data.get('category_context_id') if data.get('category_context_id') in path else None,
            active_ms=min(data['active_ms'],max(0,int((now-(session.last_engagement_at or session.started_at)).total_seconds()*1000))))
        if session.branch_code is None:
            session.branch_code=customer.store_code; session.branch_name=customer.store_name
    # Compatibility order notifications are stored as untrusted telemetry only.
    # No session order count, conversion or revenue can be changed by a client.
    event = MiniAppEvent.objects.create(miniapp_session=session, customer=customer,
        telegram_id=customer.telegram_id, session_id=session.session_id,
        event_type=data['event_type'], path=data['path'], product_sap_id=data['product_sap_id'],
        order_number=data['order_number'], meta=meta, schema_version=version, **dimensions, **banner_fields)
    if version == 3 and data["event_type"] == "engagement": session.last_engagement_at = now
    session.last_seen_at = now
    session.duration_seconds = max(0, int((now-session.started_at).total_seconds()))
    session.events_count += 1
    session.last_path = data['path']
    session.last_event_type = data['event_type']
    if data['event_type'] == 'product_view': session.product_views_count += 1
    if data['event_type'] == 'add_to_cart': session.add_to_cart_count += 1
    session.save()
    if event_uuid:
        AnalyticsReceipt.objects.create(customer=customer, client_event_id=event_uuid,
                                       event=event, payload_hash=digest)
    return event, False
