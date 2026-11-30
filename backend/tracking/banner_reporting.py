from core.currency import normalize_decimal
"""Read real V3 banner events and conservative same-SKU last-click attribution."""
from collections import defaultdict
from datetime import timedelta
from decimal import Decimal
from dataclasses import replace
from django.conf import settings
from django.utils import timezone
from django.db.models import Q, Count
from products.models import HomeHeroBanner,ProductFeedBanner
from .models import MiniAppEvent,AnalyticsCoverage,AnalyticsOrderLink,AnalyticsSaleLine
from .banner_events import SOURCE
from .p1_reporting import Filters,InvalidFilter,ReportLimit,bounded,percent,change
from .sales_reporting import allowed_codes
from .admin_integration import normalized_query
from .p2_reporting import paginate

WINDOW=timedelta(minutes=30)

def attributed_lines(events,orders,lines):
    """Each immutable sale line has at most one last eligible banner click.
    received_at gates stop late/backdated events attaching to an earlier order.
    """
    session_events=defaultdict(list)
    for event in events:session_events[(event['miniapp_session_id'],event['customer_id'])].append(event)
    line_map=defaultdict(list)
    for line in lines:line_map[line['link_id']].append(line)
    result=[];work=0;budget=getattr(settings,'ANALYTICS_BANNER_ATTRIBUTION_BUDGET',500000)
    for order in orders:
        timeline=sorted(session_events[(order['session_id'],order['order__customer_id'])],key=lambda e:(max(e['occurred_at'],e['created_at']),e['id']))
        at=order['order__created_at']
        for line in line_map[order['id']]:
            candidates=[]
            for i,click in enumerate(timeline):
                work+=1
                if work>budget:raise ReportLimit('BANNER_ATTRIBUTION_LIMIT')
                meta=click['meta'];clicked=max(click['occurred_at'],click['created_at'])
                if click['event_type']!='feed_banner_click' or meta.get('source')!=SOURCE or not (at-WINDOW<=clicked<=at) or click['branch_code']!=order['customer_branch_code']:continue
                if meta.get('target_kind')=='product' and meta.get('target_sap')!=line['sap_id']:continue
                if meta.get('target_kind')=='collection' and line['sap_id'] not in meta.get('target_saps',[]):continue
                if meta.get('target_kind') not in ('product','category','collection'):continue
                view=None;cart=None
                for event in timeline[i+1:]:
                    work+=1
                    if work>budget:raise ReportLimit('BANNER_ATTRIBUTION_LIMIT')
                    time=max(event['occurred_at'],event['created_at'])
                    if time>at:break
                    if event['product_sap_id']!=line['sap_id']:continue
                    if event['branch_code']!=click['branch_code']:continue
                    if event['event_type']=='product_view' and (meta['target_kind']!='category' or meta.get('target_category') in event['category_path']):view=time
                    if view and event['event_type']=='add_to_cart' and time>=view:cart=time;break
                if cart:candidates.append((clicked,click['id'],meta['banner_key']))
            if candidates:
                winner=max(candidates);result.append({'banner_key':winner[2],'order_id':order['order_id'],'amount':line['amount'],'quantity':line['quantity'],'line_id':line['id'],'created_at':at})
    return result


def build_banner_report(request,customer_id=None):
    query=normalized_query(request);parsing=query.copy()
    # Banner tab has its own clear date/placement scope, not product/customer filters.
    for key in ('branch','product','category','customer','segment','ranking'):parsing.pop(key,None)
    f=Filters.parse(parsing);now=timezone.now();end=min(f.end,now)
    placement=query.get('placement','')
    if placement not in ('','home','feed'):raise InvalidFilter('Noto‘g‘ri banner joylashuvi.')
    coverage=dict(AnalyticsCoverage.objects.values_list('metric','available_from'));since=coverage.get('p2_banners')
    observed_start=max(f.start,since) if since else None;available=bool(since and end>since)
    codes=allowed_codes(request.user)
    event_query=MiniAppEvent.objects.filter(schema_version=3,occurred_at__gte=max(f.start-WINDOW,since) if since else f.start,occurred_at__lt=end,miniapp_session__isnull=False)
    if codes is not None:event_query=event_query.filter(branch_code__in=codes,customer__store_code__in=codes)
    fields=['id','miniapp_session_id','customer_id','event_type','occurred_at','created_at','branch_code','product_sap_id','category_path','meta']
    events=bounded(event_query.filter(Q(event_type__in=['product_view','add_to_cart','collection_view'])|Q(event_type__in=['feed_banner_impression','feed_banner_click'],meta__source=SOURCE)).order_by('occurred_at','pk').values(*fields),getattr(settings,'ANALYTICS_P1_MAX_EVENTS',50000),'Banner eventlar') if available else []
    catalog={}
    for kind,model in [('home',HomeHeroBanner),('feed',ProductFeedBanner)]:
        for b in model.objects.all():
            image=b.mobile_image or b.image if kind=='home' else b.image
            catalog[f'{kind}:{b.pk}']={'id':f'{kind}:{b.pk}','name':(b.title if kind=='home' else b.name) or f'Banner {b.pk}','placement':kind,'placement_label':'Bosh sahifa' if kind=='home' else 'Mahsulotlar orasida','image':image.url if image else None,'impressions':0 if available else None,'clicks':0 if available else None,'orders':None,'amount':None,'ctr':None,'active':b.is_active,'is_collection':kind=='feed' and b.destination_type=='collection'}
    for event in events:
        meta=event['meta']
        if meta.get('source')!=SOURCE or event['occurred_at']<f.start:continue
        key=meta.get('banner_key')
        if not key:continue
        if key not in catalog:catalog[key]={'id':key,'name':meta.get('banner_title') or key,'placement':meta.get('banner_kind'),'placement_label':'Bosh sahifa' if meta.get('banner_kind')=='home' else 'Mahsulotlar orasida','image':None,'impressions':0,'clicks':0,'orders':None,'amount':None,'ctr':None,'active':False}
        if event['event_type']=='feed_banner_impression':catalog[key]['impressions']+=1
        if event['event_type']=='feed_banner_click':catalog[key]['clicks']+=1
    clicks=[e for e in events if e['event_type']=='feed_banner_click' and e['meta'].get('source')==SOURCE]
    behavior=defaultdict(lambda:{'collection_visits':0,'product_views':0,'cart_adds':0})
    click_sessions=defaultdict(list)
    for click in clicks:
        if click['meta'].get('target_kind')=='collection':click_sessions[(click['miniapp_session_id'],click['customer_id'],click['branch_code'])].append(click)
    behavior_work=0;behavior_limited=False
    for event in events:
        if event['occurred_at']<f.start or event['event_type'] not in ('collection_view','product_view','add_to_cart'):continue
        at=max(event['occurred_at'],event['created_at']);matches=[]
        for click in click_sessions[(event['miniapp_session_id'],event['customer_id'],event['branch_code'])]:
            behavior_work+=1
            if behavior_work>getattr(settings,'ANALYTICS_BANNER_ATTRIBUTION_BUDGET',500000):behavior_limited=True;break
            meta=click['meta'];clicked=max(click['occurred_at'],click['created_at'])
            if click['miniapp_session_id']!=event['miniapp_session_id'] or click['customer_id']!=event['customer_id'] or click['branch_code']!=event['branch_code'] or not at-WINDOW<=clicked<=at:continue
            if meta.get('target_kind')!='collection':continue
            if event['event_type']=='collection_view':
                if event['meta'].get('banner_key')!=meta['banner_key']:continue
            elif event['product_sap_id'] not in meta.get('target_saps',[]):continue
            matches.append((clicked,click['id'],meta['banner_key']))
        if behavior_limited:break
        if matches:
            metric={'collection_view':'collection_visits','product_view':'product_views','add_to_cart':'cart_adds'}[event['event_type']]
            behavior[max(matches)[2]][metric]+=1
    for key,row in catalog.items():row.update({metric:None for metric in ('collection_visits','product_views','cart_adds')} if behavior_limited or not available else behavior[key])
    links_q=AnalyticsOrderLink.objects.filter(schema_version=3,order__created_at__gte=max(f.start,since) if since else f.start,order__created_at__lt=end).exclude(order__status='cancelled').filter(session_id__in={e['miniapp_session_id'] for e in clicks})
    if codes is not None:links_q=links_q.filter(order__customer__store_code__in=codes)
    orders=bounded(links_q.values('id','session_id','order_id','order__customer_id','order__created_at','customer_branch_code'),10000,'Banner orderlar') if clicks else []
    line_q=AnalyticsSaleLine.objects.filter(link_id__in=[o['id'] for o in orders])
    if codes is not None:line_q=line_q.filter(branch_code__in=codes)
    lines=bounded(line_q.values('id','link_id','sap_id','amount','quantity','link__order__currency'),50000,'Banner savdo qatorlari') if orders else []
    for row in lines:row['amount']=normalize_decimal(row['amount'],row['link__order__currency'])
    try:attribution=attributed_lines(events,orders,lines)
    except ReportLimit:attribution=[]
    attributed_orders=defaultdict(set);amounts=defaultdict(lambda:Decimal('0'))
    for line in attribution:attributed_orders[line['banner_key']].add(line['order_id']);amounts[line['banner_key']]+=line['amount']
    attribution_verified=bool(attribution)
    for key,row in catalog.items():
        row['ctr']=percent(row['clicks'],row['impressions']) if available else None
        if attribution_verified:row['orders']=len(attributed_orders[key]);row['amount']=amounts[key]
    rows=list(catalog.values())
    if placement:rows=[r for r in rows if r['placement']==placement]
    search=query.get('q','')[:100]
    if search:rows=[r for r in rows if search.casefold() in (r['name']+' '+r['id']).casefold()]
    sort=query.get('sort','-clicks')
    if sort not in ('name','-name','clicks','-clicks','impressions','-impressions','ctr','-ctr','orders','-orders','amount','-amount'):raise InvalidFilter('Noto‘g‘ri banner saralashi.')
    key=sort.lstrip('-');rows.sort(key=lambda r:r['id']);rows.sort(key=lambda r:r.get(key) if r.get(key) is not None else ('' if key=='name' else -1),reverse=sort.startswith('-'))
    selected=[r for r in catalog.values() if not placement or r['placement']==placement]
    summary={'impressions':sum(r['impressions'] for r in selected) if available else None,'clicks':sum(r['clicks'] for r in selected) if available else None,'orders':len({a['order_id'] for a in attribution if a['banner_key'] in {r['id'] for r in selected}}) if attribution_verified else None,'amount':sum((amounts[r['id']] for r in selected),Decimal('0')) if attribution_verified else None}
    summary['ctr']=percent(summary['clicks'],summary['impressions']) if available else None
    detail=query.get('detail');entity=catalog.get(detail) if detail else None
    if detail and (entity is None or placement and entity['placement']!=placement):
        from django.http import Http404
        raise Http404
    daily=[]
    if entity:
        grouped=defaultdict(lambda:{'impressions':0,'clicks':0,'orders':set(),'amount':Decimal('0')})
        for e in events:
            if e['meta'].get('banner_key')!=detail or e['occurred_at']<f.start:continue
            day=timezone.localtime(e['occurred_at']).date().isoformat()
            if e['event_type']=='feed_banner_impression':grouped[day]['impressions']+=1
            if e['event_type']=='feed_banner_click':grouped[day]['clicks']+=1
        for line in attribution:
            if line['banner_key']==detail:day=timezone.localtime(line['created_at']).date().isoformat();grouped[day]['orders'].add(line['order_id']);grouped[day]['amount']+=line['amount']
        for day,v in sorted(grouped.items()):daily.append({'date':day,'impressions':v['impressions'],'clicks':v['clicks'],'ctr':percent(v['clicks'],v['impressions']),'orders':len(v['orders']) if attribution_verified else None,'amount':v['amount'] if attribution_verified else None})
    previous=f.previous(now)
    comparable=bool(since and f.start>=since and previous.start>=since)
    old_counts=defaultdict(lambda:{'impressions':0,'clicks':0})
    if comparable:
        oq=MiniAppEvent.objects.filter(schema_version=3,meta__source=SOURCE,occurred_at__gte=previous.start,occurred_at__lt=previous.end,event_type__in=['feed_banner_impression','feed_banner_click'])
        if codes is not None:oq=oq.filter(branch_code__in=codes,customer__store_code__in=codes)
        for item in bounded(oq.order_by().values('meta__banner_key','meta__banner_kind','event_type').annotate(n=Count('pk')),10000,'Oldingi bannerlar'):
            if placement and item['meta__banner_kind']!=placement:continue
            old_counts[item['meta__banner_key']]['impressions' if item['event_type']=='feed_banner_impression' else 'clicks']+=item['n']
    previous_summary={'impressions':sum(r['impressions'] for r in old_counts.values()) if comparable else None,'clicks':sum(r['clicks'] for r in old_counts.values()) if comparable else None}
    previous_summary['ctr']=percent(previous_summary['clicks'],previous_summary['impressions']) if comparable else None
    comparison={key:change(summary[key],previous_summary[key]) for key in ('impressions','clicks','ctr')}
    for row in catalog.values():
        previous_row=old_counts[row['id']] if comparable else {'impressions':None,'clicks':None}
        row['change']={key:change(row[key],previous_row[key]) for key in ('impressions','clicks')}
    from datetime import datetime,time
    daily_counts=defaultdict(lambda:{'impressions':0,'clicks':0})
    for event in events:
        meta=event['meta']
        if meta.get('source')!=SOURCE or event['occurred_at']<f.start or placement and meta.get('banner_kind')!=placement or detail and meta.get('banner_key')!=detail:continue
        day=timezone.localtime(event['occurred_at']).date().isoformat()
        if event['event_type']=='feed_banner_impression':daily_counts[day]['impressions']+=1
        if event['event_type']=='feed_banner_click':daily_counts[day]['clicks']+=1
    trend=[];day=timezone.localtime(f.start).date()
    while day<=timezone.localtime(end-timedelta(microseconds=1)).date():
        a=datetime.combine(day,time.min,timezone.get_current_timezone());known=bool(since and max(a,since)<min(a+timedelta(days=1),end))
        trend.append({'label':day.isoformat(),'impressions':daily_counts[day.isoformat()]['impressions'] if known else None,'clicks':daily_counts[day.isoformat()]['clicks'] if known else None})
        day+=timedelta(days=1)
    return {'banner_comparison':comparison,'banner_previous_summary':previous_summary,'banner_trend':trend,'tab':'banners' ,'title':'Bannerlar','rule_version':'4.1','filters':f,'date_to':(f.end-timedelta(days=1)).date(),'period':{'from':f.start,'until':end},'previous_period':{'from':f.previous(now).start,'until':f.previous(now).end},'coverage':coverage,'availability':{'p1_events':False},'channel':'all','provisional':now<f.end,'columns':[],'banner_summary':summary,'banner_detail':entity,'banner_daily':daily,'banner_available':available,'banner_observed_start':observed_start,'banner_attribution_verified':attribution_verified,'placement':placement,'q':search,'sort':sort,**paginate(rows,f.page,f.page_size)}
