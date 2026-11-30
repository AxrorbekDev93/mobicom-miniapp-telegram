from django.conf import settings
from django.utils import timezone
from django.utils.dateparse import parse_datetime


class ConfigurationError(ValueError):
    pass


def integration_boundary():
    """Fail closed. Configuration is checked only by background callers."""
    if not getattr(settings, "SMARTUP_INTEGRATION_ENABLED", False):
        return None
    raw = getattr(settings, "SMARTUP_INTEGRATION_START_AT", "")
    try:
        boundary = parse_datetime(raw) if isinstance(raw, str) else raw
    except (ValueError, TypeError):
        boundary = None
    if boundary is None or not hasattr(boundary, "utcoffset") or timezone.is_naive(boundary):
        raise ConfigurationError("Smartup boshlanish sanasi vaqt mintaqasi bilan aniq berilishi kerak.")
    return boundary


def discovery_boundary():
    """New discovery only: preserve the original boundary for existing queue/recovery."""
    original = integration_boundary()
    if original is None:
        return None
    raw = getattr(settings, 'SMARTUP_PRODUCTION_CUTOVER_AT', '')
    if not raw:
        return original
    try:
        cutover = parse_datetime(raw) if isinstance(raw, str) else raw
    except (ValueError, TypeError):
        cutover = None
    if cutover is None or not hasattr(cutover, 'utcoffset') or timezone.is_naive(cutover):
        raise ConfigurationError('Production cutover must be an explicit timezone-aware timestamp.')
    return max(original, cutover)
