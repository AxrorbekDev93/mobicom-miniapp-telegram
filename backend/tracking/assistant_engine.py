"""Grounded catalogue assistant. Prices/stock/promotion rules remain authoritative."""
import re,unicodedata
from decimal import Decimal
from django.utils import timezone
from products.models import Product,Category
from products.serializers import ProductSerializer
from stores.models import ProductStock
from stores.stock_sources import customer_stock_code
from pricing.services import build_price_maps,calculate_final_price
from core.currency import default_currency
from .assistant_models import AssistantFAQ

ALIASES={
 'headphones':['quloqchin','naushnik','наушник','headphone','earphone','earbud','airpods'],
 'speaker':['kalonka','kolonka','колонк','speaker','subwoofer'],
 'powerbank':['powerbank','power bank','poverbank','paverbank','pauerbank','пауэрбанк','повербанк'],
 'case':['chexol','chehol','чехол','gilof','g‘ilof','case'],
 'glass':['shisha','стекло','glass','zashita','broneplyonka'],
 'charger':['zaryadka','zaryadchik','заряд','quvvatlagich','quvatlagich','adapteri'],
 'adapter':['adapter','адаптер'], 'cable':['kabel','кабель','cable','shnur','шнур'],
 'holder':['holder','ushlagich','держатель'], 'watch':['smart watch','smartwatch','aqlli soat','smart soat','смарт час','baby smart'],
 'tablet':['planshet','планшет','tablet'], 'flash':['fleshka','flashka','флеш','micro sd','sandisk'],
 'mouse':['mouse','mishka','sichqoncha','мыш'], 'keyboard':['keyboard','klaviatura','клавиатур'],
 'microphone':['mikrofon','микрофон','microphone'], 'router':['router','modem','роутер','wi-fi'],
 'camera':['kamera','camera','камер'], 'tripod':['tripod','shtativ','штатив','selfie'],
 'hub':['hub','хаб'], 'lamp':['lampa','lamp','chiroq','svetilnik','ламп'],
 'bag':['sumka','сумк','bag'], 'battery':['batareyka','батарей','battery'],
 'tv':['tv box','tv stick','тв бокс'], 'glasses':['ochki','очки','glasses'],
 'massager':['massager','massaj','массаж'], 'otg':['otg'], 'cardreader':['card reader','cardreader','кардридер'],
}
STOP=set('menga menga kerak bormi bor bolsin bolgan uchun bilan top topib ber bering korsat korsating mahsulot mahsulotlar iltimos tavsiya qil qiling narxi narxda narx atrofida gacha dan dollar usd arzon eng shu shunga menga qanday qaysi yaxshi model tur turi variant variantlar kerakmi не мне есть нужно покажи для the a for please show find som ming sotib olmoqchiman'.split())
def norm(text):
 text=unicodedata.normalize('NFKC',str(text or '')).lower().replace('ё','е')
 return re.sub(r'\s+',' ',re.sub(r"[‘’ʻʼ']",'',text)).strip()
def money(v):return f'{v:.2f} USD'
def parse(text,previous=None):
 t=norm(text);old=previous or {};intent={}
 if re.search(r'(^|[\s:])-\s*\d',t):intent['invalid_price']=True
 quantity=re.search(r'\b(\d+)\s*(?:ta|dona|шт)\b',t)
 if quantity:intent['quantity']=int(quantity[1])
 kinds=[k for k,aliases in ALIASES.items() if any(norm(a) in t for a in aliases)]
 if 'case' in kinds and 'headphones' in kinds and 'airpods' in t:kinds=['case']
 if kinds:intent['kind']=kinds[0]
 sku=re.search(r'(?<![a-z0-9])[a-z]{2,3}\d{4}[a-z]?(?![a-z0-9])',t)
 if sku:intent['sku']=sku[0].upper()
 relative=bool(re.search(r'arzonroq|qimmatroq|дешевле|дороже|oxshash|boshqa|yana|shunga',t))
 if relative:
  for key in ['kind','model','brand','tokens','category_id','features','min_price','max_price']:
   if key not in intent and key in old:intent[key]=old[key]
  intent['relative']='expensive' if re.search(r'qimmatroq|дороже',t) else 'cheaper' if re.search(r'arzonroq|дешевле',t) else 'similar'
  intent['exclude']=old.get('last_skus',[])[:6]
  intent['reference']=old.get('reference')
 # Every price must have a currency/scale, a range separator, or explicit price cue.
 price_text=t.replace(sku[0],' ') if sku else t
 matches=list(re.finditer(r'(\d+(?:[.,]\d+)?)\s*(ming|тыс\.?|k\b|usd|dollar|доллар|\$|som|сум)',price_text))
 if '$' in t and not matches:matches=list(re.finditer(r'\$\s*(\d+(?:[.,]\d+)?)',price_text))
 values=[]
 for m in matches:
  n=Decimal(m[1].replace(',','.'));unit=m[2] if m.lastindex and m.lastindex>=2 else 'usd'
  if unit in ['ming','тыс.','тыс','k']:intent['needs_currency']=True;continue
  if unit in ['som','сум']:intent['needs_currency']=True;continue
  values.append(n)
 if True:
  ran=re.search(r'(\d+(?:[.,]\d+)?)\s*[-–—]\s*(\d+(?:[.,]\d+)?)',price_text)
  if ran and not re.search(r'iphone|samsung|redmi|galaxy',price_text[:ran.start()]):values=[Decimal(ran[1].replace(',','.')),Decimal(ran[2].replace(',','.'))]
 if not values and re.search(r'narx|gacha|atrofida|byudjet|budget|arzon',t):
  m=re.search(r'(?<![a-z0-9])\d+(?:[.,]\d+)?(?![a-z0-9])',price_text)
  if m and not re.search(r'iphone|samsung|redmi|galaxy',price_text[:m.start()]):values=[Decimal(m[0].replace(',','.'))]
 if values:
  intent.pop('min_price',None);intent.pop('max_price',None)
  if len(values)>1:intent.update(min_price=str(values[0]),max_price=str(values[1]))
  elif re.search(r'atrofida|около|around',t):intent.update(min_price=str(values[0]*Decimal('.8')),max_price=str(values[0]*Decimal('1.2')))
  elif re.search(r'kamida|dan yuqori|dan boshlab|от\s',t):intent['min_price']=str(values[0])
  else:intent['max_price']=str(values[0])
 model=re.search(r'(?:iphone|ayfon|айфон|\bip)\s*(\d{1,2})(?:\s*(pro\s*max|pro|plus|mini|air))?',t)
 if model:intent['model']='iphone '+model[1]+(' '+re.sub(r'\s+',' ',model[2]) if model[2] else '')
 else:
  model=re.search(r'\b(?:samsung|galaxy|redmi|poco|xiaomi)\s+([a-z]?\d{1,3}[a-z]?(?:\s*(?:pro|plus|ultra|5g|4g))?)\b',t)
  if model:intent['model']=model[0].replace('galaxy ','').strip()
 brands=['baseus','hoco','borofone','lenyes','anker','remax','joyroom','inkax','sandisk','ozct','samsung','apple','xiaomi']
 for b in brands:
  if re.search(r'\b'+b+r'\b',t):intent['brand']=b;break
 features=[]
 for key,pattern in [('type_c',r'type[ -]?c|usb[ -]?c'),('anc',r'\banc\b'),('wireless',r'simsiz|bluetooth|беспровод'),('wired',r'(?<!sim)simli|проводные'),('magsafe',r'magsafe')]:
  if re.search(pattern,t):features.append(key)
 if features:intent['features']=features
 specs=re.findall(r'\b\d+\s*(?:gb|tb|mah|watt|w|дюйм)\b',t)
 intent['specs']=[re.sub(r'\s+','',s) for s in specs]
 intent['sale']=bool(re.search(r'aksiya|chegirma|скидк|акци|outlet|11[.]11',t))
 intent['sort']='price_desc' if re.search(r'eng qimmat|самый дорог',t) else 'price_asc'
 # Preserve useful literal tokens (all catalogue categories and model names supported).
 clean=price_text
 if quantity:clean=clean.replace(quantity[0],' ')
 for m in reversed(matches):clean=clean[:m.start()]+' '+clean[m.end():]
 if model:clean=clean.replace(model[0],' ')
 for aliases in ALIASES.values():
  for alias in aliases:clean=clean.replace(norm(alias),' ')
 clean=re.sub(r'aksiyadagi|aksiyalar|chegirmadagi|chegirmalar|tavsiya|salom|assalomu alaykum', ' ', clean)
 for word in ['eng arzon','arzonroq','qimmatroq','boshqa','shunga','oxshash','aksiya','chegirma','outlet','11.11']+brands:clean=clean.replace(word,' ')
 clean=re.sub(r'\b\d+(?:[.,]\d+)?\s*[-–—]\s*\d*(?:[.,]\d+)?', ' ', clean)
 clean=re.sub(r'simsiz|bluetooth|беспроводные|simli|type[ -]?c|usb[ -]?c|magsafe|\banc\b', ' ', clean)
 tokens=[w for w in re.findall(r'[a-zа-я0-9-]+',clean) if w not in STOP and len(w)>1 and not w.isdigit()]
 if tokens and not relative:intent['tokens']=tokens[:8]
 return intent

def render_promotions(customer):
 from customers.first_purchases import progress_for
 from products.home_promotion_models import HomePromotionSettings,HomePromotion
 out=[];p=progress_for(customer)
 if p['is_active']:out.append(f"Birinchi uchta xarid chegirmasi: {p['percent']}%, hozir {p['available_count']} ta imkoniyat mavjud. Yakuniy hisob savatda tekshiriladi.")
 if HomePromotionSettings.objects.filter(pk=1,enabled=True).exists():
  for c in HomePromotion.objects.filter(settings_id=1,is_active=True,kind='campaign'):
   phase=c.phase(timezone.now())
   if phase=='upcoming':out.append(c.title+' — '+timezone.localtime(c.starts_at).strftime('%d.%m %H:%M')+' da boshlanadi (Toshkent). Hali boshlanmagan.')
   elif phase=='active':out.append(c.title+' — '+timezone.localtime(c.ends_at).strftime('%d.%m %H:%M')+' gacha davom etadi (Toshkent). '+c.description[:500])
 return out

def answer(customer,text,request,previous=None):
 from products.views import _collapse_color_variant_groups
 from new_arrivals.availability import visible_new_products
 t=norm(text);intent=parse(text,previous)
 if intent.get('invalid_price'):return 'Narx manfiy bo‘lishi mumkin emas. Masalan, 5–15 USD deb yozing.',[],intent
 if intent.get('needs_currency'):return 'Katalog narxlari USDda. Byudjetni dollar bilan yozing: masalan, 5–15 USD. So‘mni taxminiy kurs bilan almashtirib tavsiya bermayman.',[],intent
 if Decimal(intent.get('min_price','0'))>Decimal(intent.get('max_price','999999999')):return 'Narx oralig‘ini kichikdan kattaga yozing: masalan, 5–15 USD.',[],intent
 if len(text)>500:raise ValueError('QUERY_TOO_LONG')
 for faq in AssistantFAQ.objects.filter(active=True):
  if any(norm(k) and norm(k) in t for k in faq.keywords.split(',')):return faq.answer,[],intent
 if re.search(r'keshbek|cashback|кешбэк',t) and not intent.get('kind'):
  return 'Keshbek miqdori mahsulot kartasida ko‘rsatiladi. Uni savatda to‘lovga qo‘llash imkoniyati amaldagi hisob va qoidalarga bog‘liq. Qaysi mahsulot uchun keshbekni ko‘rmoqchisiz?',[],intent
 if re.search(r'kafolat|garanti|гарант|qaytarish|возврат',t) and not intent.get('kind'):
  return 'Kafolat muddati va qaytarish shartlari mahsulot kartasida beriladi. Barcha mahsulotlarga bir xil muddat va’da qilmayman. Mahsulot nomi yoki SAP kodini yozing.',[],intent
 if re.search(r'yetkaz|dostavka|достав|tolov|оплат|qarzdor|долг|buyurtmam',t) and not intent.get('kind'):
  return 'Yetkazish, to‘lov yoki buyurtma holatini filial menejeri bilan aniqlashtiring. Men katalogdagi mavjud mahsulotlar, narx va aksiyalarni tekshira olaman; yetkazish muddati yoki to‘lov shartini taxmin qilmayman.',[],intent
 if re.fullmatch(r'(salom|assalomu alaykum|привет|hello|rahmat)[!?. ]*',t):return 'Salom! Mahsulot turi, modeli yoki narx oralig‘ini yozing. Masalan: «iPhone 15 Pro Max chexol», «10 USDgacha quloqchin», «aksiyadagi mahsulotlar». Keyin «arzonroq» yoki «shunga o‘xshash» deb so‘rashingiz mumkin.',[],{}
 if not (intent.get('kind') or intent.get('sku') or intent.get('model') or intent.get('tokens') or intent.get('sale') or intent.get('brand') or intent.get('relative')):
  return 'Qaysi mahsulot kerak? Masalan: kalonka, smart soat, planshet, chexol yoki quloqchin. Byudjet va modelni ham yozishingiz mumkin.',[],intent
 if intent.get('relative') and not intent.get('reference'):return 'Avval mahsulot qidirib ko‘ring. Keyin uning narxiga yaqin, arzonroq yoki qimmatroq variantlarni topaman.',[],intent
 code=customer_stock_code(customer)
 if not code:return 'Filialingizning ombori aniqlanmadi. Menejer bilan bog‘laning.',[],intent
 stock=dict(ProductStock.objects.filter(store__store_code=code,store__is_active=True,quantity__gt=0).values_list('product_id','quantity'))
 qs=Product.objects.filter(pk__in=stock,is_active=True,category__is_active=True,currency=default_currency()).select_related('category')
 if intent.get('sku'):qs=qs.filter(sap_id__iexact=intent['sku'])
 pool=list(qs);maps=build_price_maps([p.pk for p in pool],customer);newids=set(visible_new_products(customer).values_list('pk',flat=True)) if re.search(r'yangi|yangilik|новин',t) else None
 matches=[]
 for p in pool:
  if not p.has_image or p.sap_id in intent.get('exclude',[]) or stock.get(p.pk,0)<intent.get('quantity',1):continue
  name=norm(p.name);full=name+' '+norm(p.category.name);desc=norm(p.description)
  if intent.get('kind') and not any(norm(a) in full for a in ALIASES[intent['kind']]):continue
  if intent.get('kind')=='headphones' and re.search(r'chexol|chehol|case|gilof|чехол',full):continue
  if newids is not None and p.pk not in newids:continue
  if intent.get('model'):
   model=intent['model']
   if model.startswith('iphone'):
    found=re.search(r'(?:iphone|айфон|\bip)\s*(\d{1,2})(?:\s*(pro\s*max|pro|plus|mini|air))?',name)
    actual='iphone '+found[1]+(' '+re.sub(r'\s+',' ',found[2]) if found[2] else '') if found else ''
    if actual!=model:continue
   elif re.sub(r'\s+','',model) not in re.sub(r'\s+','',name):continue
  if intent.get('brand') and intent['brand'] not in name:continue
  if not intent.get('sku') and any(token not in full and token not in desc for token in intent.get('tokens',[]) if token not in ['yangi','yangilik','новинки']):continue
  if any(spec not in re.sub(r'\s+','',name+' '+desc) for spec in intent.get('specs',[])):continue
  features=[] if intent.get('sku') else intent.get('features',[])
  if 'anc' in features and (not re.search(r'\banc\b',name+' '+desc) or re.search(r'(no|without|без)\s+anc',name+' '+desc)):continue
  if 'type_c' in features and not re.search(r'type[ -]?c|usb[ -]?c',name+' '+desc):continue
  if 'magsafe' in features and 'magsafe' not in name:continue
  if 'wireless' in features and not re.search(r'bluetooth|wireless|simsiz|airpods|tws',name+' '+desc):continue
  if 'wired' in features and not re.search(r'simli|wired|3[.]5|aux',name+' '+norm(p.category.name)+' '+desc):continue
  price=calculate_final_price(p,customer,price_maps=maps);v=price['final_price']
  if v<=0:continue
  if intent.get('sale') and not(v<price['base_price'] or price['discount_percent']>0):continue
  if v<Decimal(intent.get('min_price','0')) or v>Decimal(intent.get('max_price','999999999')):continue
  ref=Decimal(str(intent.get('reference') or 0))
  if intent.get('relative')=='cheaper' and v>=ref:continue
  if intent.get('relative')=='expensive' and v<=ref:continue
  if intent.get('relative')=='similar' and not ref*Decimal('.8')<=v<=ref*Decimal('1.2'):continue
  matches.append((p,v))
 if intent.get('relative') in ['cheaper','expensive','similar']:matches.sort(key=lambda pv:(abs(pv[1]-Decimal(str(intent['reference']))),pv[0].sap_id))
 else:matches.sort(key=lambda pv:(-pv[1] if intent['sort']=='price_desc' else pv[1],pv[0].sap_id))
 collapsed=_collapse_color_variant_groups([p for p,v in matches]);selected=collapsed[:6]
 rows=list(ProductSerializer(selected,many=True,context={'customer':customer,'request':request}).data)
 # Reuse canonical serializer; never recommend a stale/non-orderable SKU.
 rows=[row for row in rows if row['can_order_local'] and row['local_stock']>0 and Decimal(row['final_price'])>0]
 intent['last_skus']=[r['sap_id'] for r in rows]
 if rows:intent['reference']=str(rows[len(rows)//2]['final_price'])
 text_out=f"Filialingizda mavjud {len(rows)} ta variant. Narxlar USDda va sizning filialingiz uchun hisoblangan."
 if intent.get('sale'):text_out='Amaldagi mahsulot chegirmalari bo‘yicha mavjud variantlar. '+text_out
 if not rows:text_out='Shu shartlarga mos, filialingizda mavjud mahsulot topilmadi. Byudjet, model yoki mahsulot turini o‘zgartirib ko‘ring. Aniq modelni boshqa model bilan yashirin almashtirmayman.'
 promotions=render_promotions(customer) if intent.get('sale') else []
 if promotions:text_out+='\n\n'+'\n'.join(promotions)
 if rows and intent.get('sku'):
  detail=rows[0]
  description=str(detail.get('description') or '').strip()
  if description:text_out+='\n\nKatalogdagi ma’lumot: '+description[:1200]
  warranty=detail.get('warranty') or {}
  if warranty.get('period'):text_out+='\nKafolat: '+warranty['period']
  if intent.get('features'):text_out+='\nTexnik xususiyat faqat yuqoridagi katalog tavsifida tasdiqlangan bo‘lsa mavjud deb hisoblanadi; tavsifda yo‘q xususiyatni va’da qilmayman.'
 if rows:text_out+='\n\n«Arzonroq», «qimmatroq» yoki «shunga o‘xshash» deb davom ettiring. Qo‘shimcha chegirmalar bo‘lsa, yakuniy hisob savatda ko‘rsatiladi.'
 return text_out,rows,intent
