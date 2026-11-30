from core.currency import label
"""Small server-rendered SVG and URL adapters, no external chart dependency."""
from urllib.parse import urlencode
from django.urls import reverse
from django.utils import timezone
from datetime import timedelta
from .p1_reporting import TAB_NAMES
from .p2_reporting import RANKINGS
from .admin_integration import LEGACY
from stores.models import Store
from products.models import Category


def chart(rows,key,label):
    other='previous_'+key
    maximum=max([float(r.get(k) or 0) for r in rows for k in (key,other)]+[1])
    series=[]
    for k,title,color in [(key,'Joriy davr','#dc2626'),(other,'Oldingi teng davr','#94a3b8')]:
        dots=[];segments=[];points=[]
        for i,row in enumerate(rows):
            if row.get(k) is None:
                if points:segments.append(' '.join(points));points=[]
                continue
            x=20+i*860/max(1,len(rows)-1);y=165-float(row[k])*135/maximum
            points.append(f'{x:.2f},{y:.2f}');dots.append({'x':x,'y':y,'value':row[k],'day':row.get('previous_label') if k==other else row['label']})
        if points:segments.append(' '.join(points))
        series.append({'label':title,'color':color,'segments':segments,'dots':dots})
    return {'label':label,'series':series,'rows':rows,'key':key,'first':rows[0]['label'] if rows else '', 'last':rows[-1]['label'] if rows else '', 'maximum':maximum}


def context(request,report):
    root=reverse('admin:tracking_miniapp_analytics');query=request.GET.copy()
    for key in ('page','quick','legacy','detail','history_page','history_q','history_sort','contract'):query.pop(key,None)
    report['root_url']=root
    report['previous_date_to']=report['previous_period']['until']-timedelta(microseconds=1)
    if report['filters'].customer is not None:query['customer']=report['filters'].customer
    # Cross-tab sort/search/ranking are local table controls; global scope survives.
    global_query=query.copy()
    for key in ('q','sort','ranking','marketing_q','marketing_kind','marketing_page','marketing_detail'):global_query.pop(key,None)
    report['tabs']=[{'key':key,'label':label,'url':root+('' if key=='overview' else key+'/')+'?'+global_query.urlencode()} for key,label in TAB_NAMES.items()]
    for item in report['tabs']:
        if item['key']=='banners':item['url']=root+'banners/?'+urlencode({k:v for k,v in global_query.items() if k in ('from','to')})
    report['legacy_links']=[{'label':v[2],'url':root+'?'+global_query.urlencode()+'&legacy='+key} for key,v in LEGACY.items()]
    report['quick_links']=[];today=timezone.localdate()
    for label,first,last in [('Bugun',today,today),('Kecha',today-timedelta(days=1),today-timedelta(days=1)),('7 kun',today-timedelta(days=6),today),('30 kun',today-timedelta(days=29),today),('Shu oy',today.replace(day=1),today)]:
        q=query.copy();q['from']=first.isoformat();q['to']=last.isoformat()
        report['quick_links'].append({'label':label,'url':'?'+q.urlencode()})
    codes=None if request.user.is_superuser else __import__('tracking.sales_reporting',fromlist=['allowed_codes']).allowed_codes(request.user)
    stores=Store.objects.all()
    if codes is not None:stores=stores.filter(store_code__in=codes)
    report['stores']=list(stores.values('store_code','store_name'));report['category_options']=list(Category.objects.values('id','name'))
    report['rankings']=[{'key':k,'label':v} for k,v in RANKINGS.items()];report['ranking']=request.GET.get('ranking','sold')
    compact={'customers':{'name','orders','amount','last_order_at','sessions'},'products':{'name','id','units_sold','amount','views','cart_adds','conversion'},'categories':{'name','orders','units_sold','amount','share','growth','views','cart_adds'},'branches':{'name','orders','amount','buyers','average_check','growth','sessions'}}
    if report['tab'] in compact:
        keep=compact[report['tab']]
        if report['tab']=='categories' and report['availability']['p1_events']:keep={'name','orders','amount','views','cart_adds','unique_viewers','conversion'}
        if not report['availability']['p1_events']:keep=keep-{'views','cart_adds','conversion','sessions'}
        report['columns']=[(k,v) for k,v in report['columns'] if k in keep]
    report['table_headers']=[];report['table_rows']=[]
    for key,label in report['columns']:
        q=query.copy();q['sort']=key if report.get('sort')=='-'+key else '-'+key
        report['table_headers'].append({'label':label,'url':'?'+q.urlencode(),'active':report.get('sort','').lstrip('-')==key})
    def href(tab,key):
        q=global_query.copy()
        if tab=='customers':return root+'customers/'+str(key)+'/?'+q.urlencode()
        q['detail']=key;return root+tab+'/?'+q.urlencode()
    for row in ([] if report['tab']=='banners' else report.get('results',report.get('rows',[]))):
        report['table_rows'].append({'href':href(report['tab'],row['id']) if 'id' in row else None,'cells':[row.get(k) for k,label in report['columns']]})
    report['table_filter_hidden']=[(k,v) for k,v in query.items() if k not in ('q','sort')]
    for panel in report.get('rank_panels',[]):
        maximum=max([r['amount'] for r in panel['rows']]+[1])
        for row in panel['rows']:row['href']=href(panel['tab'],row['id']);row['width']=float(row['amount']/maximum*100)
    for row in report.get('insights',[]):row['href']=href(row['tab'],row['id'])
    report['sales_charts']=[chart(report['sales_daily'],'orders','Kunlik buyurtmalar'),chart(report['sales_daily'],'amount','Kunlik buyurtmalar summasi · '+label())] if 'sales_daily' in report else []
    if report['tab']=='banners':
        report['banner_charts']=[chart(report['banner_trend'],'impressions','Kunlik banner ko‘rishlari'),chart(report['banner_trend'],'clicks','Kunlik banner bosishlari')]
        for graph in report['banner_charts']:graph['value_rows']=[{'label':row['label'],'value':row[graph['key']]} for row in graph['rows']]
    activity=report.get('session_activity')
    if activity:
        daily=chart(activity['daily'],'sessions','Kunlik sessiyalar')
        hourly=chart(activity['hourly'],'sessions','Soatlik sessiyalar · Toshkent')
        daily['session_chart']=True;hourly['session_chart']=True
        marketing=report.get('marketing',{})
        for row in marketing.get('markers',[]):
            q=query.copy();q['marketing_detail']=row['key']
            row['href']='?'+q.urlencode()+'#marketing-detail'
        for graph in (daily,hourly):
            graph['markers']=[]
            for i,row in enumerate(marketing.get('markers',[])):
                if not report['period']['from']<=row['sent_at']<report['period']['until']:continue
                at=row['local_time']
                labels=[r['label'] for r in graph['rows']]
                label=at.strftime('%Y-%m-%d') if graph is daily else at.strftime('%H:00')
                if label in labels:
                    index=labels.index(label)
                    graph['markers'].append({**row,'x':20+index*860/max(1,len(labels)-1),'y':12+(i%3)*16})
        report['session_charts']=[daily,hourly]
        for key,direction in [('marketing_prev',-1),('marketing_next',1)]:
            page=marketing.get('page',1)+direction
            if 1<=page<=marketing.get('pages',1):
                q=query.copy();q['marketing_page']=page;report[key]='?'+q.urlencode()+'#marketing'
        report['marketing_hidden']=[(k,v) for k,v in query.items() if k not in ('marketing_q','marketing_kind','marketing_page','marketing_detail')]
    detail=report.get('detail')
    if detail:
        closing=global_query.copy()
        if report['tab']=='customers':closing.pop('customer',None)
        report['close_detail_url']=root+report['tab']+'/?'+closing.urlencode()
        detail['charts']=[chart(detail['sales_daily'],'amount','Xarid dinamikasi · '+label())]
        for row in detail['products']:row['href']=href('products',row['id'])
        for row in detail['branches']:row['href']=href('branches',row['id'])
        if 'history' in detail:
            history=detail['history'];q=request.GET.copy()
            if history['page']>1:q['history_page']=history['page']-1;detail['history_prev']='?'+q.urlencode()
            if history['page']<history['pages']:q['history_page']=history['page']+1;detail['history_next']='?'+q.urlencode()
            detail['history_headers']=[]
            for key,label in [('order_number','Buyurtma'),('created_at','Sana'),('status','Status'),('total_amount','Summa')]:
                q=request.GET.copy();q.pop('history_page',None);q['history_sort']=key if request.GET.get('history_sort')=='-'+key else '-'+key
                detail['history_headers'].append({'label':label,'url':'?'+q.urlencode()})
    if report.get('page',1)>1:q=query.copy();q['page']=report['page']-1;report['prev_url']='?'+q.urlencode()
    if report.get('page',1)<report.get('pages',1):q=query.copy();q['page']=report['page']+1;report['next_url']='?'+q.urlencode()
    if report['tab']=='banners':
        for row in report['results']:
            q=query.copy();q['detail']=row['id'];row['href']='?'+q.urlencode()
        report['banner_headers']=[]
        for key,label in [('name','Banner'),('placement','Joylashuv'),('impressions','Ko‘rishlar'),('clicks','Bosishlar'),('ctr','CTR %'),('orders','Buyurtmalar'),('amount','Summa')]:
            q=query.copy();q['sort']=key if report['sort']=='-'+key else '-'+key
            report['banner_headers'].append({'label':label,'href':'?'+q.urlencode(),'sortable':key!='placement'})
    return report
