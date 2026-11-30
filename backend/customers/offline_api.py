from django.db.models import Prefetch, Sum
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import serializers
from .models import Customer, OfflinePurchase, OfflinePurchaseItem
from .purchase_history import recent_products
from products.serializers import ProductSerializer
from products.models import CategoryWarranty
from new_arrivals.models import NewArrival
from django.db.models import Q

class ItemSerializer(serializers.ModelSerializer):
    image_url=serializers.SerializerMethodField()
    def get_image_url(self,obj):
        p=obj.product
        return (p.image.url if p.image else p.image_url) if p else ''
    class Meta:
        model=OfflinePurchaseItem
        fields=['id','product_id','product_sap_id','product_name','quantity','unit_price','line_total','discount_amount','image_url']

class PurchaseSerializer(serializers.ModelSerializer):
    def to_representation(self,instance):
        from core.currency import present_order
        return present_order(super().to_representation(instance),instance.currency)
    items=ItemSerializer(many=True,read_only=True)
    total_qty=serializers.SerializerMethodField()
    def get_total_qty(self,obj):return str(sum(i.quantity for i in obj.items.all()))
    class Meta:
        model=OfflinePurchase
        fields=['id','currency','source','external_id','store_code','store_name','purchased_at','total_amount','discount_amount','final_amount','total_qty','items']

class PurchaseListSerializer(PurchaseSerializer):
    def get_total_qty(self,obj):return str(obj.qty or 0)
    class Meta(PurchaseSerializer.Meta):
        fields=[f for f in PurchaseSerializer.Meta.fields if f!='items']

class CustomerReadView(APIView):
    def customer(self,request):
        return Customer.objects.filter(telegram_id=getattr(request,'telegram_id',None),is_active=True).first()

class OfflineHistoryAPIView(CustomerReadView):
    def get(self,request,pk=None):
        customer=self.customer(request)
        if not customer:return Response({'detail':'AUTH_REQUIRED'},status=403)
        qs=OfflinePurchase.objects.filter(customer=customer).prefetch_related(Prefetch('items',queryset=OfflinePurchaseItem.objects.select_related('product')))
        if pk is not None:return Response(PurchaseSerializer(get_object_or_404(qs,pk=pk)).data)
        try:
            page=max(1,int(request.query_params.get('page',1)));size=min(50,max(1,int(request.query_params.get('page_size',20))))
        except (ValueError,TypeError):return Response({'detail':'INVALID_PAGINATION'},status=400)
        qs=qs.prefetch_related(None).annotate(qty=Sum('items__quantity'))
        count=qs.count();rows=list(qs[(page-1)*size:page*size])
        # List payload excludes items; detail is fetched separately.
        data=PurchaseListSerializer(rows,many=True).data
        return Response({'page':page,'page_size':size,'total':count,'items':[{k:v for k,v in p.items() if k!='items'} for p in data]})

class PurchasedProductSerializer(ProductSerializer):
    def get_is_new(self,obj):return obj.pk in self.context['new_ids']
    def get_warranty(self,obj):return self.context['warranties'].get(obj.category_id)

class PurchasedProductsAPIView(CustomerReadView):
    def get(self,request):
        customer=self.customer(request)
        if not customer:return Response({'detail':'AUTH_REQUIRED'},status=403)
        pairs=recent_products(customer,20)
        products=[p for p,_ in pairs];today=timezone.localdate()
        new_ids=set(NewArrival.objects.filter(product_id__in=[p.pk for p in products],status=NewArrival.Status.ACTIVE,start_date__lte=today).filter(Q(end_date__isnull=True)|Q(end_date__gte=today)).values_list('product_id',flat=True))
        warranties={w.category_id:{'period':w.period,'return_condition':w.return_condition,'note':w.note} for w in CategoryWarranty.objects.filter(category_id__in=[p.category_id for p in products],is_active=True)}
        data=PurchasedProductSerializer(products,many=True,context={'request':request,'customer':customer,'new_ids':new_ids,'warranties':warranties}).data
        return Response({'items':[{**p,'last_purchased_at':pairs[i][1]} for i,p in enumerate(data)]})


class FrequentProductsAPIView(CustomerReadView):
    def get(self,request):
        customer=self.customer(request)
        if not customer:return Response({'detail':'AUTH_REQUIRED'},status=403)
        try:
            page=max(1,int(request.query_params.get('page',1)))
            size=min(50,max(1,int(request.query_params.get('page_size',20))))
        except (ValueError,TypeError):
            return Response({'detail':'INVALID_PAGINATION'},status=400)
        from .frequent_products import frequent_products
        ranked=frequent_products(customer)
        total=len(ranked)
        rows=ranked[(page-1)*size:page*size]
        products=[product for product,history in rows]
        today=timezone.localdate()
        new_ids=set(NewArrival.objects.filter(product_id__in=[p.pk for p in products],status=NewArrival.Status.ACTIVE,start_date__lte=today).filter(Q(end_date__isnull=True)|Q(end_date__gte=today)).values_list('product_id',flat=True))
        warranties={w.category_id:{'period':w.period,'return_condition':w.return_condition,'note':w.note} for w in CategoryWarranty.objects.filter(category_id__in=[p.category_id for p in products],is_active=True)}
        data=PurchasedProductSerializer(products,many=True,context={'request':request,'customer':customer,'new_ids':new_ids,'warranties':warranties}).data
        response=Response({'page':page,'page_size':size,'total':total,'has_more':page*size<total,
            'items':[{**item,'last_purchased_at':rows[i][1]['last_purchased_at'],'purchased_quantity':str(rows[i][1]['net_quantity'])} for i,item in enumerate(data)]})
        response['Cache-Control']='private, no-store'
        return response
