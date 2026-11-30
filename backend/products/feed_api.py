import logging
import re
from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.throttling import SimpleRateThrottle
from customers.models import Customer
from products.models import Category, ProductFeedBanner
from tracking.models import MiniAppEvent

logger = logging.getLogger(__name__)

def eligible():
    now=timezone.now()
    return ProductFeedBanner.objects.filter(is_active=True,starts_at__lte=now,ends_at__gt=now).select_related('placement_category','destination_product','destination_category').order_by('sort_order','id')

def serialize_banner(b, request):
    try:
        b.clean_fields(exclude=['image']); b.clean()
        if not b.image: return None
        destination={'type':'none'}
        if b.destination_type=='product': destination={'type':'product','sap_id':b.destination_product.sap_id}
        elif b.destination_type=='category': destination={'type':'category','id':b.destination_category_id,'name':b.destination_category.name,'slug':b.destination_category.slug}
        elif b.destination_type=='collection': destination={'type':'collection','id':b.pk,'name':b.collection_name}
        return {'id':b.pk,'banner_format':b.banner_format,'placement':b.placement,'placement_category_id':b.placement_category_id,'placement_mode':b.placement_mode,'first_after':b.first_after,'repeat':b.repeat,'repeat_every':b.repeat_every if b.repeat else None,'sort_order':b.sort_order,'image_url':request.build_absolute_uri(b.image.url),'destination':destination}
    except (ValidationError, ValueError):
        logger.warning('Invalid feed banner config id=%s',b.pk)
        return None

class FeedBase(APIView):
    def customer(self, request):
        tg=getattr(request,'telegram_id',None)
        return Customer.objects.filter(telegram_id=tg,is_active=True).first() if tg else None
    def finalize_response(self,*args,**kwargs):
        r=super().finalize_response(*args,**kwargs);r['Cache-Control']='private, no-store';return r

class FeedBannerAPIView(FeedBase):
    def get(self,request):
        if not self.customer(request): return Response({'error':'AUTH_REQUIRED'},status=403)
        placement=request.query_params.get('placement')
        category=request.query_params.get('category_id')
        if placement not in ['home','category'] or set(request.query_params)-{'placement','category_id'}: return Response({'error':'INVALID_PLACEMENT'},status=400)
        if placement=='home' and category is not None: return Response({'error':'CATEGORY_NOT_ALLOWED'},status=400)
        if placement=='category':
            if not category or not re.fullmatch(r'[1-9][0-9]{0,17}',category): return Response({'error':'CATEGORY_REQUIRED'},status=400)
            if not Category.objects.filter(pk=category,is_active=True).exists(): return Response({'error':'CATEGORY_NOT_FOUND'},status=404)
            from .campaign_access import hidden_campaign_category_ids
            if int(category) in hidden_campaign_category_ids(self.customer(request)):
                return Response({'error':'CATEGORY_NOT_FOUND'},status=404)
        rows=eligible().filter(placement=placement,placement_category_id=category if placement=='category' else None)
        return Response({'banners':[data for b in rows if (data:=serialize_banner(b,request)) is not None]})

class FeedThrottle(SimpleRateThrottle):
    scope='feed_banner'; rate='60/min'
    def get_cache_key(self,request,view): return self.cache_format % {'scope':self.scope,'ident':str(getattr(request,'telegram_id',None))}

class FeedBannerEventAPIView(FeedBase):
    throttle_classes=[FeedThrottle]
    def post(self,request):
        customer=self.customer(request)
        if not customer:return Response({'error':'AUTH_REQUIRED'},status=403)
        d=request.data
        if not isinstance(d,dict) or set(d)!={'banner_id','event','session_id','after_product_count'}:return Response({'error':'INVALID_EVENT'},status=400)
        if type(d['banner_id']) is not int or not 1<=d['banner_id']<=9223372036854775807 or d['event'] not in ['impression','click'] or not isinstance(d['session_id'],str) or not re.fullmatch(r'[A-Za-z0-9_-]{16,128}',d['session_id']) or type(d['after_product_count']) is not int or not 0<=d['after_product_count']<=2147483647:return Response({'error':'INVALID_EVENT'},status=400)
        b=eligible().filter(pk=d['banner_id']).first()
        if not b or not serialize_banner(b,request):return Response({'error':'BANNER_UNAVAILABLE'},status=404)
        from .campaign_access import hidden_campaign_category_ids
        if b.placement_category_id in hidden_campaign_category_ids(customer):
            return Response({'error':'BANNER_UNAVAILABLE'},status=404)
        n=d['after_product_count']
        if n<b.first_after or (n!=b.first_after and (not b.repeat or (n-b.first_after)%b.repeat_every)) or (d['event']=='click' and b.destination_type=='none'):return Response({'error':'INVALID_OCCURRENCE'},status=400)
        with transaction.atomic():
            event,created=MiniAppEvent.objects.get_or_create(feed_banner=b,customer=customer,session_id=d['session_id'],event_type='feed_banner_'+d['event'],feed_after=n,defaults={'meta':{'source':'feed_banner','placement':b.placement,'category_id':b.placement_category_id,'format':b.banner_format,'destination_type':b.destination_type,'after_product_count':n}})
        return Response({'ok':True,'created':created},status=201 if created else 200)
