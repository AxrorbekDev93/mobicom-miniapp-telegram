"""Complete pre-write business evidence. Never reduce an order to available stock."""
from decimal import Decimal
from .protocol import exact_product
from .payload import number
from .errors import InvalidPayloadError,ValidationIssue
from .catalog_pricing import catalog_price

CANCEL_CODES=frozenset(('price_mismatch','zero_stock','insufficient_stock'))
MANUAL_CODES=frozenset(('customer_mapping_missing','customer_room_missing','store_customer_mismatch'))

def validate_items(items,products):
    used={};lines=[]
    for item in items:
        product=exact_product(products,item.product_sap_id)
        qty=number(item.quantity);available=number(product['quant']);price=number(product['price']);base=catalog_price(item)
        if qty<=0 or available<0 or price<0 or base<0:raise InvalidPayloadError()
        key=str(product['product_id']);remaining=max(Decimal(0),available-used.get(key,Decimal(0)))
        used[key]=used.get(key,Decimal(0))+qty
        errors=[]
        if base!=price:errors.append('price_mismatch')
        if remaining<qty:errors.append('zero_stock' if remaining==0 else 'insufficient_stock')
        lines.append({'code':item.product_sap_id,'source_order_item_id':str(item.source_order_item_id),
            'mini_app_price':str(base),'smartup_price':str(price),'requested_qty':str(qty),'available':str(remaining),'sent_qty':'0','shortage_qty':str(max(Decimal(0),qty-remaining)),'errors':errors})
    errors={e for line in lines for e in line['errors']}
    if errors:
        code=next(c for c in ('price_mismatch','zero_stock','insufficient_stock') if c in errors)
        raise ValidationIssue(code,{'business_validation_version':1,'price_match':'price_mismatch' not in errors,'stock_ok':not errors.intersection({'zero_stock','insufficient_stock'}),'lines':lines})


def format_number(value):
    result=format(number(value),',f')
    if '.' in result:result=result.rstrip('0').rstrip('.')
    return result.replace(',',' ')


def customer_message(order_number,report):
    head='Buyurtmangiz bekor qilindi.\nBuyurtma: '+str(order_number)+'\n\n'
    chunks=[]
    for line in report['lines']:
        if not line['errors']:continue
        sku=str(line['code'])[:120];parts=[]
        if 'price_mismatch' in line['errors']:
            parts.append(f"{sku} mahsulotining narxi o‘zgargan: {format_number(line['mini_app_price'])} → {format_number(line['smartup_price'])} so‘m")
        if 'zero_stock' in line['errors']:parts.append(f'{sku} mahsuloti hozirda qolmagan.')
        elif 'insufficient_stock' in line['errors']:
            parts.append(f"{sku}: Buyurtma: {format_number(line['requested_qty'])} dona; mavjud: {format_number(line['available'])} dona.")
        chunks.append('\n'.join(parts))
    tail='\n\nIltimos, mahsulotlarni yangilab, mavjud narx va miqdorda qayta buyurtma bering.'
    # Telegram counts UTF-16 units. Preserve full lines and complete evidence in DB.
    units=lambda text:len(text.encode('utf-16-le'))//2
    text=head;included=0
    for chunk in chunks:
        if units(text+chunk+tail)+120>3900:break
        text+=chunk+'\n';included+=1
    if included<len(chunks):text+=f"Yana {len(chunks)-included} ta mahsulot bo‘yicha farq bor. Tafsilot uchun administratorga murojaat qiling."
    return text+tail
