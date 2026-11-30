from rest_framework.views import APIView
from rest_framework.response import Response
from .models import Customer
from .first_purchases import progress_for

class FirstPurchasesAPIView(APIView):
    def get(self, request):
        telegram_id = getattr(request, 'telegram_id', None)
        if not telegram_id:
            return Response({'detail':'Authentication required'},status=401)
        customer = Customer.objects.filter(telegram_id=telegram_id,is_active=True).first()
        if not customer:
            return Response({'detail':'Customer not found'},status=404)
        return Response(progress_for(customer))
