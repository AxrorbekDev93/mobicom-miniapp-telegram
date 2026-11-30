from django.utils import timezone
from rest_framework.response import Response
from rest_framework.views import APIView
from customers.models import Customer
from customers.first_purchases import progress_for
from .home_promotion_models import HomePromotion, HomePromotionSettings


class HomePromotionsAPIView(APIView):
    def get(self, request):
        telegram_id = getattr(request, "telegram_id", None)
        if not telegram_id:
            return Response({"detail": "Authentication required"}, status=401)
        customer = Customer.objects.filter(telegram_id=telegram_id, is_active=True).first()
        if not customer:
            return Response({"detail": "Customer not found"}, status=404)
        now = timezone.now()
        response = {"enabled": False, "server_time": now.isoformat(), "cards": []}
        settings = HomePromotionSettings.objects.filter(pk=1, enabled=True).first()
        if settings:
            response["enabled"] = True
            for card in settings.cards.filter(is_active=True):
                if card.kind == HomePromotion.FIRST_PURCHASES:
                    if not progress_for(customer).get("is_active"):
                        continue
                    phase = None
                else:
                    phase = card.phase(now)
                    if phase in ("ended", "unconfigured"):
                        continue
                response["cards"].append({
                    "id": card.pk, "kind": card.kind, "title": card.title,
                    "description": card.description, "sort_order": card.sort_order,
                    "starts_at": card.starts_at.isoformat() if card.starts_at else None,
                    "ends_at": card.ends_at.isoformat() if card.ends_at else None,
                    "show_countdown": card.show_countdown, "phase": phase,
                })
        result = Response(response)
        result["Cache-Control"] = "no-store, private"
        return result
