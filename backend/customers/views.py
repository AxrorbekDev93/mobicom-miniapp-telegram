from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status

from customers.models import Customer
from customers.serializers import CustomerSerializer


class MeAPIView(APIView):
    def get(self, request):
        telegram_id = getattr(request, "telegram_id", None)

        if not telegram_id:
            return Response(
                {"detail": "APP_ACCESS_DENIED", "reason": "not_from_telegram"},
                status=status.HTTP_403_FORBIDDEN,
            )

        try:
            customer = Customer.objects.get(
                telegram_id=telegram_id,
                is_active=True,
            )
        except Customer.DoesNotExist:
            reason = getattr(request, "app_access_reason", None) or "not_registered"
            return Response(
                {"detail": "APP_ACCESS_DENIED", "reason": reason},
                status=status.HTTP_403_FORBIDDEN,
            )

        data = CustomerSerializer(customer).data
        print("ME_API_DEBUG", "telegram_id=", telegram_id, "full_name=", data.get("full_name"), "store_name=", data.get("store_name"), "store_code=", data.get("store_code"))
        return Response(data)
