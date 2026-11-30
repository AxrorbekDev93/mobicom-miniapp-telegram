from core.currency import amount_expr, convert, display, default_currency
"""Read-only display helpers: live activity, current cart quotes and scenarios."""
import json
import threading
import time as clock
from collections import defaultdict
from datetime import datetime, timedelta
from decimal import Decimal, InvalidOperation
from urllib.request import Request, urlopen
from pathlib import Path
from django.db.models import Count, Sum, Min, Max, Q
from django.utils import timezone
from orders.models import Order
from cart.models import CartItem
from cart.snapshots import cart_snapshot
from cart.services import CartValidationError
from .models import AnalyticsSaleLine
from django.db.models.functions import Greatest

FX_URL='https://cbu.uz/uz/arkhiv-kursov-valyut/json/USD/'
_fx={'until':0,'value':None}
_lock=threading.Lock()

def usd_rate(now=None):
    from core.currency import config
    cfg=config()
    if cfg.base_currency == "USD":
        return {"rate":cfg.display_usd_uzs_rate,"date":cfg.rate_date,"source":"Smartup"}
    now=now or timezone.now()
    if clock.monotonic()<_fx['until']:return _fx['value']
    with _lock:
        if clock.monotonic()<_fx['until']:return _fx['value']
        value=None
        def parse(rows):
            row=next(r for r in rows if r.get('Ccy')=='USD')
            date=datetime.strptime(row['Date'],'%d.%m.%Y').date()
            rate=Decimal(row['Rate'])/Decimal(row['Nominal'])
            if rate.is_finite() and rate>0 and 0<=(timezone.localtime(now).date()-date).days<=7:
                return {'rate':rate,'date':date,'source':FX_URL}
            return None
        try:
            # Verified official snapshot keeps today's display available if the
            # server cannot reach CBU. Its date is always shown, never relabelled.
            value=parse(json.loads(Path(__file__).with_name('focused_usd_rate.json').read_text()))
        except (OSError,ValueError,TypeError,KeyError,StopIteration,InvalidOperation):pass
        try:
            if not value or value['date']!=timezone.localtime(now).date():
                req=Request(FX_URL,headers={'Accept':'application/json','User-Agent':'MobicomAnalytics/1.0'})
                with urlopen(req,timeout=2) as response:rows=json.loads(response.read(16384))
                fetched=parse(rows)
                if fetched:value=fetched
        except (OSError,ValueError,TypeError,KeyError,StopIteration,InvalidOperation):
            old=_fx['value']
            if old and 0<=(timezone.localtime(now).date()-old['date']).days<=7 and (not value or old['date']>value['date']):value=old
        _fx.update(value=value,until=clock.monotonic()+(3600 if value else 120))
        return value

def usd(amount,fx):
    if amount is None or not fx:return '—'
    result=Decimal(amount) if default_currency() == 'USD' else Decimal(amount)/fx['rate']
    return f'{result:,.2f}'.replace(',',' ')+' USD'

def live_activity(focus):
    # A recent foreground event is an approximation, not socket presence.
    q=focus.events.filter(occurred_at__gte=focus.now-timedelta(seconds=60),occurred_at__lte=focus.now,
                          created_at__gte=focus.now-timedelta(seconds=90))
    q=q.exclude(event_type__in=['heartbeat','order_created']).exclude(Q(event_type='engagement',active_ms=0))
    return q.values('customer_id').distinct().count()

def cart_values(focus):
    """Use the same read-only price/discount calculator as the customer's cart.

    Cashback redemption is not assumed. No stock reservations or order mutations.
    Missing prices stay unknown rather than being silently valued at zero.
    """
    groups=defaultdict(list)
    rows=CartItem.objects.filter(cart__customer_id__in=focus.customers.values('pk')).select_related('product','store','cart__customer').order_by('cart__customer_id','pk')
    for item in rows:groups[item.cart.customer_id].append(item)
    values={}
    for cid,items in groups.items():
        try:
            if any(i.store_id is None for i in items):values[cid]=None;continue
            quote=cart_snapshot(items[0].cart.customer,items,use_cashback=False)
            values[cid]=Decimal(quote['total_amount'])
        except (CartValidationError,ValueError,ArithmeticError,AttributeError):values[cid]=None
    return values

def category_conversions(focus,events):
    """Unique category visitors who subsequently ordered that category, same session."""
    groups=events.filter(event_type='category_view').order_by().values('category_path','category_labels','miniapp_session_id','customer_id').annotate(
        first=Min(Greatest('occurred_at','created_at')),views=Count('pk'))
    buckets={};sessions=set()
    for row in groups.iterator(chunk_size=1000):
        path=row['category_path']
        if not path or not row['miniapp_session_id']:continue
        cat=path[-1];b=buckets.setdefault(cat,{'id':cat,'name':row['category_labels'].get(str(cat),str(cat)),'views':0,'visitors':set(),'visits':{},'buyers':set()})
        b['views']+=row['views'];b['visitors'].add(row['customer_id']);key=(row['miniapp_session_id'],row['customer_id'])
        b['visits'][key]=min(b['visits'].get(key,row['first']),row['first']);sessions.add(row['miniapp_session_id'])
    lines=AnalyticsSaleLine.objects.filter(link__schema_version=3,link__session_id__in=sessions,link__order__created_at__gte=focus.start,link__order__created_at__lte=focus.now).exclude(link__order__status='cancelled')
    if focus.codes is not None:lines=lines.filter(branch_code__in=focus.codes)
    if focus.branch:lines=lines.filter(branch_code=focus.branch)
    for line in lines.values('category_path','link__session_id','link__order__customer_id','link__order__created_at','link__session__started_at','link__session__last_seen_at').iterator(chunk_size=1000):
        for cat in line['category_path']:
            b=buckets.get(cat)
            if not b:continue
            key=(line['link__session_id'],line['link__order__customer_id']);entered=b['visits'].get(key);at=line['link__order__created_at']
            if entered and entered<=at<=min(line['link__session__started_at']+timedelta(hours=24),line['link__session__last_seen_at']+timedelta(minutes=30)):
                b['buyers'].add(line['link__order__customer_id'])
    result=[]
    for b in buckets.values():
        n=len(b['visitors']);buyers=len(b['buyers'])
        result.append({'id':b['id'],'name':b['name'],'views':b['views'],'users':n,'buyers':buyers,'conversion':round(buyers*100/n,1) if n else None})
    return sorted(result,key=lambda r:-r['views'])

def decline_data(focus,clients,window=30):
    """Shared completed-period sales and observed-visit decline evidence."""
    if window not in (30,90):raise ValueError("Taqqoslash davri 30 yoki 90 kun bo‘lsin.")
    end=focus.today;recent=end-timedelta(days=window);previous=recent-timedelta(days=window)
    orders=Order.objects.filter(customer_id__in=clients.values('pk'),created_at__gte=previous,created_at__lt=end).exclude(status='cancelled')
    rows=list(orders.order_by().values('customer_id').annotate(
        recent=Sum(amount_expr('total_amount','currency'),filter=Q(created_at__gte=recent)),previous=Sum(amount_expr('total_amount','currency'),filter=Q(created_at__lt=recent)),
        recent_count=Count('pk',filter=Q(created_at__gte=recent)),previous_count=Count('pk',filter=Q(created_at__lt=recent))))
    by_id={r['customer_id']:r for r in rows}
    sales_drop={};current=Decimal('0');old=Decimal('0');gap=Decimal('0')
    for cid,row in by_id.items():
        a=row['previous'] or Decimal('0');b=row['recent'] or Decimal('0');old+=a;current+=b
        if row['previous_count']>=2 and a>0 and b<a*Decimal('.7'):
            sales_drop[cid]=round(float((b-a)/a*100),1);gap+=a-b
    boundary=focus.coverage.get('p1_events')
    complete=max(0,(end-timezone.localtime(boundary)).days) if boundary else 0
    visit_days=min(7,complete//2)
    visits={};visit_drop=set()
    if visit_days>=3:
        visit_start=end-timedelta(days=visit_days*2);middle=end-timedelta(days=visit_days)
        visits={r['customer_id']:r for r in focus.sessions.filter(customer_id__in=clients.values('pk'),started_at__gte=visit_start,started_at__lt=end).order_by().values('customer_id').annotate(previous=Count('pk',filter=Q(started_at__lt=middle)),recent=Count('pk',filter=Q(started_at__gte=middle)))}
        visit_drop={cid for cid,r in visits.items() if r['previous']>=3 and r['recent']<r['previous']*.6}
    return {'end':end,'recent':recent,'previous':previous,'orders':orders,'by_id':by_id,'sales_drop':sales_drop,'current':current,'old':old,'gap':gap,'visit_days':visit_days,'visits':visits,'visit_drop':visit_drop}


def forecast(focus,clients,fx):
    """Transparent rate scenarios, not a trained prediction or causal estimate.

    Compare two completed 30-day periods. Continue the latest rate for 30 days;
    recovery assumes only declining customers return to their earlier rate.
    Observed visit decline is reported separately and does not invent revenue.
    """
    stats=decline_data(focus,clients)
    end=stats['end']
    recent=stats['recent']
    previous=stats['previous']
    orders=stats['orders']
    by_id=stats['by_id']
    sales_drop=stats['sales_drop']
    current=stats['current']
    old=stats['old']
    gap=stats['gap']
    visit_days=stats['visit_days']
    visits=stats['visits']
    visit_drop=stats['visit_drop']
    flagged=set(sales_drop)|visit_drop
    selected=sorted(flagged,key=lambda cid:(-float((by_id.get(cid,{}).get('previous') or 0)-(by_id.get(cid,{}).get('recent') or 0)),cid))[:8]
    names=dict(clients.filter(pk__in=selected).values_list('pk','full_name'));people=[]
    for cid in selected:
        r=by_id.get(cid,{});v=visits.get(cid,{})
        people.append({'id':cid,'name':names.get(cid,'Mijoz'),'sales_change':sales_drop.get(cid),'visit_drop':cid in visit_drop,
                       'visits_before':v.get('previous',0) if visit_days>=3 else None,'visits_now':v.get('recent',0) if visit_days>=3 else None,
                       'before_usd':usd(r.get('previous') or 0,fx),'now_usd':usd(r.get('recent') or 0,fx)})
    # Weekly history aligned to today, then four projected weeks.
    actual=[Decimal('0')]*8
    for row in orders.filter(created_at__gte=end-timedelta(days=56)).order_by().values('created_at','total_amount','currency').iterator():
        index=min(7,int((row['created_at']-(end-timedelta(days=56))).total_seconds()//604800))
        if index>=0:actual[index]+=convert(row['total_amount'],row['currency'])
    sample=orders.count();sale_days=orders.datetimes('created_at','day').count()
    ready=sample>=10 and sale_days>=7
    labels=[(end-timedelta(days=56)+timedelta(days=7*i)).strftime('%d.%m') for i in range(12)]
    chart={'labels':labels,'actual':[float(v) for v in actual]+[None]*4,
           'continuation':[None]*7+[float(actual[-1])]+([float(current/30*7)]*4 if ready else [None]*4),
           'recovery':[None]*7+[float(actual[-1])]+([float((current+gap)/30*7)]*4 if ready else [None]*4),'ready':ready,'split':7.5}
    return {'ready':ready,'sample':sample,'sales_days':sale_days,'flagged':len(flagged),'sales_drop':len(sales_drop),'visit_drop':len(visit_drop),
            'visit_days':visit_days if visit_days>=3 else None,'people':people,'chart':chart,
            'current_usd':usd(current,fx),'previous_usd':usd(old,fx),'continuation_usd':usd(current,fx) if ready else '—',
            'recovery_usd':usd(current+gap,fx) if ready else '—','difference_usd':usd(gap,fx),
            'period_start':previous,'recent_start':recent,'period_end':end,'future_end':end+timedelta(days=30)}
