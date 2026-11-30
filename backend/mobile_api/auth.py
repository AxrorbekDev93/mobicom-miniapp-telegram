from django.utils import timezone

from .models import MobileSession


def get_mobile_customer(request):
    header = request.headers.get("Authorization", "")

    if not header.startswith("Bearer "):
        return None

    token = header[7:].strip()
    if not token:
        return None

    try:
        session = MobileSession.objects.select_related("customer").get(
            token=token,
            is_active=True,
        )
    except MobileSession.DoesNotExist:
        return None

    session.last_used_at = timezone.now()
    session.save(update_fields=["last_used_at"])

    return session.customer
