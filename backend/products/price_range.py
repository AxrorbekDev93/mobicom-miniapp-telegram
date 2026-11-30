"""Optional inclusive bounds on the customer's canonical displayed price."""
import re
from decimal import Decimal
from pricing.services import build_price_maps, calculate_final_price

def parse_price_range(params):
    def bound(key):
        raw=params.get(key)
        if raw in (None,''):return None
        value=str(raw).strip().replace(',','.')
        if len(value)>32 or not re.fullmatch(r'(?:[0-9]+(?:\.[0-9]{1,6})?|\.[0-9]{1,6})',value):
            raise ValueError('Narxni 0 yoki musbat son sifatida kiriting. Ko‘pi bilan 6 ta kasr raqami mumkin.')
        number=Decimal(value)
        if number>Decimal('999999999999.999999'):
            raise ValueError('Kiritilgan narx juda katta.')
        return number
    low,high=bound('min_price'),bound('max_price')
    if low is not None and high is not None and low>high:
        raise ValueError('Eng kam narx eng yuqori narxdan katta bo‘lmasin.')
    return low,high

def filter_price_range(products,customer,low,high):
    if low is None and high is None:return products
    maps=build_price_maps([product.pk for product in products],customer)
    result=[]
    for product in products:
        price=calculate_final_price(product,customer,price_maps=maps)['final_price']
        if (low is None or price>=low) and (high is None or price<=high):
            result.append(product)
    return result
