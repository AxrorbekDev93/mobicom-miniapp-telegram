from .load_test_profiles import exclude_load_test_profiles
from core.currency import normalize_decimal
"""Analytics 2.0 reporting: versioned populations, bounded reads, no checkout writes."""
from collections import defaultdict
from dataclasses import dataclass, replace
from datetime import datetime, time, timedelta
from decimal import Decimal
from django.conf import settings
from django.db.models import Min, Q
from django.utils import timezone
from customers.models import Customer
from .models import MiniAppEvent, MiniAppSession, AnalyticsOrderLink, AnalyticsSaleLine, AnalyticsCoverage

SEMANTIC = {'product_view','category_view','add_to_cart','checkout_started','engagement'}
METRICS = ['sessions','unique_customers','active_customers','product_views','cart_adds','orders','amount','average_check','conversion','average_active_seconds']
REQUIRED = dict.fromkeys(METRICS, ('p1_events','p1_sales'))
REQUIRED.update({k:('p1_events',) for k in ['sessions','unique_customers','active_customers','product_views','cart_adds']})
REQUIRED.update({k:('p1_events','p1_sales') for k in ['unique_customers','active_customers']})
REQUIRED['average_active_seconds']=('p1_events','p1_engagement')
REQUIRED.update({k:('p1_sales',) for k in ['orders','amount','average_check']})
TAB_NAMES={'overview':'Umumiy','customers':'Mijozlar','products':'Mahsulotlar','categories':'Kategoriyalar','branches':'Filiallar','funnel':'Savdo voronkasi','banners':'Bannerlar'}
class ReportLimit(Exception): pass
class InvalidFilter(ValueError): pass

def percent(numerator, denominator):
    return round(Decimal(numerator)*100/Decimal(denominator),2) if denominator else None

def change(current, previous):
    if current is None or previous is None: return {'percent':None,'state':'unavailable'}
    if previous==0: return {'percent':Decimal('0') if current==0 else None,'state':'unchanged' if current==0 else 'new'}
    return {'percent':round((Decimal(current)-Decimal(previous))*100/Decimal(previous),2),'state':'comparable'}

@dataclass(frozen=True)
class Filters:
    start: datetime
    end: datetime
    branch: str=''
    category: int|None=None
    product: str=''
    segment: str=''
    customer: int|None=None
    page: int=1
    page_size: int=25
    ranking: str='views'
    @classmethod
    def parse(cls, params):
        today=timezone.localdate()
        try:
            first=datetime.strptime(params.get('from') or (today-timedelta(days=6)).isoformat(),'%Y-%m-%d').date()
            last=datetime.strptime(params.get('to') or today.isoformat(),'%Y-%m-%d').date()
            if first>today or last<first or (last-first).days>91: raise ValueError()
            zone=timezone.get_current_timezone()
            start=datetime.combine(first,time.min,zone); end=datetime.combine(last+timedelta(days=1),time.min,zone)
            category=int(params['category']) if params.get('category') else None
            customer=int(params['customer']) if params.get('customer') else None
            page=int(params.get('page',1)); size=int(params.get('page_size',25))
            if page<1 or not 1<=size<=100 or (category is not None and category<1) or (customer is not None and customer<1): raise ValueError()
        except (ValueError,TypeError,OverflowError): raise InvalidFilter('Sana/ID/sahifa noto‘g‘ri. Maksimal davr 92 kun; sahifa 1–100 qator.')
        branch=params.get('branch',''); product=params.get('product',''); segment=params.get('segment','')
        ranking=params.get('ranking','views')
        if len(branch)>20 or len(product)>100 or segment not in ['', 'new','returning','active','ordered','no_orders'] or ranking not in ['views','cart','sold','unsold','conversion']:
            raise InvalidFilter('Noto‘g‘ri filtr yoki saralash.')
        return cls(start,end,branch,category,product,segment,customer,page,size,ranking)
    def previous(self, now):
        # Same calendar slot and equal elapsed duration for unfinished today.
        duration=self.end-self.start
        elapsed=max(timedelta(),min(now,self.end)-self.start)
        previous_start=self.start-duration
        return replace(self,start=previous_start,end=previous_start+elapsed)


def bounded(query, limit, label):
    rows=list(query[:limit+1])
    if len(rows)>limit: raise ReportLimit(f'{label}: sana oralig‘ini toraytiring; limit {limit}. Hisobot kesib hisoblanmadi.')
    return rows

class Dataset:
    def __init__(self, filters, now=None, access_codes=None):
        self.access_codes=access_codes; self.f=filters; self.now=now or timezone.now(); self.end=min(filters.end,self.now)
        self.coverage=dict(AnalyticsCoverage.objects.values_list('metric','available_from'))
        limit=getattr(settings,'ANALYTICS_P1_MAX_EVENTS',50000)
        order_limit=getattr(settings,'ANALYTICS_P1_MAX_ORDERS',10000)
        session_limit=getattr(settings,'ANALYTICS_P1_MAX_SESSIONS',10000)
        horizon=min(filters.end+timedelta(hours=24),self.now)
        events_q=exclude_load_test_profiles(MiniAppEvent.objects.all()); orders_q=exclude_load_test_profiles(AnalyticsOrderLink.objects.all(), "order__customer"); sessions_q=exclude_load_test_profiles(MiniAppSession.objects.all()); lines_q=exclude_load_test_profiles(AnalyticsSaleLine.objects.all(), "link__order__customer")
        if access_codes is not None:
            events_q=events_q.filter(branch_code__in=access_codes,customer__store_code__in=access_codes)
            orders_q=orders_q.filter(order__customer__store_code__in=access_codes)
            sessions_q=sessions_q.filter(branch_code__in=access_codes,customer__store_code__in=access_codes)
            lines_q=lines_q.filter(branch_code__in=access_codes)
        raw_events=bounded(events_q.filter(schema_version=3,occurred_at__gte=filters.start,occurred_at__lt=horizon).filter(Q(occurred_at__lt=self.end)|Q(miniapp_session__started_at__gte=filters.start,miniapp_session__started_at__lt=self.end)).order_by('occurred_at','pk').values(
            'id','miniapp_session_id','customer_id','event_type','occurred_at','created_at','branch_code','branch_name','product_sap_id','product_name','category_path','category_labels','category_context_id','active_ms'),limit,'Eventlar')
        self.raw_orders=bounded(orders_q.filter(schema_version=3,order__created_at__gte=filters.start,order__created_at__lt=horizon).filter(Q(order__created_at__lt=self.end)|Q(session__started_at__gte=filters.start,session__started_at__lt=self.end)).order_by('order__created_at','pk').values(
            'id','session_id','order_id','customer_branch_code','customer_branch_name','order__customer_id','order__created_at','order__status','order__total_amount','order__currency'),order_limit,'Buyurtmalar')
        event_sessions={e['miniapp_session_id'] for e in raw_events if e['miniapp_session_id']}
        order_sessions={o['session_id'] for o in self.raw_orders if o['session_id']}
        if len(event_sessions|order_sessions)>session_limit:raise ReportLimit('Sessiya limiti: sana oralig‘ini toraytiring; qisman natija chiqarilmadi.')
        self.raw_sessions=bounded(sessions_q.filter(Q(started_at__gte=filters.start,started_at__lt=self.end)|Q(pk__in=event_sessions|order_sessions)).filter(branch_code__isnull=False).order_by('pk').values(
            'id','customer_id','started_at','last_seen_at','branch_code','branch_name'),session_limit,'Sessiyalar')
        self.lines=bounded(lines_q.filter(link_id__in=[o['id'] for o in self.raw_orders]).order_by('pk').values(
            'id','link_id','sap_id','product_name','branch_code','branch_name','stock_source','quantity','amount','link__order__currency','category_path','category_labels'),getattr(settings,'ANALYTICS_P1_MAX_LINES',50000),'Buyurtma qatorlari')
        for row in self.raw_orders:row['order__total_amount']=normalize_decimal(row['order__total_amount'],row['order__currency'])
        for row in self.lines:row['amount']=normalize_decimal(row['amount'],row['link__order__currency'])
        # First-observed history, never joined to today's customer branch.
        customer_ids={e['customer_id'] for e in raw_events}|{o['order__customer_id'] for o in self.raw_orders}|{s['customer_id'] for s in self.raw_sessions}
        self.first=dict(MiniAppEvent.objects.filter(schema_version=3,customer_id__in=customer_ids).order_by().values('customer_id').annotate(first=Min('occurred_at')).values_list('customer_id','first'))
        for row in AnalyticsOrderLink.objects.filter(schema_version=3,order__customer_id__in=customer_ids).order_by().values('order__customer_id').annotate(first=Min('order__created_at')):
            cid=row['order__customer_id']; value=row['first']
            if value and (not self.first.get(cid) or value<self.first[cid]): self.first[cid]=value
        in_period=[e for e in raw_events if e['occurred_at']<self.end]
        period_orders=[o for o in self.raw_orders if o['order__created_at']<self.end]
        # Segment classification is a period-level customer property before entity filters.
        active={e['customer_id'] for e in in_period if e['event_type'] in SEMANTIC and (e['event_type']!='engagement' or e['active_ms']>0)}|{o['order__customer_id'] for o in period_orders}
        ordered={o['order__customer_id'] for o in period_orders}
        self.segment_sets={'new':{c for c in customer_ids if self.first.get(c) and filters.start<=self.first[c]<self.end},
            'returning':{c for c in customer_ids if self.first.get(c) and self.first[c]<filters.start},'active':active,'ordered':ordered,'no_orders':customer_ids-ordered}
        self.segment_sets={k:v-{None} for k,v in self.segment_sets.items()}
        allowed=(self.segment_sets[filters.segment] if filters.segment else customer_ids)
        if filters.customer is not None: allowed=allowed&{filters.customer}
        self.events=[e for e in in_period if e['customer_id'] in allowed and self.matches(e)]
        self.all_events=[e for e in raw_events if e['customer_id'] in allowed]
        self.line_map=defaultdict(list)
        for line in self.lines:
            if self.matches(line,line=True): self.line_map[line['link_id']].append(line)
        has_dimensions=bool(filters.branch or filters.category or filters.product or access_codes is not None)
        self.orders=[o for o in period_orders if o['order__customer_id'] in allowed and (not has_dimensions or self.line_map[o['id']])]
        self.cohort=[s for s in self.raw_sessions if s['customer_id'] in allowed and filters.start<=s['started_at']<self.end and (not filters.branch or s['branch_code']==filters.branch or (filters.branch=='__unknown' and not s['branch_code']))]
        if filters.product or filters.category:
            scoped_sessions={e['miniapp_session_id'] for e in self.events}
            self.cohort=[s for s in self.cohort if s['id'] in scoped_sessions]
        self.allowed=allowed
        self.all_order_by_id={o['id']:o for o in self.raw_orders}
        self.session_map={s['id']:s for s in self.raw_sessions}
        self.orders_by_session=defaultdict(list)
        for order in self.raw_orders:self.orders_by_session[order['session_id']].append(order)
        self.qualified_cache={}
    def matches(self,row,line=False):
        return (not self.f.branch or row['branch_code']==self.f.branch or (self.f.branch=='__unknown' and not row['branch_code'])) and (not self.f.category or self.f.category in row['category_path']) and (not self.f.product or row['sap_id' if line else 'product_sap_id']==self.f.product)
    def available(self,*keys):
        return all(key in self.coverage and self.f.start>=self.coverage[key] for key in keys)
    def mask(self,value,*keys): return value if self.available(*keys) else None
    def qualified_orders(self,session,include_cancelled=False):
        cache_key=(session['id'],include_cancelled)
        if cache_key in self.qualified_cache:return self.qualified_cache[cache_key]
        end=min(session['started_at']+timedelta(hours=24),session['last_seen_at']+timedelta(minutes=30))
        result = [o for o in self.orders_by_session[session['id']] if o['session_id']==session['id'] and o['order__customer_id']==session['customer_id'] and session['started_at']<=o['order__created_at']<=end and (include_cancelled or o['order__status']!='cancelled') and (not (self.f.branch or self.f.category or self.f.product or self.access_codes is not None) or self.line_map[o['id']])]
        self.qualified_cache[cache_key]=result
        return result
    def summary(self):
        ids={s['id'] for s in self.cohort}
        scoped_events=[e for e in self.events if e['miniapp_session_id'] in ids]
        active={e['customer_id'] for e in self.events if e['event_type'] in SEMANTIC and (e['event_type']!='engagement' or e['active_ms']>0)}|{o['order__customer_id'] for o in self.orders}
        amount=sum((self.order_amount(o) for o in self.orders),Decimal('0'))
        raw={'sessions':len(ids),'unique_customers':len(({e['customer_id'] for e in self.events}|{o['order__customer_id'] for o in self.orders})-{None}),'active_customers':len(active-{None}),
             'product_views':sum(e['event_type']=='product_view' for e in self.events),'cart_adds':sum(e['event_type']=='add_to_cart' for e in self.events),
             'orders':len(self.orders),'amount':amount,'average_check':round(amount/len(self.orders),2) if self.orders else Decimal('0'),
             'conversion':percent(sum(bool(self.qualified_orders(s)) for s in self.cohort),len(ids)),
             'average_active_seconds':round(sum(e['active_ms'] for e in scoped_events)/1000/len(ids),2) if ids else None}
        result={key:self.mask(value,*REQUIRED[key]) for key,value in raw.items()}
        if self.f.product or self.f.category:result['average_active_seconds']=None
        return result
    def order_amount(self,order):
        if self.f.branch or self.f.category or self.f.product:
            return sum((line['amount'] for line in self.line_map[order['id']]),Decimal('0'))
        return order['order__total_amount']
    def segments(self):
        visible=({e['customer_id'] for e in self.events}|{o['order__customer_id'] for o in self.orders}|{s['customer_id'] for s in self.cohort})-{None}
        return {key:self.mask(len(values&visible),'p1_events','p1_sales') for key,values in self.segment_sets.items()}
    def funnel(self):
        counts=[len(self.cohort),0,0,0,0]
        by_session=defaultdict(list)
        for e in self.all_events: by_session[e['miniapp_session_id']].append(e)
        for s in self.cohort:
            steps=['product_view','add_to_cart','checkout_started']; index=0; previous=None; received=None
            for e in by_session[s['id']]:
                if e['occurred_at']>min(s['started_at']+timedelta(hours=24),s['last_seen_at']+timedelta(minutes=30)): break
                if index<len(steps) and e['event_type']==steps[index] and (index not in [0,1] or self.matches(e)):
                    index+=1; previous=e['occurred_at']; received=e['created_at']
                    counts[index]+=1
            if index==3 and any(o['order__created_at']>=max(previous,received) for o in self.qualified_orders(s,include_cancelled=True)): counts[4]+=1
        ready=self.available('p1_events','p1_checkout','p1_sales')
        return [{'step':label,'sessions':counts[i] if ready else None,'conversion':percent(counts[i],counts[i-1]) if ready and i else (Decimal('100') if ready and counts[0] else None),
                 'dropped':counts[i]-counts[i+1] if ready and i<4 else (0 if ready else None)} for i,label in enumerate(['Session','Product View','Add to Cart','Checkout Start','Order Created'])]
    def rows(self,tab,paginate=True):
        buckets={}
        def bucket(key,name=''):
            if key not in buckets: buckets[key]={'id':key,'name':name,'sessions':set(),'customers':set(),'active':set(),'views':0,'viewers':set(),'view_sessions':set(),'cart':0,'orders':set(),'amount':Decimal('0'),'units':0,'converted':set(),'branches':set(),'last_activity':None,'transitions':0,'interests':set(),'paths':set()}
            return buckets[key]
        for s in self.cohort:
            key=s['customer_id'] if tab=='customers' else (s['branch_code'] or '__unknown') if tab=='branches' else None
            if key is not None:
                b=bucket(key,s['branch_name'] if tab=='branches' else ''); b['sessions'].add(s['id']); b['customers'].add(s['customer_id']); b['branches'].add(s['branch_name'] or s['branch_code'])
                qualifying=self.qualified_orders(s)
                if tab=='branches':qualifying=[o for o in qualifying if any(line['branch_code']==s['branch_code'] for line in self.line_map[o['id']])]
                if qualifying:b['converted'].add(s['id'])
        events_by_session_product={}
        category_visits={}
        for e in self.events:
            if e['event_type']=='category_view':
                for key in set(e['category_path']):
                    pair=(e['miniapp_session_id'],key); at=max(e['occurred_at'],e['created_at'])
                    category_visits[pair]=min(category_visits.get(pair,at),at)
            if e['event_type']=='product_view':
                pair=(e['miniapp_session_id'],e['product_sap_id']); at=max(e['occurred_at'],e['created_at'])
                events_by_session_product[pair]=min(events_by_session_product.get(pair,at),at)
            keys=([e['customer_id']] if tab=='customers' else [e['branch_code'] or '__unknown'] if tab=='branches' else [e['product_sap_id']] if tab=='products' and e['product_sap_id'] else e['category_path'] if tab=='categories' else [])
            for key in set(keys)-{None,''}:
                name=e['product_name'] if tab=='products' else e['category_labels'].get(str(key),'') if tab=='categories' else e['branch_name'] if tab=='branches' else ''
                b=bucket(key,name or ('Noma’lum filial' if tab=='branches' else ''));
                if tab=='categories':b['paths'].add(' › '.join(e['category_labels'].get(str(c),str(c)) for c in e['category_path'][:e['category_path'].index(key)+1]))
                b['customers'].add(e['customer_id']); b['branches'].add(e['branch_name'] or e['branch_code'])
                if e['event_type'] in SEMANTIC|{'miniapp_open'} and (e['event_type']!='engagement' or e['active_ms']>0):b['last_activity']=max(b['last_activity'] or e['occurred_at'],e['occurred_at'])
                b['interests'].update(e['category_labels'].values())
                if e['event_type']=='product_view' and tab!='categories': b['views']+=1; b['viewers'].add(e['customer_id']); b['view_sessions'].add(e['miniapp_session_id'])
                if e['event_type']=='category_view' and tab=='categories':b['views']+=1;b['viewers'].add(e['customer_id']);b['view_sessions'].add(e['miniapp_session_id'])
                if e['event_type']=='product_view' and e['category_context_id'] and key in e['category_path'][:e['category_path'].index(e['category_context_id'])+1]:b['transitions']+=1
                if e['event_type']=='add_to_cart': b['cart']+=1
                if e['event_type'] in SEMANTIC and (e['event_type']!='engagement' or e['active_ms']):b['active'].add(e['customer_id'])
        for o in self.orders:
            if tab=='customers':
                b=bucket(o['order__customer_id']);b['branches'].add(o['customer_branch_name'] or o['customer_branch_code'] or 'Noma’lum filial');b['orders'].add(o['order_id']);b['amount']+=self.order_amount(o);b['last_activity']=max(b['last_activity'] or o['order__created_at'],o['order__created_at'])
                continue
            for line in self.line_map[o['id']]:
                keys=[line['sap_id']] if tab=='products' else [line['branch_code'] or '__unknown'] if tab=='branches' else line['category_path'] if tab=='categories' else []
                for key in set(keys)-{None,''}:
                    name=line['product_name'] if tab=='products' else line['branch_name'] if tab=='branches' else line['category_labels'].get(str(key),'')
                    b=bucket(key,name or ('Noma’lum filial' if tab=='branches' else ''));
                    if tab=='categories':b['paths'].add(' › '.join(line['category_labels'].get(str(c),str(c)) for c in line['category_path'][:line['category_path'].index(key)+1]))
                    b['orders'].add(o['order_id']);b['amount']+=line['amount'];b['customers'].add(o['order__customer_id'])
                    if o['order__status']=='completed':b['units']+=line['quantity']
        # Completed, viewed-before-order same-SKU conversion. Uses snapshot paths,
        # including horizon orders for session-cohort conversion at a day boundary.
        for o in self.raw_orders:
            if o['order__status']!='completed' or o['order__customer_id'] not in self.allowed:continue
            s=self.session_map.get(o['session_id'])
            if not s or o not in self.qualified_orders(s):continue
            for line in self.line_map[o['id']]:
                viewed=events_by_session_product.get((o['session_id'],line['sap_id']))
                if tab=='products' and viewed is not None and viewed<=o['order__created_at'] and line['sap_id'] in buckets:buckets[line['sap_id']]['converted'].add(o['session_id'])
                if tab=='categories':
                    for key in line['category_path']:
                        if key in buckets and category_visits.get((o['session_id'],key)) is not None and category_visits[(o['session_id'],key)]<=o['order__created_at']:buckets[key]['converted'].add(o['session_id'])
        names={}
        # PII is fetched only after pagination below, never for all event rows.
        result=[]
        for key,b in buckets.items():
            behavior=self.available('p1_events'); sales=self.available('p1_sales')
            denominator=b['view_sessions'] if tab in ['products','categories'] else b['sessions']
            result.append({'id':key,'name':b['name'] or ('Noma’lum filial' if tab=='branches' else ''),'hierarchy':'; '.join(sorted(b['paths'])),'branches':', '.join(sorted(x for x in b['branches'] if x)) or 'Ma’lumot mavjud emas',
                'sessions':len(b['sessions']) if behavior else None,'unique_customers':len(b['customers']-{None}) if behavior and sales else None,'views':b['views'] if behavior else None,
                'unique_viewers':len(b['viewers']-{None}) if behavior else None,'cart_adds':b['cart'] if behavior else None,'orders':len(b['orders']) if sales else None,
                'amount':b['amount'] if sales else None,'units_sold':b['units'] if sales else None,'conversion':percent(len(b['converted']),len(denominator)) if behavior and sales else None,
                'last_activity':b['last_activity'],'transitions':b['transitions'] if behavior else None,'interests':sorted(b['interests']), 'sample':len(denominator)})
        sort_key={'views':'views','cart':'cart_adds','sold':'units_sold','unsold':'views','conversion':'conversion'}[self.f.ranking] if tab=='products' else 'amount'
        if tab=='products' and self.f.ranking=='unsold':result=[r for r in result if r['views'] is not None and r['views']>=5 and r['units_sold']==0]
        if tab=='products' and self.f.ranking=='conversion':result=[r for r in result if r['sample']>=5 and r['conversion'] is not None]
        result.sort(key=lambda r:(-(r[sort_key] or 0),str(r['id'])))
        count=len(result); start=(self.f.page-1)*self.f.page_size; page=result[start:start+self.f.page_size] if paginate else result
        if tab=='customers' and paginate:
            names=dict(Customer.objects.filter(pk__in=[r['id'] for r in page]).values_list('pk','full_name'))
            for row in page:row['name']=names.get(row['id'],'O‘chirilgan mijoz')
        return {'count':count,'page':self.f.page,'page_size':self.f.page_size,'pages':max(1,(count+self.f.page_size-1)//self.f.page_size),'results':page}
