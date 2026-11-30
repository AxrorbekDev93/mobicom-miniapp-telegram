"""Explicit store eligibility and READ-verified mapping configuration."""
import json
import os
from pathlib import Path
from django.conf import settings
from .errors import ValidationIssue

FIELDS = ('smartup_workplace_code','smartup_workplace_name','smartup_representative_code',
          'smartup_representative_name','smartup_warehouse_code','smartup_warehouse_name',
          'service_warehouse_id','service_warehouse_name','price_type_id','price_type_name',
          'expeditor_id','expeditor_name','payment_type_id','payment_type_name')
TOPICS = ('new_topic_id','confirmed_topic_id','processing_topic_id','shipped_topic_id','completed_topic_id','cancelled_topic_id')


def load_manifest(path=None):
    path = path or getattr(settings,'SMARTUP_STORE_COVERAGE_MANIFEST','') or os.getenv('SMARTUP_STORE_COVERAGE_MANIFEST','')
    if not path:
        return None
    data = json.loads(Path(path).read_text())
    if data.get('version') != 1 or not isinstance(data.get('stores'),list):
        raise ValidationIssue('store_manifest_invalid')
    codes = [r.get('store_code') for r in data['stores']]
    if len(codes)!=len(set(codes)) or any(not isinstance(c,str) or not c.isdigit() for c in codes):
        raise ValidationIssue('store_manifest_invalid')
    for row in data['stores']:
        if row.get('verification','UNRESOLVED') not in ('VERIFIED','UNRESOLVED'):
            raise ValidationIssue('store_manifest_invalid')
        if row.get('eligibility') not in ('ELIGIBLE','NOT_ELIGIBLE','UNRESOLVED'):
            raise ValidationIssue('store_manifest_invalid')
        if row['eligibility']=='ELIGIBLE' and row.get('verification')=='VERIFIED':
            mapping=row.get('mapping',{})
            if row.get('verification')!='VERIFIED' or set(mapping)!=set(FIELDS) or any(not isinstance(v,str) or not v for v in mapping.values()):
                raise ValidationIssue('store_manifest_invalid')
            if any(not mapping[k].isdigit() for k in FIELDS if k.endswith('_id') or k.endswith('_code')):
                raise ValidationIssue('store_manifest_invalid')
    return data


def require_store(code):
    manifest=load_manifest()
    if manifest is None: # Existing installations opt in through an explicit production manifest.
        return
    row=next((r for r in manifest['stores'] if r['store_code']==str(code)),None)
    if row is None or row['eligibility']=='UNRESOLVED':
        raise ValidationIssue('store_mapping_missing')
    if row['eligibility']!='ELIGIBLE':
        raise ValidationIssue('store_not_eligible')
    if row.get('verification')!='VERIFIED':
        raise ValidationIssue('store_mapping_missing')
    from stores.models import Store
    if not Store.objects.filter(store_code=code,is_active=True).exists():
        raise ValidationIssue('store_not_eligible')
    from notifications.models import SaleGroup
    group=SaleGroup.objects.filter(store__store_code=code,is_active=True).first()
    if not group or not group.group_id or any(not getattr(group,k) for k in TOPICS):
        raise ValidationIssue('store_telegram_mapping_missing')


def exact(result,key,value,name=None):
    rows=result.get('rows',[])
    if result.get('count')!=1 or len(rows)!=1 or str(rows[0].get(key))!=str(value) or (name and rows[0].get('name')!=name):
        raise ValidationIssue('store_mapping_verification_failed')


def verify_mapping(row,client,model,person_id):
    """No remote write; require room/representative/warehouse/context membership."""
    from .protocol import PRODUCT_FORM,model_envelope
    m=row['mapping'];room=m['smartup_workplace_code']
    if room not in set(map(str,model.get('room_ids',[]))):
        raise ValidationIssue('session_room_not_allowed')
    if model.get('user_id') and str(model['user_id'])!=m['smartup_representative_code']:
        raise ValidationIssue('session_representative_locked')
    exact(client.search_workplace(room),'room_id',room,m['smartup_workplace_name'])
    exact(client.search_representative(m['smartup_representative_code'],room),'user_id',m['smartup_representative_code'],m['smartup_representative_name'])
    exact(client.search_customer(person_id,room),'person_id',person_id)
    _,products=model_envelope(client._read('/b'+PRODUCT_FORM+'&model',{'room_id':room,'person_id':person_id}),PRODUCT_FORM)
    warehouses={(str(w[0]),w[1]) for w in products.get('warehouses',[])}
    if (m['smartup_warehouse_code'],m['smartup_warehouse_name']) not in warehouses or (m['service_warehouse_id'],m['service_warehouse_name']) not in warehouses:
        raise ValidationIssue('warehouse_context_mismatch')
    prices=client.get_price_types(room_id=room,person_id=person_id,warehouse_id=m['smartup_warehouse_code'])
    if len([p for p in prices if str(p['id'])==m['price_type_id'] and p['name']==m['price_type_name']])!=1:
        raise ValidationIssue('price_type_missing')
    ctx=client.get_next_step({'room_id':room,'user_id':m['smartup_representative_code'],'person_id':person_id,
        'deal_date':model['deal_date'],'delivery_date':model['delivery_date'],'delivery_number':None,
        'product_ids':[],'warehouse_ids':[m['smartup_warehouse_code']]})
    for field,key in [('expeditor','expeditors'),('payment_type','payment_types')]:
        if (m[field+'_id'],m[field+'_name']) not in {(str(v[0]),v[1]) for v in ctx.get(key,[])}:
            raise ValidationIssue(field+'_context_mismatch')
    return True


def health(manifest=None):
    from stores.models import Store
    from notifications.models import SaleGroup
    from .models import SmartupStoreMapping
    from .pilot import validate_pilot_config
    manifest=manifest or load_manifest()
    if manifest is None:raise ValidationIssue('store_manifest_missing')
    config={r['store_code']:r for r in manifest['stores']}
    result={'customer_coverage':'NOT ALL' if validate_pilot_config() else 'ALL','eligible':0,'smartup_mapped':0,'telegram_mapped':0,'unresolved':[],'stores':[]}
    allowed={str(r) for r in getattr(settings,'SMARTUP_EXPECTED_ROOM_IDS',[])}
    for s in Store.objects.all().order_by('store_code'):
        row=config.get(s.store_code,{})
        status=row.get('eligibility','UNRESOLVED')
        mapping=SmartupStoreMapping.objects.filter(store_id=s.store_code,is_active=True).first()
        group=SaleGroup.objects.filter(store=s,is_active=True).first()
        telegram=bool(group and group.group_id and all(getattr(group,k) for k in TOPICS))
        mapped=bool(mapping and row.get('mapping') and all(str(getattr(mapping,k))==v for k,v in row['mapping'].items()) and mapping.smartup_workplace_code in allowed)
        if status=='ELIGIBLE':
            result['eligible']+=1
            result['smartup_mapped']+=int(mapped and s.is_active)
            result['telegram_mapped']+=int(telegram)
        issue=status=='UNRESOLVED' or (status=='ELIGIBLE' and not (s.is_active and mapped and telegram)) or (status=='NOT_ELIGIBLE' and mapping is not None)
        if issue:result['unresolved'].append(s.store_code)
        result['stores'].append({'store':s.store_code,'name':s.store_name,'eligibility':status,'smartup':mapped,'telegram':telegram,'status':'WARN' if issue else 'PASS','reason':row.get('reason','New store requires verification')})
    missing=sorted(set(config)-set(Store.objects.values_list('store_code',flat=True)))
    result['unresolved'].extend(missing)
    result['status']='PASS' if result['customer_coverage']=='ALL' and not result['unresolved'] else 'WARN'
    return result
