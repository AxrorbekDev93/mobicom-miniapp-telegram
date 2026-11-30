from stores.stock_sources import customer_stock_code
"""Opt-in assistant search; legacy catalog calls keep their existing contract."""
import re
from decimal import Decimal, InvalidOperation
from django.db.models import Q
from rest_framework.exceptions import ValidationError
from .serializers import ProductSerializer

ALIASES = {
 'headphones': ['quloqchin', 'naushnik', 'наушник', 'airpods', 'earbuds', 'headphone'],
 'powerbank': ['powerbank', 'power bank', 'poverbank', 'pauerbank', 'пауэрбанк', 'повербанк'],
 'case': ['chexol', 'chehol', 'gilof', 'чехол', 'case'],
 'glass': ['shisha', 'стекло', 'glass', 'zashita'],
 'charger': ['zaryadka', 'quvvatlagich', 'заряд', 'adapter'],
 'cable': ['kabel', 'cable', 'кабель', 'usb'],
 'holder': ['holder', 'ushlagich', 'держатель'],
}

FEATURE_PATTERNS = {
 'type_c': re.compile(r'\b(?:type[ -]?c|usb[ -]?c)\b', re.I),
 'anc': re.compile(r'\banc\b|active noise cancell?ation', re.I),
}

def has_feature(text, feature):
 text = str(text or '').lower().replace('–', '-').replace('—', '-').replace('‘', '').replace('’', '').replace("'", '')
 if feature == 'anc' and re.search(r'(?:no|without|без)\s+anc|anc\s*(?:yoq|mavjud emas|siz)', text):
  return False
 return bool(FEATURE_PATTERNS[feature].search(text))

def search(products, customer, request, collapse):
 params = request.GET
 features = params.get('features', '')
 if len(features)>40: raise ValidationError({'features':'Invalid features.'})
 features = set(filter(None, features.split(',')))
 if not features.issubset(FEATURE_PATTERNS): raise ValidationError({'features':'Unsupported feature.'})
 kind = params.get('product_type')
 if kind not in ALIASES:
  raise ValidationError({'product_type': 'Unsupported product type.'})
 def budget(key):
  value = params.get(key)
  if value in (None, ''): return None
  try:
   number = Decimal(value)
   if not number.is_finite() or number < 0: raise ValueError()
   return number
  except (InvalidOperation, ValueError):
   raise ValidationError({key: 'Expected a non-negative finite price.'})
 low, high = budget('min_price'), budget('max_price')
 if low is not None and high is not None and low > high:
  raise ValidationError({'max_price': 'Must be >= min_price.'})
 model = params.get('model', '').strip().lower()
 if model and not re.fullmatch(r'iphone 1[0-9](?: pro max| pro| plus| mini)?', model):
  raise ValidationError({'model': 'Unsupported model.'})
 ordering = params.get('ordering', 'balanced')
 if ordering not in ('balanced', 'price_asc', 'cheaper', 'expensive'):
  raise ValidationError({'ordering': 'Unsupported ordering.'})
 reference = budget('reference_price')
 if ordering in ('cheaper', 'expensive') and reference is None:
  raise ValidationError({'reference_price': 'Required for relative search.'})
 brand = params.get('brand', '').lower().strip()
 if brand and not re.fullmatch(r'[a-z0-9-]{1,40}', brand):
  raise ValidationError({'brand':'Invalid brand.'})
 excluded = params.get('exclude_sap_ids','').split(',')
 if len(excluded)>3 or any(len(s)>100 for s in excluded):
  raise ValidationError({'exclude_sap_ids':'At most three SAP IDs.'})
 predicate = Q()
 for alias in ALIASES[kind]: predicate |= Q(name__icontains=alias)
 products = products.filter(predicate).order_by('sap_id')
 # Filter actual customer-store stock before grouping; no warehouse fallback.
 products = products.filter(store_stocks__store__store_code=customer_stock_code(customer), store_stocks__store__is_active=True, store_stocks__quantity__gt=0).distinct()
 candidates = []
 for product in products:
  if product.sap_id in excluded: continue
  if any(not has_feature(product.name+' '+product.description, f) for f in features): continue
  if brand and not re.search(r'\b'+re.escape(brand)+r'\b',product.name.lower()): continue
  if not product.has_base_price or not product.has_image: continue
  if model:
   match = re.search(r'(?:iphone|айфон|ip)\s*(1[0-9])(?:\s*(pro\s*max|pro|plus|mini))?\b', product.name.lower())
   actual = ('iphone '+match[1]+(' '+re.sub(r'\s+', '', match[2]) if match[2] else '')) if match else ''
   if actual.replace(' ', '') != model.replace(' ', ''): continue
  row = ProductSerializer(product, context={'customer':customer, 'request':request}).data
  price = Decimal(str(row['pricing']['final_price']))
  if price <= 0 or not row['can_order_local'] or row['local_stock'] <= 0: continue
  if low is not None and price < low or high is not None and price > high: continue
  if ordering == 'cheaper' and price >= reference or ordering == 'expensive' and price <= reference: continue
  candidates.append((price, product, row))
 candidates.sort(key=lambda item: (item[0], item[1].sap_id))
 selected = {p.pk for p in collapse([p for _,p,_ in candidates])}
 rows = [row for _,p,row in candidates if p.pk in selected]
 return {'assistant_search_version':3, 'page':1, 'page_size':3, 'total':len(rows), 'items':rank_rows(rows, ordering)}


def rank_rows(rows, ordering='balanced'):
 """Price diversity, not a claim about product quality; deterministic tie-breaks."""
 rows = sorted(rows, key=lambda r:(Decimal(str(r['pricing']['final_price'])),r['sap_id']))
 if ordering == 'cheaper':
  return sorted(rows,key=lambda r:(-Decimal(str(r['pricing']['final_price'])),r['sap_id']))[:3]
 if ordering != 'balanced' or len(rows)<=3: return rows[:3]
 low = Decimal(str(rows[0]['pricing']['final_price']))
 high = Decimal(str(rows[-1]['pricing']['final_price']))
 if low == high: return rows[:3]
 bands = [[],[],[]]
 for row in rows:
  price = Decimal(str(row['pricing']['final_price']))
  bands[min(2,int((price-low)*3/(high-low)))].append(row)
 picked = [band[len(band)//2] for band in bands if band]
 for row in sorted(rows,key=lambda r:(abs(Decimal(str(r['pricing']['final_price']))-(low+high)/2),r['sap_id'])):
  if len(picked)>=3: break
  if row not in picked: picked.append(row)
 return sorted(picked,key=lambda r:(Decimal(str(r['pricing']['final_price'])),r['sap_id']))
