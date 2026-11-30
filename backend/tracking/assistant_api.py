import uuid
from decimal import Decimal
from django.db import transaction,IntegrityError
from django.utils import timezone
from rest_framework import serializers
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.throttling import SimpleRateThrottle
from customers.models import Customer
from products.serializers import ProductSerializer
from .assistant_models import AssistantConversation,AssistantTurn,AssistantRecommendation
from .assistant_engine import answer

class AssistantThrottle(SimpleRateThrottle):
    scope='assistant';rate='20/min'
    def get_cache_key(self,request,view):
        return self.cache_format%{'scope':self.scope,'ident':getattr(request,'telegram_id',None) or self.get_ident(request)}
class Query(serializers.Serializer):
    text=serializers.CharField(max_length=500,trim_whitespace=True)
    conversation_id=serializers.UUIDField(required=False,allow_null=True)
    request_id=serializers.UUIDField()
class Click(serializers.Serializer):
    recommendation_id=serializers.IntegerField(min_value=1)
def owner(request):
    return Customer.objects.filter(telegram_id=getattr(request,'telegram_id',None),is_active=True).first() if getattr(request,'telegram_id',None) else None

def payload(turn,request,rows=None):
    recs=list(turn.recommendations.select_related('product','product__category').order_by('position'))
    if rows is None:rows=list(ProductSerializer([r.product for r in recs],many=True,context={'customer':turn.conversation.customer,'request':request}).data)
    ids={r.sap_id:r.pk for r in recs}
    items=[{**r,'recommendation_id':ids[r['sap_id']]} for r in rows if r['sap_id'] in ids and r['can_order_local'] and r['local_stock']>0]
    return {'version':2,'conversation_id':str(turn.conversation_id),'turn_id':str(turn.pk),'answer':turn.answer,'items':items}
class AssistantQueryAPIView(APIView):
    throttle_classes=[AssistantThrottle]
    def post(self,request):
        customer=owner(request)
        if not customer:return Response({'detail':'AUTH_REQUIRED'},status=403)
        form=Query(data=request.data);form.is_valid(raise_exception=True);data=form.validated_data
        existing=AssistantTurn.objects.select_related('conversation__customer').filter(request_id=data['request_id']).first()
        if existing:
            if existing.conversation.customer_id!=customer.pk or existing.question!=data['text']:return Response({'detail':'REQUEST_CONFLICT'},status=409)
            return Response(payload(existing,request),headers={'Cache-Control':'private, no-store'})
        conversation=None
        if data.get('conversation_id'):
            conversation=AssistantConversation.objects.filter(pk=data['conversation_id'],customer=customer).first()
            if not conversation:return Response({'detail':'CONVERSATION_NOT_FOUND'},status=404)
        if conversation and conversation.branch_code!=customer.store_code:conversation=None
        previous=conversation.turns.filter(intent__has_key='last_skus').order_by('-created_at').first() if conversation else None
        message,rows,intent=answer(customer,data['text'],request,previous.intent if previous else None)
        try:
            with transaction.atomic():
                if not conversation:conversation=AssistantConversation.objects.create(customer=customer,branch_code=customer.store_code)
                turn=AssistantTurn.objects.create(conversation=conversation,request_id=data['request_id'],question=data['text'],answer=message,intent=intent)
                products={p.sap_id:p for p in __import__('products.models',fromlist=['Product']).Product.objects.filter(sap_id__in=[r['sap_id'] for r in rows])}
                AssistantRecommendation.objects.bulk_create([AssistantRecommendation(turn=turn,product=products[r['sap_id']],sap_id=r['sap_id'],product_name=r['name'],price=Decimal(r['final_price']),currency=r['currency'],position=i) for i,r in enumerate(rows)])
        except IntegrityError:
            turn=AssistantTurn.objects.select_related('conversation__customer').filter(request_id=data['request_id'],conversation__customer=customer,question=data['text']).first()
            if not turn:return Response({'detail':'REQUEST_CONFLICT'},status=409)
            return Response(payload(turn,request),headers={'Cache-Control':'private, no-store'})
        return Response(payload(turn,request,rows),headers={'Cache-Control':'private, no-store'})
class AssistantClickAPIView(APIView):
    throttle_classes=[AssistantThrottle]
    def post(self,request):
        customer=owner(request)
        if not customer:return Response({'detail':'AUTH_REQUIRED'},status=403)
        form=Click(data=request.data);form.is_valid(raise_exception=True)
        rec=AssistantRecommendation.objects.filter(pk=form.validated_data['recommendation_id'],turn__conversation__customer=customer).first()
        if not rec:return Response({'detail':'RECOMMENDATION_NOT_FOUND'},status=404)
        AssistantRecommendation.objects.filter(pk=rec.pk).update(clicked_at=timezone.now())
        return Response({'ok':True},headers={'Cache-Control':'private, no-store'})
