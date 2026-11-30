import re
from datetime import timedelta
from django.utils import timezone
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.throttling import SimpleRateThrottle
from customers.models import Customer
from products.models import Product
from .models import EntryPromotion
from .entry_services import current_promotion, record_behavior, scheduled, window_seconds

class EntryThrottle(SimpleRateThrottle):
    scope = 'entry_promotion'
    rate = '30/min'
    def get_cache_key(self, request, view):
        return self.cache_format % {'scope': self.scope, 'ident': str(getattr(request, 'telegram_id', None)) or self.get_ident(request)}

class EntryBase(APIView):
    authentication_classes = []  # Existing Telegram middleware validates initData.
    def customer(self, request):
        return Customer.objects.filter(telegram_id=getattr(request, 'telegram_id', None), is_active=True).first() if getattr(request,'telegram_id',None) else None
    def finalize_response(self, *args, **kwargs):
        response = super().finalize_response(*args, **kwargs)
        response['Cache-Control'] = 'private, no-store'
        return response

class EntryPromotionAPIView(EntryBase):
    def get(self, request):
        customer = self.customer(request)
        if not customer: return Response({'error':'AUTH_REQUIRED'}, status=403)
        p = current_promotion(customer)
        if not p: return Response({'promotion':None})
        destination = {'type':'product','sap_id':p.product.sap_id} if p.destination_type=='product' else {'type':'category','category_id':p.category_id,'name':p.category.name}
        return Response({'promotion':{'claim_required':True,'id':p.pk,'image_url':request.build_absolute_uri(p.image.url),'display_seconds':p.display_seconds,'cta_text':p.cta_text,'destination':destination}})

class EntryPromotionEventAPIView(EntryBase):
    throttle_classes = [EntryThrottle]
    def post(self, request):
        customer = self.customer(request)
        if not customer: return Response({'error':'AUTH_REQUIRED'},status=403)
        data = request.data
        if not isinstance(data,dict) or set(data)-{'promotion_id','session_id','event','reason','sap_id'}:
            return Response({'error':'INVALID_EVENT'},status=400)
        session = data.get('session_id');kind=data.get('event')
        if not isinstance(session,str) or not re.fullmatch(r'[A-Za-z0-9_-]{16,128}',session) or type(data.get('promotion_id')) is not int:
            return Response({'error':'INVALID_EVENT'},status=400)
        p = EntryPromotion.objects.select_related('product','category').filter(pk=data['promotion_id']).first()
        if not p: return Response({'error':'PROMOTION_NOT_FOUND'},status=404)
        # Already-visible campaigns may close after expiry; new impression/click may not.
        if kind in ('claim','impression','click') and not scheduled(EntryPromotion.objects.filter(pk=p.pk)).exists():
            return Response({'error':'PROMOTION_INACTIVE'},status=409)
        reason=data.get('reason','manual')
        if kind=='close' and reason not in ('manual','timeout','route','back'): return Response({'error':'INVALID_REASON'},status=400)
        product=Product.objects.filter(sap_id=data.get('sap_id')).first() if kind=='product_view' else None
        try: event,created=record_behavior(customer,p,session,kind,reason=reason,product=product)
        except ValueError as exc: return Response({'error':str(exc)},status=400)
        response={'ok':True,'event_id':event.pk}
        if kind == 'claim':
            response.update(claimed=True, remaining_ms=max(0, int((event.created_at+timedelta(seconds=15)-timezone.now()).total_seconds()*1000)))
        if kind=='click':
            seconds=window_seconds()
            response['attribution']={'click_id':event.pk,'session_id':session,'expires_at':event.created_at+timedelta(seconds=seconds)} if seconds else None
        return Response(response,status=201 if created else 200)
