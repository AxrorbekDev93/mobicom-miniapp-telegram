"""Presentation adapters for the existing admin section; no database writes."""
from datetime import datetime, time, timedelta
from django.http import HttpResponseRedirect
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils import timezone
from .p1_reporting import TAB_NAMES

LEGACY = {'summary': ('analytics_view','miniapp_analytics_content.html','Tarixiy umumiy hisobot'),
          'sessions': ('sessions_report_view','miniapp_report_content.html','Sessiyalar'),
          'customers': ('active_customers_report_view','miniapp_report_content.html','Faol mijozlar'),
          'cart': ('cart_products_report_view','miniapp_report_content.html','Savat mahsulotlari'),
          'viewed': ('viewed_products_report_view','miniapp_report_content.html','Ko‘rilgan mahsulotlar')}

def normalized_query(request):
    query=request.GET.copy()
    quick=query.pop('quick',[])
    if quick and quick[-1] in ('today','yesterday','7d','30d','month'):
        today=timezone.localdate()
        if quick[-1]=='yesterday':
            query['from']=(today-timedelta(days=1)).isoformat();query['to']=query['from'];return query
        days={'today':1,'7d':7,'30d':30,'month':today.day}[quick[-1]]
        query['from']=(today-timedelta(days=days-1)).isoformat();query['to']=today.isoformat()
    return query

def legacy_redirect(request, mode=None, tab='overview'):
    # Old bookmarks remain valid, but there is only one navigation destination.
    from .p1_views import authorize
    authorize(request)
    query=request.GET.copy()
    if mode in LEGACY:query['legacy']=mode
    root=reverse('admin:tracking_miniapp_analytics')
    if tab in TAB_NAMES and tab!='overview':root+=tab+'/'
    return HttpResponseRedirect(root+('?' +query.urlencode() if query else ''))

def legacy_content(request, mode, model_admin):
    method,template,_=LEGACY[mode]
    from copy import copy
    from .p1_reporting import Filters
    request=copy(request);request.GET=normalized_query(request)
    filters=Filters.parse(request.GET)
    request.GET.setdefault('from',filters.start.date().isoformat())
    request.GET.setdefault('to',(filters.end-timedelta(days=1)).date().isoformat())
    if mode=='summary' and not request.GET.get('diagnostic_schema'):request.GET['diagnostic_schema']='1'
    context=getattr(model_admin,method)(request,embedded=True)
    if not isinstance(context,dict):return context
    if mode=='summary':
        import json
        raw=context['diagnostic_chart'] if context['diagnostic_schema']=='1' else json.loads(context['chart_data_json'])
        rows=[{'label':day,**{key:raw[key][i] for key in ['sessions','views','cart','orders']}} for i,day in enumerate(raw['labels'])]
        context['daily_chart']=chart_from_rows(rows)
    context['legacy_mode']=mode
    page=context.get('legacy_page')
    if page:
        query=request.GET.copy();query['legacy']=mode
        if page.has_previous():query['page']=page.previous_page_number();context['legacy_prev']='?'+query.urlencode()
        if page.has_next():query['page']=page.next_page_number();context['legacy_next']='?'+query.urlencode()
    return render_to_string('admin/tracking/'+template,context,request=request)

def daily_chart(data):
    """Use the same bounded, filtered dataset; missing daily coverage stays null."""
    day=timezone.localtime(data.f.start).date();rows=[]
    last=timezone.localtime(data.end-timedelta(microseconds=1)).date()
    counts={}
    while day<=last:
        start=datetime.combine(day,time.min,timezone.get_current_timezone())
        counts[day]={'label':day.isoformat(),'sessions':0,'views':0,'cart':0,'orders':0,'start':start}
        day+=timedelta(days=1)
    for session in data.cohort:
        row=counts.get(timezone.localtime(session['started_at']).date())
        if row is not None:row['sessions']+=1
    for event in data.events:
        row=counts.get(timezone.localtime(event['occurred_at']).date())
        if row is not None:
            if event['event_type']=='product_view':row['views']+=1
            elif event['event_type']=='add_to_cart':row['cart']+=1
    for order in data.orders:
        row=counts.get(timezone.localtime(order['order__created_at']).date())
        if row is not None:row['orders']+=1
    for row in counts.values():
        for key,coverage in [('sessions','p1_events'),('views','p1_events'),('cart','p1_events'),('orders','p1_sales')]:
            if coverage not in data.coverage or row['start']<data.coverage[coverage]:row[key]=None
        del row['start'];rows.append(row)
    return chart_from_rows(rows)

def chart_from_rows(rows):
    series=[];maximum=max([row[key] for row in rows for key in ['sessions','views','cart','orders'] if row[key] is not None]+[1])
    for key,label,color in [('sessions','Sessiyalar','#2563eb'),('views','Ko‘rishlar','#7c3aed'),('cart','Savat','#15803d'),('orders','Buyurtmalar','#dc2626')]:
        segments=[];points=[];dots=[]
        for index,row in enumerate(rows):
            if row[key] is None:
                if points:segments.append(' '.join(points));points=[]
                continue
            x=35+index*830/max(len(rows)-1,1);y=180-150*row[key]/maximum
            points.append(f'{x:.2f},{y:.2f}')
            dots.append({'x':f'{x:.2f}','y':f'{y:.2f}','value':row[key],'day':row['label']})
        if points:segments.append(' '.join(points))
        series.append({'key':key,'label':label,'color':color,'segments':segments,'dots':dots})
    return {'rows':rows,'series':series,'maximum':maximum,'has_data':any(row[key] is not None for row in rows for key in ['sessions','views','cart','orders'])}

def bar_chart(report):
    if report['tab']=='funnel':
        source=[{'label':row['step'],'value':row['sessions']} for row in report['rows']]
        label='Sessiyalar'
    elif report['tab'] in ('products','categories','branches'):
        metric={'cart':'cart_adds','sold':'units_sold','conversion':'conversion'}.get(report['filters'].ranking,'views') if report['tab']=='products' else 'views'
        label={'cart_adds':'Savatga qo‘shishlar','units_sold':'Sotilgan dona','conversion':'Konversiya (%)','views':'Ko‘rishlar'}[metric]
        source=[{'label':row.get('name') or row.get('hierarchy') or str(row['id']),'value':row.get(metric)} for row in report.get('results',[])[:10]]
    else:return None
    maximum=max([row['value'] for row in source if row['value'] is not None]+[1])
    return {'label':label,'rows':[{**row,'width':round(float(row['value'])/float(maximum)*100,2) if row['value'] is not None else None} for row in source]}
