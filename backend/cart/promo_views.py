from django.db import transaction
from rest_framework.views import APIView
from rest_framework.response import Response
from customers.models import Customer
from .models import Cart
from .services import lock_customer_cart
from .snapshots import cart_snapshot
from .quotes import attach_quote_cookie
from sales.promo import normalize, PromoError


class CartPromoView(APIView):
    @transaction.atomic
    def post(self, request):
        if not getattr(request, "telegram_id", None): return Response({"detail": "telegram_id required"}, status=401)
        customer = Customer.objects.filter(telegram_id=getattr(request, 'telegram_id', None), is_active=True).first()
        if not customer: return Response({'detail': 'Customer not found'}, status=404)
        if not isinstance(request.data, dict) or set(request.data) != {'code'}:
            return Response({'detail': 'PROMO_INVALID'}, status=400)
        try:
            code = normalize(request.data['code'])
            customer, cart, items = lock_customer_cart(customer)
            snapshot = cart_snapshot(customer, items, promo_code=code, strict_promo=True)
            if cart:
                cart.promo_code = code
                cart.save(update_fields=['promo_code'])
        except PromoError as exc:
            return Response(exc.response(), status=400)
        return attach_quote_cookie(Response(snapshot), snapshot['checkout_quote'])
