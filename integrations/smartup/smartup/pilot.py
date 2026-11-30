"""Autosend eligibility; command/function names retained for operational compatibility."""
from django.conf import settings
from .config import integration_boundary
from .errors import ValidationIssue

PILOT_USER = '108618'


def validate_pilot_config():
    raw = getattr(settings, 'SMARTUP_AUTOSEND_ALLOWED_SMARTUP_IDS', '')
    ids = {v.strip() for v in raw.split(',') if v.strip()} if isinstance(raw, str) else {str(v).strip() for v in (raw or ()) if str(v).strip()}
    if str(getattr(settings, 'SMARTUP_EXPECTED_USER_ID', '')) != PILOT_USER:
        raise ValidationIssue('automation_identity_mismatch')
    if integration_boundary() is None:
        raise ValidationIssue('pilot_boundary_denied')
    return ids


def validate_pilot_order(order, payload=None):
    ids = validate_pilot_config()
    person = str(getattr(order.customer, 'smartup_id', '') or '').strip()
    if not person and getattr(order.customer, 'pk', None):
        from .models import SmartupCustomerMapping
        person = str(SmartupCustomerMapping.objects.filter(customer_id=order.customer.pk,
            is_active=True, verified_at__isnull=False).values_list('smartup_person_id', flat=True).first() or '')
    if ids and person not in ids:
        raise ValidationIssue('pilot_customer_denied')
    if order.created_at < integration_boundary() or order.status == 'cancelled':
        raise ValidationIssue('pilot_boundary_denied')
    if payload is not None:
        if not person or not isinstance(payload, dict) or str(payload.get('person_id') or '').strip() != person:
            raise ValidationIssue('finalizer_guard_mismatch')


def fresh_pilot_guard(job, payload=None):
    from orders.models import Order
    validate_pilot_order(Order.objects.select_related('customer').get(pk=job.source_order.pk), payload)
    if not getattr(settings, 'SMARTUP_WRITE_ENABLED', False):
        raise ValidationIssue('pilot_write_disabled')
    from .branch_review import guard_review
    guard_review(job,payload)
    from .legacy_guard import check_legacy_order
    check_legacy_order(job.source_order.pk)
