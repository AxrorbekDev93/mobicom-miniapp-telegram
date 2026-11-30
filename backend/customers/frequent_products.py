"""A virtual personal category, backed by the customer's verified history."""
from django.db.models import Exists, OuterRef
from .smartup_history import product_history

def frequent_products(customer):
    from core.currency import default_currency
    from products.models import Product
    from stores.models import ProductStock
    from stores.stock_sources import customer_stock_code
    history=product_history(customer)
    if not history:return []
    rank={row['sap_id']:row for row in history}
    products=Product.objects.filter(
        sap_id__in=rank,is_active=True,category__is_active=True,currency=default_currency(),
    ).select_related('category').annotate(has_customer_stock=Exists(ProductStock.objects.filter(
        product_id=OuterRef('pk'),store__store_code=customer_stock_code(customer),store__is_active=True,quantity__gt=0,
    )))
    ready=[product for product in products if product.has_customer_stock and product.has_base_price and product.has_image]
    ready.sort(key=lambda product:(-rank[product.sap_id]['net_quantity'],-rank[product.sap_id]['last_purchased_at'].timestamp(),product.sap_id))
    return [(product,rank[product.sap_id]) for product in ready]
