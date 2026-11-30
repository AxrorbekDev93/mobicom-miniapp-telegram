"""Best-effort local observations. Never reads bodies, sends alerts or alters responses."""
import logging
from django.db import transaction,connections
from customers.models import Customer
from .operational_models import CheckoutFailure

logger=logging.getLogger(__name__)
PATHS={'/api/orders/create/':'Checkout','/api/cart/add/':'Savatga qo‘shish','/api/cart/add-batch/':'Savatga qo‘shish','/api/cart/update/':'Savatni yangilash'}
CODES={
    'INSUFFICIENT_STOCK':'Zaxira yetishmagan','SOURCE_UNAVAILABLE':'Filial yoki zaxira manbasi mavjud emas',
    'PRODUCT_UNAVAILABLE':'Mahsulot mavjud emas','CART_PRICE_CHANGED':'Narx yoki savat shartlari o‘zgargan',
    'PRICE_CONFIRMATION_REQUIRED':'Narxni qayta tasdiqlash kerak','INVALID_PRICE':'Narx yaroqsiz',
    'CREATE_ORDER_ERROR':'Buyurtma yaratishda xato','EMPTY_CART':'Savat bo‘sh',
    'ORDER_LIMIT_EXCEEDED':'Buyurtma chegarasi oshgan','IDEMPOTENCY_CONFLICT':'Takroriy tasdiqlash ma’lumoti farq qilgan',
    'INVALID_CASHBACK_REQUEST':'Cashback so‘rovi noto‘g‘ri','INVALID_QUANTITY':'Miqdor noto‘g‘ri',
    'INVALID_SOURCE':'Manba noto‘g‘ri','SERVER_ERROR':'Server xatosi',
    'CHECKOUT_REJECTED':'Rad etilgan urinish · sabab aniqlanmagan',
}

def record_failure(request,response,using='default'):
    path=(request.path_info or '').rstrip('/')+'/'
    if request.method!='POST' or path not in PATHS or not getattr(request,'telegram_id',None):return False
    body=getattr(response,'data',None)
    if not isinstance(body,dict):
        if response.status_code<500:return False
        body={}
    if response.status_code<400 and not body.get('stock_issue'):return False
    # No untrusted detail strings, SKUs, queries, tokens, phone numbers or bodies.
    code=body.get('error') or body.get('code') or body.get('detail')
    if response.status_code>=500:code='SERVER_ERROR'
    if not isinstance(code,str) or code not in CODES:code='CHECKOUT_REJECTED'
    if connections[using].in_atomic_block:return False
    with transaction.atomic(using=using):
        if connections[using].vendor=='postgresql':
            with connections[using].cursor() as cursor:
                cursor.execute("SET LOCAL lock_timeout='100ms'")
                cursor.execute("SET LOCAL statement_timeout='250ms'")
        customer=Customer.objects.using(using).filter(telegram_id=request.telegram_id,is_active=True).values('pk','store_code').first()
        if customer is None:return False
        CheckoutFailure.objects.using(using).create(customer_id=customer['pk'],branch_code=customer['store_code'],path=path,code=code,http_status=response.status_code)
    return True

class CheckoutFailureMiddleware:
    def __init__(self,get_response):self.get_response=get_response
    def __call__(self,request):
        response=self.get_response(request)
        try:record_failure(request,response)
        except Exception:logger.warning('Shopping failure observation unavailable')
        return response
