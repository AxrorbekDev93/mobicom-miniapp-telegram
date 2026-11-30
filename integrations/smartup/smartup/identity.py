"""Explicit automation identity; order representative is not the login user."""
from django.conf import settings
from .errors import ValidationIssue


def expected_identity():
    user = str(getattr(settings, 'SMARTUP_EXPECTED_USER_ID', '')).strip()
    filial = str(getattr(settings, 'SMARTUP_EXPECTED_FILIAL_ID', '')).strip()
    rooms = getattr(settings, 'SMARTUP_EXPECTED_ROOM_IDS', [])
    if isinstance(rooms, str):
        rooms = [v.strip() for v in rooms.split(',') if v.strip()]
    if not user.isdigit() or not filial.isdigit() or not rooms or any(not str(r).isdigit() for r in rooms):
        raise ValidationIssue('automation_identity_not_configured')
    return user, filial, set(map(str, rooms))


def validate_identity(identity, *, room_id=None):
    user, filial, rooms = expected_identity()
    if not isinstance(identity, dict) or (str(identity.get('user_id')), str(identity.get('filial_id')),
            identity.get('project_code')) != (user, filial, settings.SMARTUP_PROJECT_CODE):
        raise ValidationIssue('automation_identity_mismatch')
    if room_id is not None and str(room_id) not in rooms:
        raise ValidationIssue('automation_room_not_allowed')
    return True


def validate_browser_identity(expected_backend, observed, room_id):
    validate_identity(expected_backend, room_id=room_id)
    validate_identity(observed, room_id=room_id)
    allowed = observed.get('allowed_room_ids')
    if not isinstance(allowed, list) or str(room_id) not in set(map(str, allowed)):
        raise ValidationIssue('automation_room_not_allowed')
    return True
