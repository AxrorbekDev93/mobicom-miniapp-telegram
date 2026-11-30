"""Messaging logs and verified launch attribution; correlation is never causation."""
from collections import defaultdict
from bisect import bisect_left
from zoneinfo import ZoneInfo
from datetime import timedelta
from decimal import Decimal
from django.db.models import Count, Min, Max, Q
from django.utils import timezone
from notifications.models import BroadcastMessage, BroadcastLog, DirectMessage
from .models import MiniAppEvent, AnalyticsCoverage, AnalyticsOrderLink, AnalyticsSaleLine
from .p1_reporting import bounded, change, InvalidFilter

WINDOW=timedelta(minutes=30)


def marketing_report(request, data, filters, now, sales):
    # Delivery logs have no immutable historical branch. Never expose global
    # recipient counts to branch-scoped operators under an invented allocation.
    if not request.user.is_superuser:
        return {'available':False,'reason':'PERMISSION_SCOPE','results':[],'markers':[]}
    query=request.GET
    kind=query.get('marketing_kind','')
    if kind not in ('','broadcast','direct'):raise InvalidFilter('Xabar turi noto‘g‘ri.')
    q=query.get('marketing_q','').strip()
    if len(q)>100:raise InvalidFilter('Xabar qidiruvi juda uzun.')
    try:page=int(query.get('marketing_page',1))
    except (ValueError,TypeError):raise InvalidFilter('Xabar sahifasi noto‘g‘ri.')
    if page<1:raise InvalidFilter('Xabar sahifasi noto‘g‘ri.')
    end=min(filters.end,now)
    # Include a message just before the period if its following hour overlaps it.
    messages=[]
    logs=BroadcastLog.objects.order_by().values('broadcast_id').annotate(first=Min('sent_at'),last=Max('sent_at'),attempted=Count('telegram_id',distinct=True),accepted=Count('telegram_id',filter=Q(status='sent'),distinct=True),failed=Count('telegram_id',filter=Q(status='failed'),distinct=True))
    log_rows=bounded(logs.filter(first__lt=end,last__gte=filters.start-timedelta(hours=1)),2000,'Xabarlar')
    log_map={r['broadcast_id']:r for r in log_rows}
    broadcasts=bounded(BroadcastMessage.objects.filter(Q(pk__in=log_map)|Q(sent_at__gte=filters.start-timedelta(hours=1),sent_at__lt=end)).values('pk','title','sent_at','include_webapp_button','status'),2000,'Broadcast')
    for row in broadcasts:
        stats=log_map.get(row['pk'],{})
        sent=stats.get('first') or row['sent_at']
        if sent is None:continue
        messages.append({'key':f"broadcast:{row['pk']}",'id':row['pk'],'name':row['title'],'kind':'broadcast','sent_at':sent,'finished_at':stats.get('last') or row['sent_at'],'recipients':stats.get('attempted',0),'accepted':stats.get('accepted',0),'failed':stats.get('failed',0),'delivered':None,'include_button':row['include_webapp_button']})
    direct=bounded(DirectMessage.objects.filter(sent_at__gte=filters.start-timedelta(hours=1),sent_at__lt=end).values('pk','sent_at','status','include_webapp_button'),2000,'Personal xabarlar')
    for row in direct:
        messages.append({'key':f"direct:{row['pk']}",'id':row['pk'],'name':f"Personal #{row['pk']}",'kind':'direct','sent_at':row['sent_at'],'finished_at':row['sent_at'],'recipients':1,'accepted':int(row['status']=='sent'),'failed':int(row['status']=='failed'),'delivered':None,'include_button':row['include_webapp_button']})
    messages.sort(key=lambda r:(r['sent_at'],r['key']),reverse=True)
    keys={r['key'] for r in messages}
    # Include the pre-period 30m so a genuine order at the beginning can be linked.
    clicks=MiniAppEvent.objects.filter(schema_version=3,event_type='miniapp_open',meta__source='marketing_v1',occurred_at__gte=filters.start-WINDOW,occurred_at__lt=end,created_at__lt=end)
    if sales.codes is not None:clicks=clicks.filter(branch_code__in=sales.codes,customer__store_code__in=sales.codes)
    if filters.branch:clicks=clicks.filter(branch_code='' if filters.branch=='__unknown' else filters.branch)
    if filters.customer is not None:clicks=clicks.filter(customer_id=filters.customer)
    if filters.segment:clicks=clicks.filter(customer_id__in=sales.customers.values('pk'))
    events=bounded(clicks.order_by('occurred_at','pk').values('id','miniapp_session_id','customer_id','branch_code','occurred_at','created_at','meta'),10000,'Marketing ochishlar')
    # Product/category filters refer to actual observed sessions, not the message
    # recipient audience. Acceptance/reach counts remain explicitly global.
    scoped_sessions={s['id'] for s in data.cohort}
    if filters.product or filters.category:events=[e for e in events if e['miniapp_session_id'] in scoped_sessions]
    by_session=defaultdict(list);by_campaign=defaultdict(list)
    for e in events:
        key=e['meta'].get('campaign_key')
        if key not in keys:continue
        by_session[e['miniapp_session_id']].append(e)
        if e['occurred_at']>=filters.start:by_campaign[key].append(e)
    links=bounded(AnalyticsOrderLink.objects.filter(schema_version=3,session_id__in=by_session,order_id__in=sales.orders.exclude(status='cancelled').values('pk')).values('pk','session_id','order_id','order__customer_id','order__created_at','customer_branch_code'),10000,'Marketing buyurtmalar')
    assignments={};work=0
    for link in links:
        work+=len(by_session[link['session_id']])
        if work>500000:
            from .p1_reporting import ReportLimit
            raise ReportLimit('MARKETING_ATTRIBUTION_LIMIT')
        at=link['order__created_at']
        eligible=[e for e in by_session[link['session_id']] if e['customer_id']==link['order__customer_id'] and e['branch_code']==link['customer_branch_code'] and at-WINDOW<=e['occurred_at']<=at and e['created_at']<=at]
        if eligible:assignments[link['pk']]=max(eligible,key=lambda e:(e['occurred_at'],e['id']))['meta']['campaign_key']
    line_q=AnalyticsSaleLine.objects.filter(link_id__in=assignments)
    if sales.codes is not None:line_q=line_q.filter(branch_code__in=sales.codes)
    if filters.branch:line_q=line_q.filter(branch_code='' if filters.branch=='__unknown' else filters.branch)
    if filters.product:line_q=line_q.filter(sap_id=filters.product)
    lines=bounded(line_q.values('link_id','amount','category_path'),50000,'Marketing buyurtma qatorlari')
    amounts=defaultdict(lambda:Decimal('0'));orders=defaultdict(set)
    for line in lines:
        if filters.category and filters.category not in line['category_path']:continue
        key=assignments[line['link_id']];amounts[key]+=line['amount'];orders[key].add(line['link_id'])
    coverage=AnalyticsCoverage.objects.filter(metric='p2_marketing').values_list('available_from',flat=True).first()
    window_start=min([r['sent_at']-timedelta(hours=1) for r in messages]+[filters.start])
    window_end=min(max([r['sent_at']+timedelta(hours=1) for r in messages]+[end]),now)
    # Before/after = ambient scoped traffic. Include pre-filter hour only when its
    # coverage and segment classification can be proven using the same reader.
    from dataclasses import replace
    from .session_reporting import observed_dataset
    ambient=observed_dataset(replace(filters,start=window_start,end=window_end,segment=''),now,access_codes=sales.codes) if messages else data
    if filters.segment:
        allowed=set(sales.customers.values_list('pk',flat=True));ambient.cohort=[s for s in ambient.cohort if s['customer_id'] in allowed]
    session_starts=sorted(s['started_at'] for s in {s['id']:s for s in ambient.cohort}.values())
    def interval(a,b):return bisect_left(session_starts,b)-bisect_left(session_starts,a)
    boundary=data.coverage.get('p1_events')
    for row in messages:
        launches=by_campaign[row['key']]
        reliable=bool(row['include_button'] and ((coverage and row['sent_at']>=coverage) or launches))
        row['click_users']=len({e['customer_id'] for e in launches}) if reliable else None
        row['sessions']=len({e['miniapp_session_id'] for e in launches}) if reliable else None
        row['orders']=len(orders[row['key']]) if reliable and (assignments or (coverage and row['sent_at']>=coverage)) else None
        row['amount']=amounts[row['key']] if row['orders'] is not None else None
        at=row['sent_at'];before=at-timedelta(hours=1);after=at+timedelta(hours=1)
        row['before_sessions']=interval(before,at) if boundary and before>=boundary and at<=now else None
        row['after_sessions']=interval(at,after) if boundary and at>=boundary and after<=now else None
        row['after_partial']=after>now
        row['activity_change']=change(row['after_sessions'],row['before_sessions'])
        row['audience_scope']='all_recipients';row['attribution']='last_verified_launch_same_session_30m'
        row['local_time']=timezone.localtime(at,ZoneInfo('Asia/Tashkent'))
    selected=[r for r in messages if (not kind or r['kind']==kind) and (not q or q.casefold() in (r['name']+' '+r['key']).casefold())]
    total=len(selected);pages=max(1,(total+9)//10);page=min(page,pages)
    detail=query.get('marketing_detail','')
    if detail and detail not in keys:raise InvalidFilter('Xabar topilmadi.')
    return {'available':True,'count':total,'page':page,'pages':pages,'results':selected[(page-1)*10:page*10],
            'markers':messages,'detail':next((r for r in messages if r['key']==detail),None),
            'q':q,'kind':kind,'coverage_from':coverage,'delivery_confirmed':False,
            'attribution_rule':'Last verified recipient-bound Mini App launch; same customer/session/branch; 30m; real noncancelled OrderLink and saved lines only.'}
