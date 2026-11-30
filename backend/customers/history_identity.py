"""Explicit, audited exceptions for verified accounts of one Smartup customer."""
import hashlib
import json

PROFILE_FIELDS=('pk','telegram_id','sap_id','smartup_id','sap_name','smartup_name','full_name','phone')

def profile_fingerprint(customer):
    payload={name:getattr(customer,name) for name in PROFILE_FIELDS}
    return hashlib.sha256(json.dumps(payload,sort_keys=True,ensure_ascii=False,separators=(',',':')).encode()).hexdigest()

def verified_shared_identity(customer,identity):
    from .history_identity_models import CustomerHistoryIdentity
    return CustomerHistoryIdentity.objects.filter(customer_id=customer.pk,smartup_id=identity,
        profile_fingerprint=profile_fingerprint(customer),is_active=True).exists()
