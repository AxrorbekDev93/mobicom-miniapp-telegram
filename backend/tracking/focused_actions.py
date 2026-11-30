from core.currency import amount_expr, convert, display, default_currency
"""Evidence-backed action cards and operator drilldowns. No outbound messages."""
from collections import defaultdict
from datetime import timedelta
from decimal import Decimal
from urllib.parse import urlencode
from django.db.models import Count, Max, Sum, Min, Q, Exists, OuterRef
from django.urls import reverse
from django.core.paginator import Paginator
from django.utils import timezone
from products.models import Product
from stores.models import Store,ProductStock
from stores.stock_sources import stock_store_code
from orders.models import Order,OrderItem
from pricing.services import build_price_maps,calculate_final_price
from .models import AnalyticsOrderLink,AnalyticsSaleLine
from .operational_models import CheckoutFailure
from .failure_capture import CODES,PATHS

def inventory_access(focus):
    return focus.request.user.has_perm('stores.view_productstock') and focus.request.user.has_perm('products.view_product')

def failures(focus):
    since=focus.coverage.get('checkout_failures')
    if since is None:return {'available':False,'since':None,'total':None,'customers':None,'groups':[],'recent':[]}
    q=CheckoutFailure.objects.filter(created_at__gte=max(focus.start,since),created_at__lt=focus.now,customer_id__in=focus.customers.values('pk'))
    if focus.codes is not None:q=q.filter(branch_code__in=focus.codes)
    if focus.branch:q=q.filter(branch_code=focus.branch)
    totals=q.aggregate(total=Count('pk'),customers=Count('customer_id',distinct=True))
    groups=list(q.order_by().values('code').annotate(count=Count('pk'),customers=Count('customer_id',distinct=True),last=Max('created_at')).order_by('-count'))
    for row in groups:row['label']=CODES.get(row['code'],'Aniqlanmagan sabab')
    rows=list(q.select_related('customer').order_by('-created_at','-pk')[:30])
    recent=[{'when':r.created_at,'customer_id':r.customer_id,'name':r.customer.full_name if r.customer else 'Mijoz o‘chirilgan','label':CODES.get(r.code,'Aniqlanmagan sabab'),'area':PATHS.get(r.path,'Xarid'),'http':r.http_status} for r in rows]
    return {'available':True,'since':since,**totals,'groups':groups,'recent':recent}

def demand(focus):
    if not inventory_access(focus):return {'allowed':False,'rows':[],'count':None}
    since=max(focus.start,focus.coverage.get('p1_events',focus.now))
    rows=list(focus.events.filter(occurred_at__gte=since,occurred_at__lt=focus.now,event_type__in=['product_view','add_to_cart']).exclude(product_sap_id='').order_by().values('product_sap_id','branch_code').annotate(
        name=Max('product_name'),views=Count('pk',filter=Q(event_type='product_view')),cart=Count('pk',filter=Q(event_type='add_to_cart')),users=Count('customer_id',distinct=True)).filter(Q(views__gte=3)|Q(cart__gte=1)))
    catalog={p['sap_id']:p for p in Product.objects.filter(sap_id__in=[r['product_sap_id'] for r in rows]).values('id','sap_id','name','is_active')}
    stores={s['store_code']:s for s in Store.objects.values('id','store_code','store_name','is_active')}
    codes={stock_store_code(r['branch_code']) for r in rows}|{'11'}
    stocks={(s['product_id'],s['store__store_code']):s for s in ProductStock.objects.filter(product_id__in=[p['id'] for p in catalog.values()],store__store_code__in=codes).values('product_id','store__store_code','quantity','updated_at')}
    result=[]
    for row in rows:
        p=catalog.get(row['product_sap_id']);owner=stores.get(row['branch_code']);physical=stores.get(stock_store_code(row['branch_code']));central=stores.get('11')
        if not p or not p['is_active'] or not owner or not owner['is_active'] or not physical or not physical['is_active']:continue
        local=stocks.get((p['id'],physical['store_code']));tashkent=stocks.get((p['id'],'11'))
        local_qty=max(0,local['quantity']) if local and physical['is_active'] else 0
        remote_qty=max(0,tashkent['quantity']) if tashkent and central and central['is_active'] else 0
        if local_qty>0 and p['is_active']:continue
        times=[s['updated_at'] for s in (local,tashkent) if s]
        row.update(name=p['name'],branch_name=owner['store_name'],local=local_qty,central=remote_qty,
            state='Mahsulot o‘chiq' if not p['is_active'] else 'Toshkentdan bor' if remote_qty else 'Ikkala manbada yo‘q',
            updated=max(times) if times else None)
        result.append(row)
    result.sort(key=lambda r:(-r['cart'],-r['views'],r['product_sap_id'],r['branch_code']))
    page=Paginator(result,30).get_page(focus.request.GET.get('stock_page',1))
    output={'allowed':True,'count':len(result),'rows':list(page),'since':since,'page':page}
    for key,direction in [('prev',-1),('next',1)]:
        n=page.number+direction
        if 1<=n<=page.paginator.num_pages:
            q=focus.request.GET.copy();q['stock_page']=n;q['view']='issues';q.pop('live',None)
            output[key]='?'+q.urlencode()+'#demand'
    return output

def campaign_sales(focus,keys,since):
    """At most one last verified launch per real noncancelled order, within 30m."""
    events=list(focus.events.filter(event_type='miniapp_open',miniapp_session__isnull=False,meta__source='marketing_v1',meta__campaign_key__in=keys,occurred_at__gte=since-timedelta(minutes=30),occurred_at__lt=focus.now).values('id','customer_id','miniapp_session_id','branch_code','occurred_at','created_at','meta').order_by('occurred_at','pk'))
    timelines=defaultdict(list)
    for event in events:timelines[event['miniapp_session_id']].append(event)
    links=AnalyticsOrderLink.objects.filter(schema_version=3,session__isnull=False,session_id__in=timelines,order__created_at__gte=since,order__created_at__lt=focus.now,order__customer_id__in=focus.customers.values('pk')).exclude(order__status='cancelled')
    winners={}
    for link in links.values('pk','session_id','order__customer_id','order__created_at','customer_branch_code'):
        at=link['order__created_at']
        eligible=[e for e in timelines[link['session_id']] if e['customer_id']==link['order__customer_id'] and e['branch_code']==link['customer_branch_code'] and at-timedelta(minutes=30)<=e['occurred_at']<=at and e['created_at']<=at]
        if eligible:winners[link['pk']]=max(eligible,key=lambda e:(e['occurred_at'],e['id']))['meta']['campaign_key']
    lines=AnalyticsSaleLine.objects.filter(link_id__in=winners)
    if focus.codes is not None:lines=lines.filter(branch_code__in=focus.codes)
    if focus.branch:lines=lines.filter(branch_code=focus.branch)
    summary=defaultdict(lambda:{'orders':set(),'amount':Decimal('0')})
    for line in lines.values('link_id').annotate(amount=Sum(amount_expr('amount','link__order__currency'))):
        key=winners[line['link_id']];summary[key]['orders'].add(line['link_id']);summary[key]['amount']+=line['amount']
    return {key:{'orders':len(v['orders']),'amount':v['amount']} for key,v in summary.items()}

def offer_plan(focus,customer_id,interested):
    customer=focus.customers.filter(pk=customer_id).first()
    if customer is None:return []
    products={p.sap_id:p for p in Product.objects.filter(sap_id__in=[r['product_sap_id'] for r in interested],is_active=True)}
    maps=build_price_maps([p.pk for p in products.values()],customer)
    allowed=inventory_access(focus)
    stocks={(r['product_id'],r['store__store_code']):max(r['quantity'],0) for r in ProductStock.objects.filter(product_id__in=[p.pk for p in products.values()],store__store_code__in=[stock_store_code(customer.store_code),'11'],store__is_active=True).values('product_id','store__store_code','quantity')} if allowed else {}
    result=[]
    for row in interested:
        product=products.get(row['product_sap_id'])
        if not product:continue
        price=calculate_final_price(product,customer,price_maps=maps)['final_price']
        if price<=0:continue
        local=stocks.get((product.pk,stock_store_code(customer.store_code)),0);central=stocks.get((product.pk,'11'),0)
        result.append({'name':product.name,'sap':product.sap_id,'views':row['views'],'price':price,
            'availability':'Filialda bor' if local else 'Toshkentdan bor' if central else 'Hozir zaxira yo‘q' if allowed else 'Zaxirani tekshiring',
            'available':bool(local or central) if allowed else None})
    return result

def priorities(focus,issues,stock):
    root=reverse('admin:tracking_miniapp_analytics');q=urlencode({'branch':focus.branch,'days':focus.days})
    result=[]
    if issues.get('total'):
        result.append({'label':'Xarid to‘siqlarini tekshiring','value':str(issues['total'])+' ta rad etilgan urinish','note':'Tizim qaytargan sabablarni ko‘rib chiqing.','href':root+'?view=issues&'+q,'action':'Sabablarni ko‘rish'})
    if stock.get('count'):
        result.append({'label':'Talab bor, filialda zaxira yo‘q','value':str(stock['count'])+' ta mahsulot / filial','note':'Toshkentdan yetkazish yoki zaxirani to‘ldirishni tekshiring.','href':root+'?view=issues&'+q+'#demand','action':'Zaxirani tekshirish'})
    purchased=OrderItem.objects.filter(order__customer_id=OuterRef('customer_id'),product_sap_id=OuterRef('product_sap_id'),order__created_at__gte=OuterRef('occurred_at'),order__created_at__lte=focus.now).exclude(order__status='cancelled')
    interested=focus.events.filter(event_type='add_to_cart',occurred_at__gte=focus.start,occurred_at__lt=focus.now).filter(~Exists(purchased)).values('customer_id').distinct().count()
    if interested:result.append({'label':'Qiziqishi bor mijozlarga e’tibor bering','value':str(interested)+' ta mijoz','note':'Savatga qo‘shgan mahsulotini hali xarid qilmagan.','href':root+'customers/?segment=cart&'+q,'action':'Mijozlarni ko‘rish'})
    if len(result)<3:
        recent=focus.today-timedelta(days=30);previous=recent-timedelta(days=30)
        buyers=Order.objects.filter(customer_id__in=focus.customers.values('pk'),created_at__gte=previous,created_at__lt=focus.today).exclude(status='cancelled').order_by().values('customer_id').annotate(
            old=Sum(amount_expr('total_amount','currency'),filter=Q(created_at__lt=recent)),new=Sum(amount_expr('total_amount','currency'),filter=Q(created_at__gte=recent)),n=Count('pk',filter=Q(created_at__lt=recent)))
        count=sum(r['n']>=2 and (r['old'] or 0)>0 and (r['new'] or 0)<r['old']*Decimal('.7') for r in buyers)
        if count:result.append({'label':'Xaridi kamaygan mijozlarni qaytaring','value':str(count)+' ta mijoz','note':'Tugagan ikki 30 kunlik davr bo‘yicha pasayish.','href':root+'customers/?'+q+'#customer-outlook','action':'Mijozlar tahlili'})
    return result[:3]
