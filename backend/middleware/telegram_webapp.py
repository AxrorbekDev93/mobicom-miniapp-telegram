from django.http import JsonResponse
from io import BytesIO
import time
from utils.telegram_auth import parse_init_data
from registrations.models import PendingRegistration
from registrations.deep_links import normalize_target, remember_target

ALLOWED_PREFIXES = (
    "/admin/",
    "/static/",
    "/media/",
    "/api/mobile/v1/",
)

ALLOWED_EXACT = (
    "/favicon.ico",
)

ALLOWED_API_EXACT = (
    "/api/currency/",
    "/api/telegram/webhook/",
    "/api/hero-banner/",
    "/api/hero-banner/image/",
)

PUBLIC_API_WHEN_BLOCKED = (
    "/api/telegram/webhook/",
    "/api/miniapp/debts/",
)

def build_block_response(status_code: int, reason: str):
    return JsonResponse(
        {
            "detail": "APP_ACCESS_DENIED",
            "reason": reason,
        },
        status=status_code,
    )


class TelegramWebAppAuthMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        request.telegram_id = None
        request.telegram_init = None
        request.app_access_reason = None

        path = request.path or "/"
        if path == "/api/tracking/events/track/":
            length = request.META.get("CONTENT_LENGTH", "")
            if length and (not length.isdigit() or int(length) > 8192):
                return JsonResponse({"error": "TRACKING_BODY_TOO_LARGE"}, status=413)
            body = request.read(8193)
            if len(body) > 8192:
                return JsonResponse({"error": "TRACKING_BODY_TOO_LARGE"}, status=413)
            request._body = body
            request._stream = BytesIO(body)


        for prefix in ALLOWED_PREFIXES:
            if path.startswith(prefix):
                return self.get_response(request)

        if path in ALLOWED_EXACT or path in ALLOWED_API_EXACT:
            return self.get_response(request)

        auth = request.headers.get("Authorization", "")
        telegram_id = None
        telegram_init = None

        if auth.startswith("Bearer "):
            init_data = auth[len("Bearer "):].strip()
            parsed = parse_init_data(init_data)
            if parsed:
                telegram_init = parsed
                telegram_id = parsed.get("telegram_user_id") or parsed.get("id")

        if telegram_id and str(telegram_id).isdigit():
            request.telegram_id = int(telegram_id)
            request.telegram_init = telegram_init

        if path == "/api/tracking/events/track/" and request.telegram_id:
            try:
                signed_at = int((telegram_init or {}).get("auth_date", 0))
            except (TypeError, ValueError):
                signed_at = 0
            if signed_at <= 0 or not -60 <= time.time()-signed_at <= 86400:
                return build_block_response(403, "invalid_auth_date")

        if path.startswith("/api/") and path not in PUBLIC_API_WHEN_BLOCKED:
            # 1. Telegram auth bo'lmasa
            if not request.telegram_id:
                request.app_access_reason = "not_from_telegram"
                return build_block_response(403, "not_from_telegram")

            from customers.models import Customer

            customer = Customer.objects.filter(telegram_id=request.telegram_id).first()

            # 2. Approved + active customer bo'lsa ruxsat
            if customer and bool(getattr(customer, "is_active", False)):
                return self.get_response(request)

            # Persist only navigation metadata owned by this verified Telegram user.
            # The explicit current route takes priority over an older signed launch.
            target = normalize_target(request.headers.get("X-Mobicom-Start-Param", "")) or normalize_target((telegram_init or {}).get("start_param", ""))
            if target:
                try:
                    remember_target(request.telegram_id, target)
                except OSError:
                    return JsonResponse({"detail": "DEEP_LINK_STATE_UNAVAILABLE"}, status=503)

            # 3. Pending / rejected / not_registered holatini tekshiramiz
            pending = PendingRegistration.objects.filter(telegram_id=request.telegram_id).order_by("-id").first()

            if pending:
                if pending.status == "pending":
                    request.app_access_reason = "pending"
                    return build_block_response(403, "pending")

                if pending.status == "rejected":
                    request.app_access_reason = "rejected"
                    return build_block_response(403, "rejected")

            request.app_access_reason = "not_registered"
            return build_block_response(403, "not_registered")

        return self.get_response(request)
