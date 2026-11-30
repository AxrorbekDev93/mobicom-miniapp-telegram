"""Bounded read models for history, Home and future AI consumers; no connector runs here."""
from django.db.models import Max, Sum, Q, Prefetch, Exists, OuterRef
from django.utils import timezone
from .models import OfflinePurchase, OfflinePurchaseItem
from orders.models import Order, OrderItem

def get_customer_purchase_context(customer, limit=10):
    limit=max(1,min(int(limit),20))
    offline=list(OfflinePurchase.objects.filter(customer=customer).prefetch_related(Prefetch('items',queryset=OfflinePurchaseItem.objects.order_by('pk')[:50],to_attr='context_items'))[:limit])
    online=list(Order.objects.filter(customer=customer).prefetch_related(Prefetch('items',queryset=OrderItem.objects.order_by('pk')[:50],to_attr='context_items')).order_by('-created_at','-pk')[:limit])
    def item_context(items):
        return [{'sap_id':i.product_sap_id,'name':i.product_name,'quantity':str(i.quantity),'unit_price':str(getattr(i,'unit_price',getattr(i,'final_price',0))),'line_total':str(i.line_total)} for i in items]
    return {
        'recent_offline_purchases':[{'id':p.pk,'purchased_at':p.purchased_at.isoformat(),'store':{'code':p.store_code,'name':p.store_name},'final_amount':str(p.final_amount),'items':item_context(p.context_items)[:50]} for p in offline],
        'recent_online_orders':[{'order_number':o.order_number,'created_at':o.created_at.isoformat(),'status':o.status,'total_amount':str(o.total_amount),'items':item_context(o.context_items)[:50]} for o in online],
        'frequently_purchased_products':list(OfflinePurchaseItem.objects.filter(offline_purchase__customer=customer).values('product_id','product_sap_id').annotate(quantity=Sum('quantity'),last_purchased_at=Max('offline_purchase__purchased_at')).order_by('-quantity','product_sap_id')[:limit]),
        'last_purchase_date':max([p.purchased_at for p in offline]+[o.created_at for o in online],default=None),
        'stores_used':list({p.store_code:p.store_name for p in offline}.items()),
    }

def recent_products(customer,limit=20):
    from products.models import Product
    from stores.models import ProductStock
    from stores.stock_sources import customer_stock_code
    from .smartup_history import product_history
    from core.currency import default_currency
    limit=max(1,min(int(limit),50))
    ranks={row['sap_id']:row['last_purchased_at'] for row in product_history(customer)}
    offline=OfflinePurchaseItem.objects.filter(offline_purchase__customer=customer,product__is_active=True).values('product_sap_id').annotate(last_purchased_at=Max('offline_purchase__purchased_at')).order_by('-last_purchased_at','product_sap_id')[:1000]
    for row in offline:
        code=row['product_sap_id'];day=row['last_purchased_at']
        if code not in ranks or day>ranks[code]:ranks[code]=day
    if not ranks:return []
    stock=customer_stock_code(customer)
    products=Product.objects.filter(sap_id__in=ranks,is_active=True,category__is_active=True,currency=default_currency()).select_related('category').annotate(has_customer_stock=Exists(ProductStock.objects.filter(product_id=OuterRef('pk'),store__store_code=stock,quantity__gt=0)))
    ready={p.sap_id:p for p in products if p.has_customer_stock and p.has_base_price and p.has_image}
    codes=sorted(ready,key=lambda code:(-ranks[code].timestamp(),code))[:limit]
    return [(ready[code],ranks[code]) for code in codes]
