"""New arrivals are publishable only after reaching a selling store.

Store 11 is the receiving warehouse, never evidence of retail availability.
Admin may prepare a stocked draft; customer APIs additionally require activation,
valid dates, a price and an image. No flags or stock records are changed here.
"""
from django.db.models import Q
from django.utils import timezone
from products.models import Product
from stores.models import ProductStock
from stores.stock_sources import customer_stock_code
from .models import NewArrival


def retail_stock_product_ids(store_code=None):
    stocks = ProductStock.objects.filter(quantity__gt=0, store__is_active=True).exclude(store__store_code="11")
    if store_code is not None:
        stocks = stocks.filter(store__store_code=str(store_code))
    return stocks.values("product_id")


def active_arrivals():
    today = timezone.localdate()
    return NewArrival.objects.filter(status=NewArrival.Status.ACTIVE, start_date__lte=today).filter(
        Q(end_date__isnull=True) | Q(end_date__gte=today))


def visible_new_products(customer=None):
    code = customer_stock_code(customer) if customer is not None else None
    if customer is not None and not code:
        return Product.objects.none()
    priced = Q(price_tashkent__gt=0) | Q(price_navoiy__gt=0) | Q(price_viloyat__gt=0)
    imaged = (Q(image__isnull=False) & ~Q(image="")) | (Q(image_url__isnull=False) & ~Q(image_url=""))
    return Product.objects.filter(
        is_active=True, category__is_active=True,
        id__in=active_arrivals().values("product_id"),
    ).filter(id__in=retail_stock_product_ids(code)).filter(priced).filter(imaged)
