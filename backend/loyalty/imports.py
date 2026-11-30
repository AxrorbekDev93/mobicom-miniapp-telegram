import csv,io
from decimal import Decimal,InvalidOperation
from django.core.exceptions import ValidationError
from django.db import transaction
from products.models import Product
from stores.models import Store
from .models import CashbackPolicy
HEADERS=['sap_id','scope','store_code','cashback_percent','active']
def validate_csv(text):
    if len(text)>2_000_000:raise ValidationError('Fayl 2 MB dan oshmasin.')
    reader=csv.DictReader(io.StringIO(text.lstrip('\ufeff')))
    if reader.fieldnames!=HEADERS:raise ValidationError('CSV ustunlari: '+','.join(HEADERS))
    rows=list(reader)
    if any(None in r or any(v is None for v in r.values()) for r in rows):raise ValidationError("CSV qator ustunlari noto‘g‘ri")
    rows=[{k:v.strip() for k,v in r.items()} for r in rows]
    if not 1<=len(rows)<=10000:raise ValidationError('1–10000 qator bo‘lsin.')
    products=dict(Product.objects.filter(sap_id__in=[r['sap_id'] for r in rows]).values_list('sap_id','id'))
    stores=dict(Store.objects.filter(store_code__in=[r['store_code'] for r in rows]).values_list('store_code','id'))
    seen=set();errors=[];clean=[]
    for n,r in enumerate(rows,2):
        try:
            r={k:(v or '').strip() for k,v in r.items() if k is not None}
            pid=products.get(r['sap_id']);sid=stores.get(r['store_code']) if r['store_code'] else None
            if not pid:raise ValueError('Mahsulot topilmadi')
            if r['scope'] not in ['nationwide','store']:raise ValueError('Scope noto‘g‘ri')
            if r['scope']=='store' and not sid:raise ValueError('Do‘kon topilmadi')
            if r['scope']=='nationwide' and r['store_code']:raise ValueError('Respublika uchun store_code bo‘sh bo‘lsin')
            percent=Decimal(r['cashback_percent'])
            if not percent.is_finite() or not 0<=percent<=100 or percent.as_tuple().exponent < -2:raise ValueError('Foiz 0–100, ko‘pi bilan 2 kasr')
            if r['active'].lower() not in ['true','false']:raise ValueError('active: true/false')
            key=(pid,r['scope'],sid)
            if key in seen:raise ValueError('Faylda duplicate siyosat')
            seen.add(key)
            clean.append({'product_id':pid,'scope':r['scope'],'store_id':sid,'percent':percent,'is_active':r['active'].lower()=='true'})
        except (ValueError,KeyError,InvalidOperation) as exc:errors.append(f'{n}-qator: {exc}')
    if errors:raise ValidationError(errors)
    return clean
@transaction.atomic
def import_csv(text):
    rows=validate_csv(text)
    list(Product.objects.select_for_update().filter(pk__in=[r['product_id'] for r in rows]).order_by('pk'))
    for row in rows:
        query=CashbackPolicy.objects.filter(product_id=row['product_id'],scope=row['scope'],store_id=row['store_id']).order_by('-is_active','-pk')
        obj=query.first() or CashbackPolicy()
        for k,v in row.items():setattr(obj,k,v)
        obj.full_clean();obj.save()
    return len(rows)
