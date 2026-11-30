from .load_test_profiles import exclude_load_test_profiles
from core.currency import amount_expr, convert, display, default_currency, label
"""Focused operator analytics. Aggregate reads; no telemetry or business writes."""
from collections import defaultdict
from datetime import datetime, time, timedelta
from decimal import Decimal
from statistics import median
from django.contrib import admin
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db.models import Count, Sum, Avg, Min, Max, Q, F, Exists, OuterRef, Subquery, Value, IntegerField, DecimalField, DateTimeField
from django.db.models.functions import TruncHour, Coalesce, Cast
from django.db.models.fields.json import KeyTextTransform
from django.http import HttpResponse, HttpResponseBadRequest, Http404, JsonResponse
from django.shortcuts import render
from django.urls import reverse
from django.utils import timezone
from customers.models import Customer
from orders.models import Order, OrderItem
from products.models import Category, HomeHeroBanner, ProductFeedBanner
from stores.models import Store
from .models import MiniAppEvent, MiniAppSession, AnalyticsCoverage
from .sales_reporting import allowed_codes, Sales
from .p1_reporting import Filters, ReportLimit
from .focused_insights import live_activity, usd_rate, usd, cart_values, forecast, category_conversions
from .focused_actions import failures,demand,campaign_sales,offer_plan,priorities

SEMANTIC=('miniapp_open','category_view','collection_view','product_view','add_to_cart','checkout_started','order_created','feed_banner_click')
LABELS={'miniapp_open':'Mini appga kirdi','category_view':'Kategoriya ochdi','collection_view':'To‘plam ochdi','product_view':'Mahsulotni ko‘rdi','add_to_cart':'Savatga qo‘shdi','checkout_started':'Buyurtmani rasmiylashtirishga o‘tdi','order_created':'Buyurtma yaratish xabari','feed_banner_click':'Bannerni bosdi'}

def number(value):
    if value is None:return '—'
    return f'{value:,.0f}'.replace(',',' ')

def money_number(value):
    if value is None:return '—'
    places=2 if default_currency() == 'USD' else 0
    return f'{value:,.{places}f}'.replace(',', ' ')

def duration(seconds):
    if seconds is None:return '—'
    seconds=round(seconds)
    return f'{seconds//60} daq {seconds%60:02} son' if seconds>=60 else f'{seconds} son'

def pct(n,d):return round(n*100/d,1) if d else None

class Focus:
    def __init__(self,request,default_period="today"):
        self.request=request;self.now=timezone.now();self.local=timezone.localtime(self.now)
        self.today=self.local.replace(hour=0,minute=0,second=0,microsecond=0)
        self.coverage=dict(AnalyticsCoverage.objects.values_list('metric','available_from'))
        self.codes=allowed_codes(request.user);self.branch=request.GET.get('branch','')
        if len(self.branch)>20:raise ValueError('Filial noto‘g‘ri.')
        if self.codes is not None and self.branch and self.branch not in self.codes:raise PermissionDenied
        self.customers=exclude_load_test_profiles(Customer.objects.all(), "");self.events=MiniAppEvent.objects.filter(schema_version=3);self.sessions=MiniAppSession.objects.all()
        if self.codes is not None:
            self.customers=self.customers.filter(store_code__in=self.codes)
            self.events=self.events.filter(branch_code__in=self.codes,customer__store_code__in=self.codes)
            self.sessions=self.sessions.filter(branch_code__in=self.codes,customer__store_code__in=self.codes)
        if self.branch:
            self.customers=self.customers.filter(store_code=self.branch)
            self.events=self.events.filter(branch_code=self.branch)
            self.sessions=self.sessions.filter(branch_code=self.branch)
        self.events=self.events.filter(customer_id__in=self.customers.values('pk'))
        trusted=MiniAppEvent.objects.filter(schema_version=3,miniapp_session_id=OuterRef('pk'))
        self.sessions=self.sessions.filter(customer_id__in=self.customers.values('pk')).filter(Exists(trusted))
        self.days=int(request.GET.get('days','30'))
        if self.days not in (7,30,90):raise ValueError('Davr: 7, 30 yoki 90 kun.')
        self.start=self.today-timedelta(days=self.days-1)
        self.period=request.GET.get('period',default_period)
        day=self.today.date()
        if self.period=='today':first=last=day
        elif self.period=='yesterday':first=last=day-timedelta(days=1)
        elif self.period in ('7','30'):
            last=day;first=day-timedelta(days=int(self.period)-1)
        elif self.period=='month':first=day.replace(day=1);last=day
        elif self.period=='last_month':
            last=day.replace(day=1)-timedelta(days=1);first=last.replace(day=1)
        elif self.period=='custom':
            from datetime import date
            first=date.fromisoformat(request.GET.get('date_from',''))
            last=date.fromisoformat(request.GET.get('date_to',''))
        else:raise ValueError('Davr noto‘g‘ri.')
        if first>last or last>day or (last-first).days>365:raise ValueError('Sana oralig‘i noto‘g‘ri.')
        tz=timezone.get_current_timezone()
        self.period_start=timezone.make_aware(datetime.combine(first,time.min),tz)
        self.period_end=min(self.now,timezone.make_aware(datetime.combine(last+timedelta(days=1),time.min),tz))
        self.date_from=first;self.date_to=last
        self.period_today=first==last==day
        self.period_partial=not self.covered(self.period_start)


    def covered(self,at):return bool(self.coverage.get('p1_events') and at>=self.coverage['p1_events'])

    def orders(self,start,end):
        # Reuse seller-line allocation and branch access semantics.
        return Sales(Filters(start,end,branch=self.branch),self.now,self.request.user)

    def cards(self):
        sales=self.orders(self.period_start,self.period_end).summary()['non_cancelled']
        sessions=list(self.sessions.filter(started_at__gte=self.period_start,started_at__lt=self.period_end).values('started_at','last_seen_at','customer_id'))
        ready=bool(self.coverage.get('p1_events') and self.period_end>self.coverage['p1_events'])
        avg=sum(max(0,min(86400,(min(row['last_seen_at'],self.period_end)-row['started_at']).total_seconds())) for row in sessions)/len(sessions) if sessions else None
        session_card={'label':'Sessiyalar / hozir faol' if self.period_today else 'Sessiyalar','value':number(len(sessions)) if ready else '—','note':'Tanlangan davrda boshlangan sessiyalar'}
        if self.period_today:session_card.update(live=live_activity(self),is_live=True,note='Tanlangan davr sessiyalari / oxirgi 60 soniyada faol mijozlar')
        return [{'label':'Buyurtmalar summasi','value':money_number(sales['amount']),'unit':label(),'note':f"{sales['orders']} ta · bekor qilinmagan",'primary':True},
                {'label':'O‘rtacha chek','value':money_number(sales['average_check']),'unit':label(),'note':'Jami summa / buyurtmalar soni'},
                session_card,
                {'label':'Mijozlar','value':number(len({row['customer_id'] for row in sessions if row['customer_id'] is not None})) if ready else '—','note':'Butun davr bo‘yicha takrorsiz tashrifchilar'},
                {'label':'Sessiya davomiyligi','value':duration(avg) if ready else '—','note':'Tanlangan sessiyalarning o‘rtacha davomiyligi'}]

    def hourly(self):
        historical_start=self.today-timedelta(days=30)
        boundary=self.coverage.get('p1_events')
        observed=max(historical_start,timezone.localtime(boundary)) if boundary else self.now
        # Only fully observed historical dates enter the denominator.
        first=observed.replace(hour=0,minute=0,second=0,microsecond=0)
        if first<observed:first+=timedelta(days=1)
        days=max(0,(self.today.date()-first.date()).days)
        session_rows=list(self.sessions.filter(started_at__gte=first,started_at__lt=self.now).annotate(hour=TruncHour('started_at')).values('hour').annotate(n=Count('pk')))
        current=[None]*24;history=[None]*24;acc=[0]*24
        if self.covered(self.today):
            for h in range(self.local.hour+1):current[h]=0
        for row in session_rows:
            at=timezone.localtime(row['hour'])
            if at.date()==self.today.date():current[at.hour]=row['n']
            else:acc[at.hour]+=row['n']
        if days:history=[round(v/days,2) for v in acc]
        # Match the unfinished current-hour interval in the baseline.
        if days:
            partial=self.sessions.filter(started_at__gte=first,started_at__lt=self.today,started_at__hour=self.local.hour)
            partial=partial.filter(Q(started_at__minute__lt=self.local.minute)|Q(started_at__minute=self.local.minute,started_at__second__lte=self.local.second))
            history[self.local.hour]=round(partial.count()/days,2)
        hist=self.orders(historical_start,self.today)
        today=self.orders(self.today,self.now)
        chart={}
        for key,label in [('orders','Buyurtmalar'),('amount','Buyurtmalar summasi')]:
            now_values=[0 if h<=self.local.hour else None for h in range(24)];old_values=[0]*24
            for source,target,denom in [(today,now_values,1),(hist,old_values,30)]:
                qs=source.orders.exclude(status='cancelled').annotate(hour=TruncHour('created_at'))
                if source.scoped:
                    rows=source.grouped(['hour'],source.items.exclude(order__status='cancelled').annotate(hour=TruncHour('order__created_at')))
                else:rows=list(qs.order_by().values('hour').annotate(orders=Count('pk'),amount=Sum(amount_expr('total_amount','currency'))))
                for row in rows:
                    hour=timezone.localtime(row['hour']).hour
                    if source is hist and hour==self.local.hour:continue
                    target[hour]=(target[hour] or 0)+float(row[key])/denom
                if source is hist:
                    partial_orders=source.orders.exclude(status='cancelled').filter(created_at__hour=self.local.hour).filter(Q(created_at__minute__lt=self.local.minute)|Q(created_at__minute=self.local.minute,created_at__second__lte=self.local.second))
                    v=partial_orders.count() if key=='orders' else source.amount(partial_orders,source.items.filter(order_id__in=partial_orders.values('pk')))
                    target[self.local.hour]=float(v)/30
            chart[key]={'label':label,'today':now_values,'baseline':[round(v,2) for v in old_values],'days':30}
        chart['sessions']={'label':'Sessiyalar','today':current,'baseline':history,'days':days}
        # Recommendations use complete hours of fully observed past dates.
        ranked=sorted(range(24),key=lambda h:(-acc[h],h))[:3] if days and any(acc) else []
        peaks=[{'hour':f'{h:02}:00–{(h+1)%24:02}:00','average':round(acc[h]/days,1)} for h in ranked]
        return chart,peaks,days

    def funnel(self):
        cohort=list(self.sessions.filter(started_at__gte=self.period_start,started_at__lt=self.period_end).values('pk','customer_id'))
        ids={s['pk'] for s in cohort};stage=defaultdict(lambda:{'category':None,'views':set(),'level':0})
        # Stream today's small, scoped sequence. No 30-day event materialization.
        rows=self.events.filter(miniapp_session_id__in=ids,occurred_at__gte=self.period_start,occurred_at__lt=self.period_end,event_type__in=['category_view','product_view','add_to_cart']).order_by('occurred_at','pk').values('miniapp_session_id','event_type','product_sap_id','category_path','category_context_id')
        customers=[{s['customer_id'] for s in cohort},set(),set(),set()]
        owners={s['pk']:s['customer_id'] for s in cohort}
        for e in rows.iterator(chunk_size=1000):
            item=stage[e['miniapp_session_id']];cid=owners[e['miniapp_session_id']]
            if e['event_type']=='category_view':item['category']=e['category_path'][-1] if e['category_path'] else None;customers[1].add(cid)
            elif e['event_type']=='product_view' and item['category'] and item['category'] in e['category_path']:
                item['views'].add(e['product_sap_id']);customers[2].add(cid)
            elif e['event_type']=='add_to_cart' and e['product_sap_id'] in item['views']:customers[3].add(cid)
        n=[len(c) for c in customers];labels=['Mini appga kirdi','Kategoriya ochdi','Mahsulotni ko‘rdi','Savatga qo‘shdi']
        ready=self.covered(self.period_start)
        return [{'label':label,'count':number(n[i]) if ready else '—','percent':pct(n[i],n[0]) if ready else None,'next':pct(n[i],n[i-1]) if ready and i else None,'width':max(3,pct(n[i],n[0]) or 0)} for i,label in enumerate(labels)],pct(n[-1],n[0]) if ready else None

    def tracking(self):
        q=self.events.filter(occurred_at__gte=max(self.start,self.coverage.get('p1_events',self.now)),occurred_at__lt=self.now)
        categories=category_conversions(self,q)
        cat=int(self.request.GET['category']) if self.request.GET.get('category') else None
        if cat and not Category.objects.filter(pk=cat).exists():raise ValueError('Kategoriya topilmadi.')
        products=q.filter(event_type='product_view').exclude(product_sap_id='')
        if cat:products=products.filter(category_context_id=cat)
        product_rows=list(products.order_by().values('product_sap_id').annotate(views=Count('pk'),users=Count('customer_id',distinct=True),name=Max('product_name')).order_by('-views')[:20])
        skus=[r['product_sap_id'] for r in product_rows]
        carts=q.filter(event_type='add_to_cart',product_sap_id__in=skus)
        counts=dict(carts.order_by().values('product_sap_id').annotate(n=Count('customer_id',distinct=True)).values_list('product_sap_id','n'))
        for row in product_rows:row['cart']=counts.get(row['product_sap_id'],0)
        return {'categories':categories,'products':product_rows,'selected':cat,'selected_name':Category.objects.filter(pk=cat).values_list('name',flat=True).first() if cat else 'Barcha mahsulotlar','observed_from':self.coverage.get('p1_events')}

    def banners(self):
        q=self.events.filter(occurred_at__gte=self.start,occurred_at__lt=self.now,meta__source='banner_v1',event_type__in=['feed_banner_click','feed_banner_impression'])
        rows=list(q.order_by().values('meta__banner_key').annotate(impressions=Count('pk',filter=Q(event_type='feed_banner_impression')),clicks=Count('pk',filter=Q(event_type='feed_banner_click')),viewers=Count('customer_id',distinct=True,filter=Q(event_type='feed_banner_impression')),clickers=Count('customer_id',distinct=True,filter=Q(event_type='feed_banner_click'))))
        catalog={f'home:{b.pk}':{'name':b.title or f'Banner {b.pk}','place':'Bosh sahifa','image':b.mobile_image.url if b.mobile_image else b.image.url if b.image else ''} for b in HomeHeroBanner.objects.all()}
        catalog.update({f'feed:{b.pk}':{'name':b.name,'place':'Mahsulotlar orasida','image':b.image.url if b.image else ''} for b in ProductFeedBanner.objects.all()})
        for row in rows:
            row.update(catalog.get(row['meta__banner_key'],{'name':row['meta__banner_key'],'place':'Tarixiy banner','image':''}));row['ctr']=pct(row['clicks'],row['impressions'])
        rows.sort(key=lambda r:-r['clickers'])
        return rows

    def audience_population(self):
        # Customer segments refer to real non-cancelled orders and actual observed SKUs.
        orders=Order.objects.filter(created_at__lte=self.now).exclude(status='cancelled')
        if self.codes is not None:orders=orders.filter(customer_id__in=self.customers.values('pk'))
        history=orders.filter(customer_id=OuterRef('pk')).order_by().values('customer_id')
        clients=self.customers.annotate(purchases=Coalesce(Subquery(history.annotate(v=Count('pk')).values('v')[:1]),Value(0)),last_purchase=Subquery(history.annotate(v=Max('created_at')).values('v')[:1]),first_purchase=Subquery(history.annotate(v=Min('created_at')).values('v')[:1]),spent=Coalesce(Subquery(history.annotate(v=Sum(amount_expr('total_amount','currency'))).values('v')[:1]),Value(Decimal('0')),output_field=DecimalField()))
        purchased=OrderItem.objects.filter(order__customer_id=OuterRef('customer_id'),product_sap_id=OuterRef('product_sap_id'),order__created_at__gte=OuterRef('occurred_at'),order__created_at__lte=self.now).exclude(order__status='cancelled')
        open_events=self.events.filter(occurred_at__gte=self.start,occurred_at__lt=self.now,event_type__in=['product_view','add_to_cart']).annotate(purchased=Exists(purchased)).filter(purchased=False)
        views=open_events.filter(event_type='product_view',customer_id=OuterRef('pk'))
        carts=open_events.filter(event_type='add_to_cart',customer_id=OuterRef('pk'))
        clients=clients.annotate(viewed_unbought=Exists(views),cart_unbought=Exists(carts))
        filters={'all':Q(),'inactive':Q(last_purchase__lt=self.now-timedelta(days=90)),'returning':Q(purchases__gte=2),'once':Q(purchases=1),'viewed':Q(viewed_unbought=True),'cart':Q(cart_unbought=True),'never':Q(purchases=0)}
        names={'all':'Barcha mijozlar','inactive':'90 kun xaridsiz','returning':'Qayta xarid qilgan','once':'Bir marta olgan','viewed':'Ko‘rib olmagan','cart':'Savatda qoldirgan','never':'Hali xarid qilmagan'}
        return orders,clients,open_events,filters,names

    def audience(self,customer_id=None):
        orders,clients,open_events,filters,names=self.audience_population()
        segment=self.request.GET.get('segment','all')
        if segment not in filters:raise ValueError('Mijoz segmenti noto‘g‘ri.')
        counts=clients.aggregate(**{key:Count('pk',filter=value) for key,value in filters.items()})
        fx=usd_rate(self.now)
        members=list(clients.values('pk','spent','last_purchase','purchases','viewed_unbought','cart_unbought'))
        baskets=cart_values(self)
        totals={key:{'spent':Decimal('0'),'cart':Decimal('0'),'unknown':0} for key in filters}
        for member in members:
            keys=['all']
            if member['last_purchase'] and member['last_purchase']<self.now-timedelta(days=90):keys.append('inactive')
            if member['purchases']>=2:keys.append('returning')
            if member['purchases']==1:keys.append('once')
            if member['purchases']==0:keys.append('never')
            if member['viewed_unbought']:keys.append('viewed')
            if member['cart_unbought']:keys.append('cart')
            amount=baskets.get(member['pk'],Decimal('0'))
            for key in keys:
                totals[key]['spent']+=member['spent']
                if amount is None:totals[key]['unknown']+=1
                else:totals[key]['cart']+=amount
        query=clients.filter(filters[segment]);search=self.request.GET.get('q','').strip()[:100]
        outlook=forecast(self,query,fx)
        if search:query=query.filter(Q(full_name__icontains=search)|Q(sap_id__icontains=search))
        page=Paginator(query.order_by(F('last_purchase').desc(nulls_last=True),'pk'),20).get_page(self.request.GET.get('page',1))
        items=[]
        for c in page:
            items.append({'id':c.pk,'name':c.full_name,'branch':c.store_name,'last':c.last_purchase,'orders':c.purchases,'spent':number(c.spent),'spent_usd':usd(c.spent,fx),'cart_usd':usd(baskets.get(c.pk,Decimal('0')),fx),'tag':'Savatda qolgan mahsulot bor' if c.cart_unbought else 'Ko‘rgan, olmagan mahsulot bor' if c.viewed_unbought else '90+ kun xaridsiz' if c.last_purchase and c.last_purchase<self.now-timedelta(days=90) else 'Qayta xaridor' if c.purchases>=2 else 'Yangi imkoniyat'})
        detail=None
        if customer_id:
            c=clients.filter(pk=customer_id).first()
            if not c:raise Http404
            purchases=list(orders.filter(customer_id=c.pk).order_by('-created_at').values('order_number','created_at','total_amount','status')[:12])
            dates=[r['created_at'] for r in purchases]
            gaps=[(dates[i]-dates[i+1]).total_seconds()/86400 for i in range(len(dates)-1)]
            timeline=list(self.events.filter(customer_id=c.pk,occurred_at__gte=self.start,occurred_at__lt=self.now,event_type__in=SEMANTIC).order_by('-occurred_at','-pk').values('event_type','occurred_at','product_sap_id','product_name','category_path','category_labels','meta','path')[:100])
            for e in timeline:
                e['label']=LABELS.get(e['event_type'],e['event_type']);e['target']=e['product_name'] or (e['category_labels'].get(str(e['category_path'][-1]),'') if e['category_path'] else '') or e['meta'].get('banner_title','') or e['path']
            interested=list(open_events.filter(customer_id=c.pk,event_type='product_view').order_by().values('product_sap_id').annotate(name=Max('product_name'),views=Count('pk')).order_by('-views')[:6])
            detail={'name':c.full_name,'branch':c.store_name,'purchases':purchases,'timeline':timeline,'interested':interested,'interval':round(median(gaps),1) if len(gaps)>=2 else None}
            detail['offers']=offer_plan(self,c.pk,interested)
        # Resolve actual interests for the visible page only, never message anyone.
        interested_ids=set(open_events.filter(event_type='product_view',customer_id__in=[r['id'] for r in items]).values_list('customer_id',flat=True))
        for row in items:row['can_offer']=row['id'] in interested_ids
        guidance={'all':'Avval “Ko‘rib olmagan” va “Savatda qoldirgan” mijozlarni tekshiring: ularda yaqinda kuzatilgan qiziqish bor.',
                  'inactive':'Mijozning oldingi xaridi va hozirgi qiziqishini tekshirib, unga mos qaytish taklifini tayyorlang. Hammaga bir xil chegirma bermang.',
                  'returning':'Mijozni ochib odatiy xarid oralig‘ini ko‘ring. Taklifni shu ritm va qiziqqan mahsulotlarga moslang.',
                  'once':'Birinchi xariddan keyin qanday mahsulotlarga qarayotganini tekshiring; ikkinchi xarid uchun mos to‘ldiruvchi mahsulotni taklif qilish mumkin.',
                  'viewed':'Mijozni oching: eng ko‘p ko‘rgan, hali olmagan mahsulotlari chiqadi. Mos narx, mavjudlik va aniq mahsulot ma’lumoti bilan taklif tayyorlash mumkin.',
                  'cart':'Avval mahsulot mavjudligi va buyurtma shartlarini tekshiring. Savatda turishi xariddan butunlay voz kechganini bildirmaydi.',
                  'never':'Ilk buyurtmani tushunarli qilishga e’tibor bering: qiziqqan kategoriya, mahsulot narxi va buyurtma berish yo‘li.'}
        return {'segments':[{'key':k,'label':names[k],'count':number(counts[k]),'selected':k==segment,
                             'spent_usd':usd(totals[k]['spent'],fx),'cart_usd':usd(totals[k]['cart'],fx) if not totals[k]['unknown'] else '—','unknown':totals[k]['unknown']} for k in filters],
                'rows':items,'page':page,'segment':segment,'q':search,'detail':detail,'guidance':guidance[segment],'fx':fx,'forecast':outlook}

    def broadcast(self,peaks):
        # Reuse recipient-bound launch attribution with SQL-aggregated ambient sessions.
        # Existing marketing report materializes all 30-day telemetry; here show actual
        # verified launches and linked non-cancelled orders without causal claims.
        if not self.request.user.is_superuser:return {'allowed':False,'rows':[]}
        from notifications.models import BroadcastMessage, BroadcastLog
        since=self.today-timedelta(days=30)
        logs=list(BroadcastLog.objects.filter(sent_at__gte=since).order_by().values('broadcast_id').annotate(sent=Count('telegram_id',distinct=True,filter=Q(status='sent')),first=Min('sent_at'),last=Max('sent_at')))
        ids=[r['broadcast_id'] for r in logs]
        titles=dict(BroadcastMessage.objects.filter(pk__in=ids).values_list('pk','title'))
        buttons=dict(BroadcastMessage.objects.filter(pk__in=ids).values_list('pk','include_webapp_button'))
        attributed=campaign_sales(self,{'broadcast:'+str(i) for i in ids},since)
        launches=self.events.filter(event_type='miniapp_open',meta__source='marketing_v1',occurred_at__gte=since,occurred_at__lt=self.now)
        launches=launches.annotate(recipient_sent=Cast(KeyTextTransform('sent_at','meta'),DateTimeField())).filter(occurred_at__gte=F('recipient_sent'),occurred_at__lte=F('recipient_sent')+timedelta(hours=24))
        clicks=list(launches.order_by().values('meta__campaign_key').annotate(users=Count('customer_id',distinct=True),sessions=Count('miniapp_session_id',distinct=True)))
        bykey={r['meta__campaign_key']:r for r in clicks};rows=[]
        for log in logs:
            key='broadcast:'+str(log['broadcast_id']);c=bykey.get(key,{})
            covered=bool(buttons.get(log['broadcast_id']) and self.coverage.get('p2_marketing') and log['first']>=self.coverage['p2_marketing'])
            sales=attributed.get(key,{'orders':0,'amount':Decimal('0')}) if covered or key in attributed else {'orders':None,'amount':None}
            rows.append({'id':log['broadcast_id'],'name':titles.get(log['broadcast_id'],'Xabar'),'first':log['first'],'last':log['last'],'sent':log['sent'],'users':c.get('users'),'sessions':c.get('sessions'),'rate':pct(c.get('users',0),log['sent']) if c else None,**sales})
        rows.sort(key=lambda r:r['first'],reverse=True)
        eligible=[r for r in rows if r['sent']>=100 and r['users'] is not None and r['last']+timedelta(hours=24)<=self.now and r['last']-r['first']<=timedelta(hours=1)] if not self.branch else []
        best=max(eligible,key=lambda r:r['rate'],default=None)
        page=Paginator(rows,5).get_page(self.request.GET.get('broadcast_page',1))
        return {'allowed':True,'rows':list(page),'page':page,'sample':len(rows),'peaks':peaks,'best':best,'comparable':len(eligible)}

def focused_page(request,tab='overview',customer_id=None):
    try:
        data=Focus(request, default_period="30" if tab == "branches" else "today")
        if request.GET.get('live')=='1':
            response=JsonResponse({'live':live_activity(data),'sessions':data.sessions.filter(started_at__gte=data.today,started_at__lt=data.now).count(),'window_seconds':60,'at':data.local.isoformat()})
            response['Cache-Control']='no-store, private'
            return response
        active='tracking' if tab in ('products','categories') else 'overview' if tab == 'funnel' else tab
        if request.GET.get('view')=='issues':active='issues'
        if active not in ('overview','branches','tracking','customers','banners','issues'):raise ValueError('Bo‘lim topilmadi.')
        root=reverse('admin:tracking_miniapp_analytics')
        context={'active':active,'now':data.local,'today':data.today,'days':data.days,'branch':data.branch,'coverage':data.coverage.get('p1_events'),'coverage_partial':not data.covered(data.start),'start':data.start,'root':root,'title':'Mobicom · Analitika','stores':Store.objects.filter(store_code__in=data.codes).values('store_code','store_name') if data.codes is not None else Store.objects.all().values('store_code','store_name')}
        nav=[('overview','Davr bo‘yicha holat',''),('branches','Do‘konlar','branches/'),('tracking','Mijoz harakatlari','categories/'),('customers','Mijozlar','customers/'),('banners','Bannerlar','banners/'),('issues','Muammolar','')]
        def url(path='',**overrides):
            q=request.GET.copy();q.pop('page',None);q.pop('category',None);q.pop('segment',None);q.pop('q',None);q.pop('detail',None);q.pop('view',None)
            q.pop('store_segment', None);q.pop('store_page', None)
            if active == 'branches' and path == 'branches/':q.setdefault('period', data.period)
            for k,v in overrides.items():q[k]=v
            return root+path+'?'+q.urlencode()
        context.update(period=data.period,period_today=data.period_today,date_from=data.date_from.isoformat(),date_to=data.date_to.isoformat(),period_partial=data.period_partial,period_coverage=data.coverage.get('p1_events'))
        context['tabs']=[{'key':key,'label':label,'href':url(path,view='issues') if key=='issues' else url(path)} for key,label,path in nav]
        if active=='overview':
            chart,peaks,days=data.hourly();funnel,conversion=data.funnel()
            if not data.period_today:context['period_daily']=data.orders(data.period_start,data.period_end).daily()
            broadcast=data.broadcast(peaks)
            if broadcast.get('page'):
                for key,direction in [('prev',-1),('next',1)]:
                    page=broadcast['page'];number_=page.number+direction
                    if 1<=number_<=page.paginator.num_pages:
                        q=request.GET.copy();q['broadcast_page']=number_;q.pop('live',None);broadcast[key]='?'+q.urlencode()+'#broadcast'
            context.update(cards=data.cards(),chart_data=chart,peaks=peaks,history_days=days,funnel=funnel,conversion=conversion,broadcast=broadcast,priorities=priorities(data,failures(data),demand(data)))
        elif active=='branches':
            from .store_reporting import store_report
            context['store_report'] = store_report(data, url)
        elif active=='tracking':
            tracking=data.tracking()
            for row in tracking['categories']:row['href']=url('categories/',category=row['id'])
            context['tracking']=tracking
        elif active=='customers':
            from .customer_export import export_context, export_response
            if request.GET.get('export') is not None:return export_response(request,data)
            context['customer_export']=export_context(request,data)
            cid=customer_id or (int(request.GET['detail']) if request.GET.get('detail') else None)
            audience=data.audience(cid)
            for row in audience['segments']:row['href']=url('customers/',segment=row['key'])
            for row in audience['rows']:row['href']=url('customers/',segment=audience['segment'],detail=row['id'])
            for row in audience['forecast']['people']:row['href']=url('customers/',segment=audience['segment'],detail=row['id'])
            page=audience['page']
            if page.has_previous():audience['prev']=url('customers/',segment=audience['segment'],q=audience['q'],page=page.previous_page_number())
            if page.has_next():audience['next']=url('customers/',segment=audience['segment'],q=audience['q'],page=page.next_page_number())
            context['audience']=audience
        elif active=='issues':
            info=failures(data)
            for row in info['recent']:row['href']=url('customers/',detail=row['customer_id'])
            context.update(issues=info,demand=demand(data))
        else:context['banners']=data.banners()
        return render(request,'admin/tracking/focused.html',{**admin.site.each_context(request),**context})
    except ReportLimit as exc:return HttpResponse(str(exc), status=422)
    except (ValueError,OverflowError):return HttpResponseBadRequest('Filtrni tekshiring: davr, filial yoki ID noto‘g‘ri.')
