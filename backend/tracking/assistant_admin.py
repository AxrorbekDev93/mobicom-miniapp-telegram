from collections import defaultdict
from decimal import Decimal
from django.contrib import admin
from django.core.paginator import Paginator
from django.http import HttpResponseBadRequest
from django.shortcuts import render
from django.urls import reverse
from django.utils import timezone
from .assistant_models import AssistantFAQ,AssistantTurn,AssistantRecommendation,AssistantSaleAttribution
from .sales_reporting import allowed_codes,readonly_report
from .p1_reporting import Filters,InvalidFilter
from .p1_views import authorize
from .models import AnalyticsSaleLine,AnalyticsCoverage
from customers.models import Customer
from stores.models import Store

@admin.register(AssistantFAQ)
class AssistantFAQAdmin(admin.ModelAdmin):
    list_display=('title','active','priority');list_editable=('active','priority');search_fields=('title','keywords','answer')

@readonly_report
@timezone.override('Asia/Tashkent')
def assistant_report(request):
    authorize(request)
    try:f=Filters.parse(request.GET)
    except InvalidFilter as exc:return HttpResponseBadRequest(str(exc))
    codes=allowed_codes(request.user)
    turns=AssistantTurn.objects.filter(created_at__gte=f.start,created_at__lt=min(f.end,timezone.now()))
    sales=AssistantSaleAttribution.objects.filter(order_item__order__created_at__gte=f.start,order_item__order__created_at__lt=min(f.end,timezone.now())).exclude(order_item__order__status='cancelled')
    if codes is not None:
        turns=turns.filter(conversation__branch_code__in=codes,conversation__customer__store_code__in=codes)
        sales=sales.filter(recommendation__turn__conversation__branch_code__in=codes,order_item__order__customer__store_code__in=codes)
    if f.branch:
        turns=turns.filter(conversation__branch_code=f.branch)
        sales=sales.filter(recommendation__turn__conversation__branch_code=f.branch)
    tr=list(turns.select_related('conversation__customer').order_by('-created_at')[:20001]);sr=list(sales.select_related('order_item__order','recommendation__turn__conversation__customer').order_by('-order_item__order__created_at')[:20001])
    if len(tr)>20000 or len(sr)>20000:return HttpResponseBadRequest('Davrni qisqartiring: hisobot 20 000 qatordan oshdi, natija kesib hisoblanmadi.')
    recs=AssistantRecommendation.objects.filter(turn_id__in=[t.pk for t in tr])
    amounts=dict(AnalyticsSaleLine.objects.filter(order_item_id__in=[s.order_item_id for s in sr]).values_list('order_item_id','amount'))
    people={};buyers=set();total=Decimal('0');completed_buyers=set();completed_orders=set();completed_total=Decimal('0')
    def person(c):
        return people.setdefault(c.pk,{'id':c.pk,'name':c.full_name,'sap':c.sap_id,'turns':0,'clicks':0,'orders':set(),'completed':set(),'amount':Decimal('0'),'branches':set(),'last':None})
    for t in tr:
        p=person(t.conversation.customer);p['turns']+=1;p['branches'].add(t.conversation.branch_code);p['last']=max(p['last'],t.created_at) if p['last'] else t.created_at
    clicks=list(recs.filter(clicked_at__isnull=False).values_list('turn__conversation__customer_id',flat=True))
    for cid in clicks:
        if cid in people:people[cid]['clicks']+=1
    for s in sr:
        p=person(s.recommendation.turn.conversation.customer);p['orders'].add(s.order_item.order_id);p['branches'].add(s.recommendation.turn.conversation.branch_code);value=amounts.get(s.order_item_id,Decimal('0'));p['amount']+=value;total+=value;buyers.add(p['id'])
        if s.order_item.order.status=='completed':
            completed_buyers.add(p['id']);completed_orders.add(s.order_item.order_id);completed_total+=value;p['completed'].add(s.order_item.order_id)
    mode=request.GET.get('mode','all')
    rows=sorted(people.values(),key=lambda p:(len(p['orders']),p['turns']),reverse=True)
    if mode=='buyers':rows=[p for p in rows if p['id'] in completed_buyers]
    elif mode=='chat':rows=[p for p in rows if p['turns']]
    for p in rows:p['orders']=len(p['orders']);p['completed']=len(p['completed']);p['branches']=', '.join(sorted(p['branches']))
    page=Paginator(rows,50).get_page(request.GET.get('page',1))
    detail=[];customer_id=request.GET.get('customer','')
    if customer_id.isdigit():
        detail=[t for t in tr if str(t.conversation.customer_id)==customer_id][:100]
        recommendation_map=defaultdict(list)
        for rec in recs.filter(turn_id__in=[t.pk for t in detail]):recommendation_map[rec.turn_id].append(rec)
        for t in detail:t.display_recommendations=recommendation_map[t.pk]
    return render(request,'admin/tracking/assistant_report.html',{
        **admin.site.each_context(request),'title':'AI yordamchi analitikasi','page':page,'detail':detail,'params':request.GET,
        'from_date':f.start.date().isoformat(),'to_date':(f.end-timezone.timedelta(days=1)).date().isoformat(),
        'chat_customers':len({t.conversation.customer_id for t in tr}),'turn_count':len(tr),'clicked_customers':len(set(clicks)),
        'buyer_count':len(completed_buyers),'order_count':len(completed_orders),'attributed_amount':completed_total,
        'placed_count':len({s.order_item.order_id for s in sr}),'placed_amount':total,
        'available_from':AnalyticsCoverage.objects.filter(metric='assistant_v2').values_list('available_from',flat=True).first(),
        'back_url':reverse('admin:tracking_miniapp_analytics'),'branches':Store.objects.all() if codes is None else Store.objects.filter(store_code__in=codes),
        'sales':sr[:100],
    })
