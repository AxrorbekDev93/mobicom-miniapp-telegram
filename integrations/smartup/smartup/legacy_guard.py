"""Production has orders.SmartupOrderSync; a second sender requires a cutover."""
from django.apps import apps
from django.conf import settings
from .errors import ValidationIssue


def check_legacy_order(order_id):
    try:
        legacy_model = apps.get_model('orders', 'SmartupOrderSync')
    except LookupError:
        return None  # Older isolated local schema.
    legacy = legacy_model.objects.filter(order_id=order_id).first()
    if legacy is None:
        raise ValidationIssue('legacy_queue_handoff_required')
    if (not getattr(settings, 'SMARTUP_LEGACY_SENDER_DISABLED', False)
            or legacy.smartup_deal_id or legacy.attempts or legacy.status != 'pending'):
        raise ValidationIssue('legacy_queue_handoff_required')
    return legacy.pk
