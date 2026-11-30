"""Exact identity resolution; never guess a person ID from a name or SAP code."""
import re
from django.utils import timezone
from .errors import ValidationIssue


def resolve_customer(customer, room_id, client, *, persist=True):
    # Older local schemas do not have smartup_id yet. Do not add a conflicting
    # migration until the production Customer migration history is available.
    direct = str(getattr(customer, "smartup_id", "") or "").strip()
    mapping = None
    if not direct:
        from .models import SmartupCustomerMapping
        mapping = SmartupCustomerMapping.objects.filter(
            customer_id=customer.pk, is_active=True, verified_at__isnull=False).first()
    person_id = direct or (mapping.smartup_person_id if mapping else "")
    if not re.fullmatch(r"[1-9][0-9]*", person_id):
        raise ValidationIssue("customer_mapping_missing")
    found = client.search_customer(person_id, room_id)
    if (found["count"] != 1 or len(found["rows"]) != 1
            or str(found["rows"][0]["person_id"]) != person_id):
        if found['count']!=0 or found['rows']:
            raise ValidationIssue('customer_mapping_missing')
        from .branch_review import membership
        rooms=membership(client,person_id,room_id)
        if rooms:
            raise ValidationIssue('store_customer_mismatch',{'person_id':person_id,
                'customer_name':customer.full_name,'expected_room_id':str(room_id),
                'smartup_rooms':rooms,'identity_evidence':'exact_membership_lookup'})
        # Only exact candidate evidence can distinguish missing room membership.
        candidate=client.search_unattached_customer(person_id,room_id)
        if candidate['count']==1 and len(candidate['rows'])==1 and str(candidate['rows'][0]['person_id'])==person_id:
            raise ValidationIssue('customer_room_missing',{'person_id':person_id,
                'customer_name':candidate['rows'][0]['name'],'expected_room_id':str(room_id),
                'identity_evidence':'exact_unattached_candidate'})
        raise ValidationIssue("customer_mapping_missing")
    # Persist only a remotely verified identity. An invalid primary ID must not
    # silently fall back to an unrelated previously mapped customer.
    if persist:
        from .models import SmartupCustomerMapping
        SmartupCustomerMapping.objects.update_or_create(customer_id=customer.pk, defaults={
            "smartup_person_id": person_id, "verified_at": timezone.now(), "is_active": True})
    return person_id
