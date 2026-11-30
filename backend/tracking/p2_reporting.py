"""P2 contract 4.0: business sales and independently covered V3 behavior."""
from collections import defaultdict
from dataclasses import replace
from datetime import timedelta
from decimal import Decimal
from django.db.models import Q, Max
from django.utils import timezone
from django.urls import reverse
from customers.models import Customer
from products.models import Product
from .p1_reporting import Dataset, Filters, SEMANTIC, InvalidFilter, percent, change, TAB_NAMES, ReportLimit, METRICS, bounded
from .sales_reporting import Sales, allowed_codes
from .session_reporting import observed_dataset, session_summary, activity
from .admin_integration import normalized_query, daily_chart

COLUMNS={
 'customers':[('name','Mijoz'),('orders','Buyurtmalar'),('amount','Buyurtmalar summasi'),('average_check','O‘rtacha xarid'),('last_order_at','Oxirgi xarid'),('sessions','Sessiyalar'),('views','Ko‘rishlar'),('cart_adds','Savat'),('growth','O‘zgarish %')],
 'products':[('name','Mahsulot'),('id','SAP ID'),('units_sold','Sotilgan dona'),('orders','Buyurtmalar'),('amount','Buyurtmalar summasi'),('views','Ko‘rishlar'),('unique_viewers','Unikal ko‘ruvchi'),('cart_adds','Savat'),('conversion','Konversiya %')],
 'categories':[('name','Kategoriya · joriy tasnif'),('orders','Buyurtmalar'),('units_sold','Sotilgan dona'),('amount','Buyurtmalar summasi'),('share','Ulushi %'),('growth','O‘zgarish %'),('views','Ko‘rishlar'),('cart_adds','Savat'),('unique_viewers','Unikal ko‘ruvchilar'),('transitions','Mahsulotga o‘tishlar'),('conversion','Konversiya %')],
 'branches':[('name','Sotuvchi filial'),('orders','Buyurtmalar'),('amount','Buyurtmalar summasi'),('buyers','Faol xaridorlar'),('average_check','O‘rtacha buyurtma'),('growth','O‘zgarish %'),('sessions','Sessiyalar'),('views','Ko‘rishlar'),('cart_adds','Savat')],
 'funnel':[('step','Bosqich'),('users','Foydalanuvchilar'),('sessions','Sessiyalar'),('next_conversion','Keyingi bosqich %'),('dropped_users','Yo‘qotilgan foydalanuvchilar'),('overall_conversion','Umumiy konversiya %')]
}
LABELS={'non_cancelled_orders':'Buyurtmalar','non_cancelled_amount':'Buyurtmalar summasi','ordering_customers':'Faol xaridorlar','average_order':'O‘rtacha buyurtma','sessions':'Sessiyalar','conversion':'Konversiya %','unique_visitors':'Unikal tashrifchilar','product_views':'Mahsulot ko‘rishlar','cart_adds':'Savatga qo‘shishlar','average_active_seconds':'O‘rtacha faol vaqt · soniya','active_visitors':'Faol tashrifchilar','average_session_seconds':'O‘rtacha sessiya · soniya','sessions_per_user':'Sessiya / foydalanuvchi','returning_visitors':'Qaytgan foydalanuvchilar'}
RANKINGS={'sold':'Eng ko‘p sotilgan','amount':'Buyurtmalar qiymati','views':'Eng ko‘p ko‘rilgan','cart':'Eng ko‘p savatga qo‘shilgan','unsold':'Ko‘rilgan, sotilmagan','low_conversion':'Past konversiya','conversion':'Yuqori konversiya'}
BEHAVIOR_KEYS=('sessions','views','unique_viewers','cart_adds','conversion','transitions','last_activity')
INSIGHT_RULES={'low_conversion':{'min_view_sessions':20,'max_conversion_percent':5},'cart_abandonment':{'min_mature_cart_sessions':5,'min_abandon_percent':80,'maturity_hours':24},'decline':{'min_previous_orders':3,'min_amount_drop_percent':30},'category_growth':{'min_previous_orders':3,'min_growth_percent':20}}


def paginate(rows,page,size):
    count=len(rows);pages=max(1,(count+size-1)//size);page=min(page,pages)
    return {'results':rows[(page-1)*size:page*size],'count':count,'pages':pages,'page':page,'page_size':size}


def behavior_summary(data):
    summary=data.summary()
    visitors={s['customer_id'] for s in data.cohort}|{e['customer_id'] for e in data.events}
    active={e['customer_id'] for e in data.events if e['event_type'] in SEMANTIC and (e['event_type']!='engagement' or e['active_ms']>0)}
    return {'sessions':summary['sessions'],'unique_visitors':data.mask(len(visitors-{None}),'p1_events'),'active_visitors':data.mask(len(active-{None}),'p1_events'),'product_views':summary['product_views'],'cart_adds':summary['cart_adds'],'conversion':summary['conversion'],'average_active_seconds':summary['average_active_seconds']}


def funnel_users(data):
    sets=[{s['customer_id'] for s in data.cohort},set(),set(),set(),set()]
    events=defaultdict(list)
    for e in data.all_events:events[e['miniapp_session_id']].append(e)
    for s in data.cohort:
        index=0;previous=None;received=None
        for event in events[s['id']]:
            if event['occurred_at']>min(s['started_at']+timedelta(hours=24),s['last_seen_at']+timedelta(minutes=30)):break
            if index<3 and event['event_type']==['product_view','add_to_cart','checkout_started'][index] and (index==2 or data.matches(event)):
                index+=1;sets[index].add(s['customer_id']);previous=event['occurred_at'];received=event['created_at']
        if index==3 and any(o['order__created_at']>=max(previous,received) for o in data.qualified_orders(s,include_cancelled=True)):sets[4].add(s['customer_id'])
    ready=data.available('p1_events','p1_sales','p1_checkout');sessions=data.funnel()
    counts=[len(s-{None}) for s in sets]
    labels=['Mini Appga kirish','Mahsulotni ko‘rish','Savatga qo‘shish','Checkout','Buyurtma yaratish']
    return [{'step':label,'users':counts[i] if ready else None,'sessions':sessions[i]['sessions'],'next_conversion':percent(counts[i+1],counts[i]) if ready and i<4 else None,'dropped_users':counts[i]-counts[i+1] if ready and i<4 else (0 if ready else None),'overall_conversion':percent(counts[i],counts[0]) if ready else None} for i,label in enumerate(labels)]


class UnavailableBehavior:
    """An exhausted behavior budget must never hide valid historical sales."""
    def __init__(self,filters,now):
        from .models import AnalyticsCoverage
        self.f=filters;self.now=now;self.end=min(filters.end,now)
        self.coverage=dict(AnalyticsCoverage.objects.values_list('metric','available_from'))
        self.events=[];self.all_events=[];self.cohort=[];self.orders=[];self.allowed=set();self.session_map={}
    def available(self,*keys):return False
    def mask(self,value,*keys):return None
    def summary(self):return dict.fromkeys(METRICS)
    def rows(self,tab,paginate=True):return {'results':[]}
    def funnel(self):return [{'sessions':None} for _ in range(5)]



class Report:
    def __init__(self,request,tab,customer_id=None):
        if tab not in TAB_NAMES:raise InvalidFilter('Noma’lum tab.')
        self.request=request;self.tab=tab;query=normalized_query(request)
        # Ranking is presentation; P1 reader keeps its old supported vocabulary.
        self.ranking=query.get('ranking','sold')
        if self.ranking not in RANKINGS:raise InvalidFilter('Noto‘g‘ri reyting.')
        parsing=query.copy();parsing['ranking']='views'
        self.f=Filters.parse(parsing)
        if customer_id is not None:self.f=replace(self.f,customer=customer_id,page=1)
        self.now=timezone.now();self.channel=query.get('channel','all')
        self.sales=Sales(self.f,self.now,request.user,self.channel)
        self.previous=Sales(self.f.previous(self.now),self.now,request.user,self.channel)
        # Business segment cohorts must constrain all V3 charts and tables equally.
        behavior_filters=replace(self.f,segment='')
        self.behavior_error={}
        try:self.data=observed_dataset(behavior_filters,self.now,access_codes=self.sales.codes)
        except ReportLimit:self.data=UnavailableBehavior(behavior_filters,self.now);self.behavior_error['current']='BEHAVIOR_READ_LIMIT'
        old_filters=replace(self.f.previous(self.now),segment='')
        try:self.old_data=observed_dataset(old_filters,self.now,access_codes=self.sales.codes)
        except ReportLimit:self.old_data=UnavailableBehavior(old_filters,self.now);self.behavior_error['previous']='BEHAVIOR_READ_LIMIT'
        self._segment_behavior(self.data,self.sales)
        self._segment_behavior(self.old_data,self.previous)
        self.cache={};self.old_cache={}

    def _segment_behavior(self,data,sales):
        if self.f.segment:
            allowed=set(bounded(sales.customers.values_list('pk',flat=True),100000,'Mijozlar ro‘yxati'));data.allowed &= allowed
            data.events=[r for r in data.events if r['customer_id'] in allowed]
            data.all_events=[r for r in data.all_events if r['customer_id'] in allowed]
            data.cohort=[r for r in data.cohort if r['customer_id'] in allowed]
            data.orders=[r for r in data.orders if r['order__customer_id'] in allowed]

    def merged(self,tab,old=False):
        cache=self.old_cache if old else self.cache
        if tab in cache:return cache[tab]
        sales=self.previous if old else self.sales;data=self.old_data if old else self.data
        raw=sales.rows(tab);rows={r['id']:r for r in raw}
        behavior=data.rows(tab,paginate=False)['results']
        visible_ids=set(bounded(sales.customers.values_list('pk',flat=True),100000,'Mijozlar ro‘yxati')) if tab=='customers' else set()
        for r in behavior:
            key=r['id']
            if tab=='customers' and key not in visible_ids:continue
            if key not in rows:rows[key]={'id':key,'name':r.get('name') or str(key),'orders':0,'amount':Decimal('0'),'units_sold':0,'units':0,'buyers':0,'average_check':None,'last_order_at':None,'share':Decimal('0')}
            for k in BEHAVIOR_KEYS:rows[key][k]=r.get(k)
            rows[key]['sample']=r.get('sample',0)
        for row in rows.values():
            for k in BEHAVIOR_KEYS:
                if k not in row:row[k]=None if not data.available('p1_events') or k in ('conversion','last_activity') else 0
            row['sample']=row.get('sample',0)
        cache[tab]=list(rows.values());return cache[tab]

    def metrics(self,business,old_business):
        current={**behavior_summary(self.data),**session_summary(self.data),'non_cancelled_orders':business['non_cancelled']['orders'],'non_cancelled_amount':business['non_cancelled']['amount'],'ordering_customers':business['non_cancelled']['buyers'],'average_order':business['non_cancelled']['average_check']}
        previous={**behavior_summary(self.old_data),**session_summary(self.old_data),'non_cancelled_orders':old_business['non_cancelled']['orders'],'non_cancelled_amount':old_business['non_cancelled']['amount'],'ordering_customers':old_business['non_cancelled']['buyers'],'average_order':old_business['non_cancelled']['average_check']}
        result=[]
        for key,label in LABELS.items():
            source='business_orders' if key in ('non_cancelled_orders','non_cancelled_amount','ordering_customers','average_order') else 'behavior_v3'
            reason=None
            if current[key] is None:
                keys=('p1_events','p1_sales') if key=='conversion' else ('p1_events','p1_engagement') if key=='average_active_seconds' else ('p1_events',)
                reason=('NO_TRACKING_HISTORY' if any(k not in self.data.coverage for k in keys) else 'PERIOD_NOT_FULLY_COVERED') if source=='behavior_v3' and not self.data.available(*keys) else 'ZERO_DENOMINATOR'
            if key=='average_active_seconds' and (self.f.product or self.f.category):reason='UNSUPPORTED_SCOPE'
            if source=='behavior_v3' and self.behavior_error.get('current'):reason='BEHAVIOR_READ_LIMIT'
            if source=='behavior_v3' and (getattr(self.data,'partial',False) or getattr(self.old_data,'partial',False)):previous[key]=None
            result.append({'key':key,'label':label,'value':current[key],'previous':previous[key],'change':change(current[key],previous[key]),'source':source,'scope':self.channel if source=='business_orders' else 'miniapp_verified','status_policy':'non_cancelled' if source=='business_orders' else 'v3.0','availability':'available' if current[key] is not None else 'unavailable','unavailable_reason_code':reason,'reason':'Kuzatuv hajmi chegaradan katta' if reason=='BEHAVIOR_READ_LIMIT' else 'Kuzatuv ma’lumoti yo‘q' if reason in ('PERIOD_NOT_FULLY_COVERED','NO_TRACKING_HISTORY') else 'Ma’lumot mavjud emas' if reason else ''})
        return result

    def selected_rows(self,tab):
        rows=[dict(r) for r in self.merged(tab)];previous={r['id']:r for r in self.merged(tab,old=True)}
        for row in rows:row['growth']=change(row['amount'],previous.get(row['id'],{}).get('amount',0))['percent']
        q=self.request.GET.get('q','').strip()
        if len(q)>100:raise InvalidFilter('Qidiruv matni juda uzun.')
        if q:
            if tab=='customers':
                ids=set(self.sales.customers.filter(Q(full_name__icontains=q)|Q(sap_id__icontains=q)).values_list('pk',flat=True));rows=[r for r in rows if r['id'] in ids]
            else:rows=[r for r in rows if q.casefold() in (str(r['id'])+' '+r.get('name','')).casefold()]
        if tab=='products':
            if self.ranking=='unsold':rows=[r for r in rows if r.get('views') is not None and r['sample']>=5 and r['units_sold']==0]
            if self.ranking in ('low_conversion','conversion'):rows=[r for r in rows if r['sample']>=5 and r.get('conversion') is not None]
        default='-amount'
        if tab=='products':default={'sold':'-units_sold','amount':'-amount','views':'-views','cart':'-cart_adds','unsold':'-views','conversion':'-conversion','low_conversion':'conversion'}[self.ranking]
        sort=self.request.GET.get('sort') or default
        if sort.lstrip('-') not in {k for k,label in COLUMNS[tab]}:raise InvalidFilter('Noto‘g‘ri saralash.')
        key=sort.lstrip('-');valid=[r for r in rows if r.get(key) is not None];missing=[r for r in rows if r.get(key) is None]
        valid.sort(key=lambda r:str(r['id']))
        if tab=='customers' and key=='name':
            order={pk:i for i,pk in enumerate(self.sales.customers.filter(pk__in=[r['id'] for r in valid]).order_by('full_name','pk').values_list('pk',flat=True))}
            valid.sort(key=lambda r:order[r['id']],reverse=sort.startswith('-'))
        else:valid.sort(key=lambda r:r[key],reverse=sort.startswith('-'))
        rows=valid+sorted(missing,key=lambda r:str(r['id']))
        result=paginate(rows,self.f.page,self.f.page_size);result['sort']=sort;result['q']=q
        if tab=='customers':
            names=dict(self.sales.customers.filter(pk__in=[r['id'] for r in result['results']]).values_list('pk','full_name'))
            for row in result['results']:row['name']=names.get(row['id'],'Noma’lum mijoz')
        return result

    def insights(self):
        insights=[]
        for tab,kind in [('customers','customer_decline'),('branches','branch_decline'),('categories','category_growth')]:
            current={r['id']:r for r in self.merged(tab)};previous=self.merged(tab,True)
            for old in previous:
                if old['orders']<3:continue
                row=current.get(old['id'],{'id':old['id'],'name':old['name'],'amount':Decimal('0')});growth=change(row['amount'],old['amount'])['percent']
                if growth is not None and (growth>=20 if tab=='categories' else growth<=-30):insights.append({'kind':kind,'tab':tab,'id':row['id'],'name':row['name'],'percent':growth,'sample':old['orders']})
        # Product conclusions are only about attributed completed V3 conversions.
        # Historical all-channel amount never enters a Mini App denominator.
        if self.data.available('p1_events','p1_sales'):
            for row in self.merged('products'):
                if row['sample']>=20 and row.get('conversion') is not None and row['conversion']<5:insights.append({'kind':'low_conversion','tab':'products','id':row['id'],'name':row['name'],'percent':row['conversion'],'sample':row['sample']})
            mature=defaultdict(set);converted=defaultdict(set)
            for e in self.data.events:
                s=self.data.session_map.get(e['miniapp_session_id'])
                if e['event_type']!='add_to_cart' or not s or self.now<s['started_at']+timedelta(hours=24):continue
                mature[e['product_sap_id']].add(s['id'])
                for order in self.data.qualified_orders(s):
                    if order['order__created_at']>=max(e['occurred_at'],e['created_at']) and any(line['sap_id']==e['product_sap_id'] for line in self.data.line_map[order['id']]):converted[e['product_sap_id']].add(s['id'])
            names={r['id']:r['name'] for r in self.merged('products')}
            for sku,ids in mature.items():
                drop=percent(len(ids-converted[sku]),len(ids))
                if len(ids)>=5 and drop>=80:insights.append({'kind':'cart_abandonment','tab':'products','id':sku,'name':names.get(sku,sku),'percent':drop,'sample':len(ids)})
        # Only render a bounded list; resolve personal labels after choosing it.
        insights=sorted(insights,key=lambda r:(r['kind'],-r['sample'],str(r['id'])))
        if self.tab!='overview':insights=[r for r in insights if r['tab']==self.tab][:10]
        else:
            groups=defaultdict(list)
            for row in insights:groups[row['kind']].append(row)
            insights=[row for rows in groups.values() for row in rows[:2]][:10]
        names=dict(self.sales.customers.filter(pk__in=[r['id'] for r in insights if r['tab']=='customers']).values_list('pk','full_name'))
        for row in insights:
            if row['tab']=='customers':row['name']=names.get(row['id'],'Mijoz')
        return insights

    def build(self):
        business=self.sales.summary();old_business=self.previous.summary()
        metrics=self.metrics(business,old_business);customers=self.sales.customer_summary()
        result={'tab':self.tab,'title':TAB_NAMES[self.tab],'rule_version':'4.0','filters':self.f,'date_to':(self.f.end-timedelta(days=1)).date(),'coverage':self.data.coverage,'availability':{k:self.data.available(k) for k in ['p1_events','p1_sales','p1_engagement','p1_checkout']},'period':{'from':self.f.start,'until':self.sales.end},'previous_period':{'from':self.previous.f.start,'until':self.previous.end},'channel':self.channel,'business':business,'behavior':behavior_summary(self.data),'customer_metrics':customers,'metrics':metrics,'primary_metrics':metrics[:6],'secondary_metrics':metrics[6:],'provisional':self.now<self.f.end,'taxonomy':'current','columns':COLUMNS.get(self.tab,[]),'insight_rules':INSIGHT_RULES}
        daily=self.sales.daily();previous=self.previous.daily()
        for i,row in enumerate(daily):row['previous_label']=previous[i]['label'] if i<len(previous) else None;row['previous_orders']=previous[i]['orders'] if i<len(previous) else None;row['previous_amount']=previous[i]['amount'] if i<len(previous) else None
        result['sales_daily']=daily;result['daily_chart']=daily_chart(self.data) if not self.behavior_error.get('current') else None
        result['behavior_error']=self.behavior_error
        result['observed_behavior_period']={'from':getattr(self.data,'observed_from',None),'until':self.data.end,'partial':getattr(self.data,'partial',False)}
        if self.tab=='overview' and not self.behavior_error:
            result['session_activity']=activity(self.data,self.old_data,self.f,self.now)
            from .marketing_reporting import marketing_report
            try:result['marketing']=marketing_report(self.request,self.data,self.f,self.now,self.sales)
            except ReportLimit:result['marketing']={'available':False,'reason':'READ_LIMIT','results':[],'markers':[]}
        result['behavior'].update(session_summary(self.data))
        if self.tab=='funnel':result['rows']=funnel_users(self.data)
        elif self.tab!='overview':result.update(self.selected_rows(self.tab))
        if self.tab in ('overview','customers','products','categories','branches'):
            result['insights']=self.insights()
            panels=[]
            for tab,label in [('products','TOP mahsulotlar'),('branches','TOP filiallar'),('customers','TOP mijozlar')]:
                rows=sorted([r for r in self.merged(tab) if r['orders']>0 and (tab!='products' or r['units_sold']>0)],key=lambda r:(-r['units_sold'] if tab=='products' else -r['amount'],str(r['id'])))[:10]
                if tab=='customers':
                    names=dict(self.sales.customers.filter(pk__in=[r['id'] for r in rows]).values_list('pk','full_name'));rows=[{**r,'name':names.get(r['id'],'Mijoz')} for r in rows]
                panels.append({'tab':tab,'label':label,'rows':rows})
            result['rank_panels']=panels
        detail=self.request.GET.get('detail')
        if self.tab=='customers' and self.f.customer is not None:detail=str(self.f.customer)
        if detail and self.tab not in ('overview','funnel'):
            result['detail']=self.detail(detail)
            if self.tab=='customers':result['customer_detail']=result['detail']['entity'];result['last_order_at']=result['detail'].get('last_order_at')
        return result

    def detail(self,key):
        from django.http import Http404
        tab=self.tab
        entity=next((dict(r) for r in self.merged(tab) if str(r['id'])==key),None)
        if entity is None:raise Http404('Ma’lumot topilmadi.')
        if tab=='customers':
            name=self.sales.customers.filter(pk=entity['id']).values_list('full_name',flat=True).first()
            if name is None:raise Http404
            entity['name']=name
        changes={'customer':int(key)} if tab=='customers' else {'product':key} if tab=='products' else {'branch':key} if tab=='branches' else {'category':int(key)} if key!='__unknown' else {}
        if not changes:raise InvalidFilter('Noma’lum kategoriya tafsiloti mavjud emas.')
        sales=Sales(replace(self.f,**changes),self.now,self.request.user,self.channel)
        result={'entity':entity,'sales_daily':sales.daily(),'products':sorted(sales.rows('products'),key=lambda r:(-r['units_sold'],str(r['id'])))[:10],'branches':sorted(sales.rows('branches'),key=lambda r:(-r['amount'],str(r['id'])))[:10]}
        if tab=='customers':
            try:page=int(self.request.GET.get('history_page',1))
            except ValueError:raise InvalidFilter('Noto‘g‘ri tarix sahifasi.')
            if page<1:raise InvalidFilter('Noto‘g‘ri tarix sahifasi.')
            result['history']=sales.order_history(page=page,q=self.request.GET.get('history_q','')[:100],sort=self.request.GET.get('history_sort','-created_at'))
            result['last_order_at']=sales.historical.aggregate(value=Max('created_at'))['value']
        if tab=='products':
            product=Product.objects.filter(sap_id=key).first();result['image_url']=None
            if product:
                image=getattr(product,'image',None);result['image_url']=image.url if image else getattr(product,'image_url',None)
        return result
