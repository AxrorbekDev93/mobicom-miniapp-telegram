"""Connector boundary. No network, order, inventory, pricing or loyalty side effects."""
import hashlib
import json
from decimal import Decimal
from django.db import transaction, IntegrityError
from django.core.exceptions import ValidationError
from rest_framework import serializers
from .models import Customer, OfflinePurchase, OfflinePurchaseItem
from stores.models import Store
from products.models import Product

class ItemInput(serializers.Serializer):
    product_sap_id=serializers.CharField(max_length=100)
    product_name=serializers.CharField(max_length=255)
    quantity=serializers.DecimalField(max_digits=14,decimal_places=3,min_value=Decimal('0.001'))
    unit_price=serializers.DecimalField(max_digits=18,decimal_places=2,min_value=0)
    line_total=serializers.DecimalField(max_digits=18,decimal_places=2,min_value=0)
    discount_amount=serializers.DecimalField(max_digits=18,decimal_places=2,min_value=0,required=False,allow_null=True,default=None)

class PurchaseInput(serializers.Serializer):
    source=serializers.RegexField(r'^[A-Za-z0-9_-]+$',max_length=64)
    external_id=serializers.CharField(max_length=160)
    customer_sap_id=serializers.CharField(max_length=100)
    store_code=serializers.CharField(max_length=20)
    store_name=serializers.CharField(max_length=255)
    purchased_at=serializers.DateTimeField()
    total_amount=serializers.DecimalField(max_digits=18,decimal_places=2,min_value=0)
    discount_amount=serializers.DecimalField(max_digits=18,decimal_places=2,min_value=0,required=False,allow_null=True,default=None)
    final_amount=serializers.DecimalField(max_digits=18,decimal_places=2,min_value=0)
    items=ItemInput(many=True,allow_empty=False,max_length=1000)
    def validate(self,data):
        # Source rounding/tax conventions are not invented here. Known discount must reconcile.
        if data['discount_amount'] is not None and data['total_amount']-data['discount_amount']!=data['final_amount']:
            raise serializers.ValidationError('Totals do not reconcile')
        return data

def upsert_offline_purchase(payload):
    form=PurchaseInput(data=payload)
    if not form.is_valid(): return {'status':'failed','reason':'INVALID_PAYLOAD','errors':form.errors}
    data=dict(form.validated_data)
    digest=hashlib.sha256(json.dumps(data,sort_keys=True,default=str).encode()).hexdigest()
    try:
        with transaction.atomic():
            customer=Customer.objects.select_for_update().filter(sap_id=data.pop('customer_sap_id')).first()
            if not customer: return {'status':'failed','reason':'CUSTOMER_NOT_FOUND'}
            store=Store.objects.filter(store_code=data['store_code']).first()
            if not store: return {'status':'failed','reason':'STORE_NOT_FOUND'}
            existing=OfflinePurchase.objects.select_for_update().filter(source=data['source'],external_id=data['external_id']).first()
            if existing and existing.customer_id!=customer.pk:return {'status':'failed','reason':'CUSTOMER_IDENTITY_CONFLICT'}
            if existing and existing.payload_hash==digest:return {'status':'skipped','id':existing.pk,'unmatched_product_sap_ids':list(existing.items.filter(product__isnull=True).values_list('product_sap_id',flat=True))}
            items=data.pop('items')
            products={p.sap_id:p for p in Product.objects.filter(sap_id__in=[i['product_sap_id'] for i in items])}
            purchase=existing or OfflinePurchase()
            for key,value in data.items():setattr(purchase,key,value)
            purchase.customer=customer;purchase.store=store;purchase.payload_hash=digest
            purchase.full_clean();purchase.save()
            if existing:purchase.items.all().delete()
            OfflinePurchaseItem.objects.bulk_create([OfflinePurchaseItem(offline_purchase=purchase,product=products.get(i['product_sap_id']),**i) for i in items])
            return {'status':'updated' if existing else 'created','id':purchase.pk,'unmatched_product_sap_ids':sorted({i['product_sap_id'] for i in items if i['product_sap_id'] not in products})}
    except IntegrityError:
        return {'status':'failed','reason':'CONCURRENT_IDENTITY_CONFLICT'}

    except ValidationError as error:
        return {"status":"failed","reason":"INVALID_DOCUMENT","errors":error.message_dict if hasattr(error,"message_dict") else error.messages}
