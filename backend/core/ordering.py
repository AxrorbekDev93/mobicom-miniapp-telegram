"""Temporary customer ordering switch; existing-order processing stays unchanged."""
from django.http import JsonResponse
from cart.services import CartValidationError
from .currency import currency_request

CODE = "ORDERING_TEMPORARILY_DISABLED"
MESSAGE = "Buyurtma berish vaqtincha to‘xtatilgan."
EXPLANATION = "Mini App yangilanmoqda. Tez orada buyurtma berish yana ishga tushadi."
START_MESSAGE = "Siz uchun yangi qulayliklar tayyorlayapmiz!\n\nMini App’imizda yangilanish ishlari olib borilmoqda. Shu sababli buyurtma berish vaqtincha to‘xtatilgan.\n\nTez orada yanada qulay va yangilangan Mini App bilan qaytamiz.\nTushunganingiz uchun rahmat!"

def global_ordering_enabled():
    from customers.ordering_models import MiniAppOrderingSettings
    return MiniAppOrderingSettings.objects.filter(pk=1, ordering_enabled=True).exists()

def ordering_enabled(customer=None):
    from customers.models import Customer
    from customers.ordering_models import OrderingAllowedCustomer
    if customer is None or not customer.pk:
        return False
    # Re-read status so stale checkout objects cannot bypass a subsequent block.
    if not Customer.objects.filter(pk=customer.pk, is_active=True, status=Customer.STATUS_APPROVED).exists():
        return False
    return global_ordering_enabled() or OrderingAllowedCustomer.objects.filter(customer_id=customer.pk).exists()

def require_ordering_enabled(customer=None):
    if not ordering_enabled(customer):
        raise CartValidationError(CODE)

def authenticated_ordering_customer(request):
    """Resolve credentials read-only; never trust query/body IDs or HTTP identity headers.

    This middleware precedes normal authentication. Reuse its validators; the
    downstream endpoint still performs its normal authentication independently.
    """
    from customers.models import Customer
    header = request.headers.get("Authorization", "")
    if not header.startswith("Bearer "):
        return None
    token = header[7:].strip()
    if not token:
        return None
    mobile = request.path_info.startswith("/api/mobile/v1/")
    status = request.path_info.rstrip("/") == "/api/ordering-status"
    if mobile or (status and len(token) == 64 and all(c in '0123456789abcdef' for c in token)):
        from mobile_api.models import MobileSession
        session = MobileSession.objects.select_related('customer').filter(
            token=token, is_active=True, customer__is_active=True).first()
        return session.customer if session else None
    from utils.telegram_auth import parse_init_data
    parsed = parse_init_data(token)
    telegram_id = (parsed.get('telegram_user_id') or parsed.get('id')) if parsed else None
    if not telegram_id or not str(telegram_id).isdigit():
        return None
    return Customer.objects.filter(telegram_id=int(telegram_id), is_active=True).first()

class OrderingMaintenanceMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    @currency_request
    def __call__(self, request):
        path = request.path_info.rstrip("/")
        if request.method == "GET" and path == "/api/ordering-status":
            enabled = ordering_enabled(authenticated_ordering_customer(request))
            response = JsonResponse({"ordering_enabled": enabled, "can_place_order": enabled, "global_ordering_enabled": global_ordering_enabled(), "code": None if enabled else CODE, "message": "" if enabled else MESSAGE, "explanation": "" if enabled else EXPLANATION})
            response["Vary"] = "Authorization"
            response["Cache-Control"] = "no-store"
            return response
        if request.method == "POST" and path in ("/api/orders/create", "/api/mobile/v1/checkout") and not ordering_enabled(authenticated_ordering_customer(request)):
            response = JsonResponse({"code": CODE, "error": CODE, "detail": MESSAGE, "message": MESSAGE}, status=503)
            response["Cache-Control"] = "no-store"
            response["Retry-After"] = "60"
            return response
        return self.get_response(request)
