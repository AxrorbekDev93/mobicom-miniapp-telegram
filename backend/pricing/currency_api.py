from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView
from core.currency import public_config


class CurrencyInfoAPIView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]

    def get(self, request):
        response = Response(public_config())
        response['Cache-Control'] = 'no-store'
        return response
