from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.throttling import SimpleRateThrottle
from rest_framework.views import APIView
from customers.models import Customer
from .ingestion import EventPayload, record

class TrackingRateThrottle(SimpleRateThrottle):
    scope = 'analytics'
    rate = '180/min'
    def get_cache_key(self, request, view):
        return self.cache_format % {'scope': self.scope, 'ident': getattr(request, 'telegram_id', None) or self.get_ident(request)}

class MiniAppEventTrackAPIView(APIView):
    permission_classes = [AllowAny]  # Identity is established by Telegram middleware.
    authentication_classes = []
    throttle_classes = [TrackingRateThrottle]
    def post(self, request):
        identity = getattr(request, 'telegram_id', None)
        if not identity:
            return Response({'error': 'AUTH_REQUIRED'}, status=403)
        customer = Customer.objects.filter(telegram_id=identity, is_active=True).first()
        if not customer:
            return Response({'error': 'CUSTOMER_REQUIRED'}, status=403)
        if not isinstance(request.data, dict):
            return Response({'error': 'INVALID_BODY'}, status=400)
        # Legacy body identity is permitted only when it agrees with signed identity.
        if 'telegram_id' in request.data and str(request.data['telegram_id']) != str(identity):
            return Response({'error': 'IDENTITY_MISMATCH'}, status=403)
        serializer = EventPayload(data=request.data)
        serializer.is_valid(raise_exception=True)
        event, replayed = record(customer, serializer.validated_data)
        return Response({'ok': True, 'event_id': event.pk, 'session_id': event.session_id,
                         'replayed': replayed, 'duration_seconds': event.miniapp_session.duration_seconds})
