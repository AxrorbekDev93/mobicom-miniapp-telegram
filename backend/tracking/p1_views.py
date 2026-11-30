from dataclasses import replace
from decimal import Decimal
from urllib.parse import urlencode
from django.contrib import admin
from django.core.exceptions import PermissionDenied
from django.http import JsonResponse, HttpResponseBadRequest, HttpResponse, HttpResponseNotAllowed
from django.shortcuts import render
from django.urls import reverse
from django.utils import timezone
from .admin_integration import normalized_query, daily_chart, bar_chart, legacy_content, LEGACY
from .sales_reporting import readonly_report
from .p1_reporting import Dataset, Filters, InvalidFilter, ReportLimit, TAB_NAMES, METRICS, REQUIRED, change

LABELS={'sessions':'Sessiyalar','unique_customers':'Unikal mijozlar','active_customers':'Faol mijozlar','product_views':'Mahsulot ko‘rishlar','cart_adds':'Savatga qo‘shishlar','orders':'Haqiqiy buyurtmalar','amount':'Buyurtmalar summasi','average_check':'O‘rtacha chek','conversion':'Konversiya (%)','average_active_seconds':'O‘rtacha faol vaqt (soniya)'}
COLUMNS={
 'customers':[('name','Mijoz'),('branches','Filial (tarixiy)'),('sessions','Sessiya'),('views','Ko‘rish'),('cart_adds','Savat'),('orders','Buyurtma'),('amount','Summa'),('last_activity','Oxirgi faollik')],
 'products':[('name','Mahsulot'),('id','SKU / SAP ID'),('views','Ko‘rish'),('unique_viewers','Unikal ko‘ruvchi'),('cart_adds','Savat'),('orders','Buyurtma'),('units_sold','Sotilgan dona (completed)'),('amount','Summa (yaratilgan)'),('conversion','Konversiya %')],
 'categories':[('hierarchy','Kategoriya / subkategoriya'),('views','Ko‘rish'),('unique_customers','Unikal mijoz'),('transitions','Mahsulotga o‘tish'),('cart_adds','Savat'),('orders','Buyurtma'),('amount','Summa'),('conversion','Konversiya %')],
 'branches':[('name','Filial'),('unique_customers','Unikal mijoz'),('sessions','Sessiya'),('views','Ko‘rish'),('cart_adds','Savat'),('orders','Buyurtma'),('amount','Summa'),('conversion','Konversiya %')],
 'funnel':[('step','Bosqich'),('sessions','Sessiyalar'),('conversion','Oldingi bosqichdan %'),('dropped','Keyingi bosqichga o‘tmagan')],
}

def authorize(request):
    if not request.user.is_active or not request.user.is_staff or not request.user.has_perm('tracking.view_miniappsession') or not request.user.has_perm('customers.view_customer') or not (request.user.has_perm('orders.view_order') or request.user.has_perm('orders.change_order')):
        raise PermissionDenied


def build_v3_report(request, tab, customer_id=None):
    if tab not in TAB_NAMES:raise InvalidFilter('Noma’lum tab.')
    filters=Filters.parse(normalized_query(request))
    if customer_id is not None:filters=replace(filters,customer=customer_id,page=1)
    now=timezone.now(); data=Dataset(filters,now)
    result={'tab':tab,'title':TAB_NAMES[tab],'rule_version':'3.0','coverage':data.coverage,
            'provisional':now<filters.end or any(now<s['last_seen_at']+timezone.timedelta(minutes=30) for s in data.cohort),
            'availability':{key:data.available(key) for key in ['p1_events','p1_sales','p1_engagement','p1_checkout']},
            'date_to':(filters.end-timezone.timedelta(days=1)).date(),
            'period':{'from':filters.start,'until':data.end},'filters':filters,
            'notes':['V1/V2 tarixiy tracking bu hisobotga qo‘shilmaydi. Ma’lumot mavjud emas — 0 degani emas.',
                     'Yangi/qaytgan — birinchi kuzatilgan V3 faoliyat bo‘yicha, umrboqiy birinchi tashrif emas.',
                     'Order statusi joriy holat; summa saqlangan, chegirmadan keyingi merchandise qiymati. Cashback to‘lov vositasi.',
                     'Filiallar yoki kategoriya ota–bola qatorlari buyurtma sonlarini qo‘shib global distinct son chiqarilmaydi.',
                     'Faol vaqt mahsulot/kategoriya filtri bilan mos emas: bunday kesimda Ma’lumot mavjud emas.']}
    if tab=='overview':
        result['daily_chart']=daily_chart(data)
        current=data.summary(); previous=Dataset(filters.previous(now),now).summary()
        result['metrics']=[{'key':key,'label':LABELS[key],'value':current[key],'previous':previous[key],'change':change(current[key],previous[key])} for key in METRICS]
        result['order_statuses']=[{'status':status,'count':data.mask(sum(o['order__status']==status for o in data.orders),'p1_sales'),'amount':data.mask(sum((data.order_amount(o) for o in data.orders if o['order__status']==status),Decimal('0')),'p1_sales')} for status in ['new','confirmed','processing','shipped','completed','cancelled']]
        for metric in result['metrics']:
            metric['reason']=''
            if metric['value'] is None:
                metric['reason']='Filtr bu metrikaga mos emas.' if metric['key']=='average_active_seconds' and (filters.product or filters.category) else 'Tanlangan davr qamrovi yetarli emas.' if not data.available(*REQUIRED[metric['key']]) else 'Hisoblash uchun maxraj mavjud emas.'
    elif tab=='funnel':
        result['rows']=data.funnel();result['columns']=COLUMNS['funnel']
    else:
        result.update(data.rows(tab));result['columns']=COLUMNS[tab]
        if tab=='customers':result['segments']=data.segments()
    if customer_id is not None:
        row=result.get('results',[])
        result['customer_detail']=row[0] if row else None
        customer_orders=[o['order__created_at'] for o in data.orders]
        result['last_order_at']=max(customer_orders,default=None)
    result['bar_chart']=bar_chart(result)
    return result


def build_report(request,tab,customer_id=None):
    if tab=='banners':
        from .banner_reporting import build_banner_report
        return build_banner_report(request,customer_id)
    if request.GET.get('contract')=='3' or (request.GET.get('contract') is None and '/analytics-v2/api/' in request.path):
        if not request.user.is_superuser:raise PermissionDenied
        return build_v3_report(request,tab,customer_id)
    if request.GET.get('contract') not in (None,'4'):raise InvalidFilter('Noma’lum API versiyasi.')
    from .p2_reporting import Report
    return Report(request,tab,customer_id).build()


@readonly_report
@timezone.override("Asia/Tashkent")
def api_view(request, tab='overview', customer_id=None):
    authorize(request)
    if request.method!='GET':return HttpResponseNotAllowed(['GET'])
    try:
        report=build_report(request,tab,customer_id)
        report.pop('filters',None)
        return JsonResponse(report,json_dumps_params={'ensure_ascii':False})
    except InvalidFilter as exc:return JsonResponse({'error':str(exc)},status=400)
    except ReportLimit as exc:return JsonResponse({'error':str(exc),'partial':False},status=422)


@readonly_report
@timezone.override("Asia/Tashkent")
def page_view(request, tab='overview', customer_id=None):
    authorize(request)
    if request.method!='GET':return HttpResponseNotAllowed(['GET'])
    if not request.GET.get('contract') and not request.GET.get('legacy'):
        from .focused_reporting import focused_page
        return focused_page(request,tab,customer_id)
    try:report=build_report(request,tab,customer_id)
    except InvalidFilter as exc:return HttpResponseBadRequest(str(exc))
    except ReportLimit as exc:return HttpResponse(str(exc),status=422)
    if report['rule_version'] in ('4.0','4.1'):
        return p2_page(request,report)
    root=reverse('admin:tracking_miniapp_analytics')
    query=normalized_query(request);query.pop('page',None);query.pop('legacy',None)
    report['root_url']=root
    report['legacy_links']=[{'label':value[2],'url':root+'?'+query.urlencode()+'&legacy='+key} for key,value in LEGACY.items()]
    mode=request.GET.get('legacy','')
    if mode:
        if mode not in LEGACY:return HttpResponseBadRequest('Noma’lum tarixiy hisobot.')
        from .models import MiniAppSession
        content=legacy_content(request,mode,admin.site._registry[MiniAppSession])
        if isinstance(content,HttpResponse):return content
        report['legacy_html']=content
        report['legacy_label']=LEGACY[mode][2]
    report['quick_links']=[]
    for label,days in [('Bugun',1),('7 kun',7),('30 kun',30)]:
        q=query.copy();today=timezone.localdate();q['from']=(today-timezone.timedelta(days=days-1)).isoformat();q['to']=today.isoformat()
        report['quick_links'].append({'label':label,'url':'?'+q.urlencode()})
    report['tabs']=[{'key':key,'label':label,'url':root+('' if key=='overview' else key+'/')+('?'+query.urlencode() if query else '')} for key,label in TAB_NAMES.items()]
    report['columns']=report.get('columns',[])
    if 'results' in report:
        report['table_rows']=[]
        for row in report['results']:
            href=root+'customers/'+str(row['id'])+'/?'+query.urlencode() if tab=='customers' else None
            report['table_rows'].append({'href':href,'cells':[row.get(key) for key,label in report['columns']]})
        if report['page']>1:
            q=query.copy();q['page']=report['page']-1;report['prev_url']='?'+q.urlencode()
        if report['page']<report['pages']:
            q=query.copy();q['page']=report['page']+1;report['next_url']='?'+q.urlencode()
    if tab=='funnel':report['table_rows']=[{'cells':[row.get(key) for key,label in report['columns']]} for row in report['rows']]
    return render(request,'admin/tracking/analytics2_v3.html',{**admin.site.each_context(request),**report,'title':'Mini App Analitika — Analytics 2.0 · '+TAB_NAMES[tab], 'params':request.GET})


def p2_page(request,report):
    from .p2_presentation import context
    report=context(request,report)
    mode=request.GET.get('legacy','')
    if mode:
        if not request.user.is_superuser:raise PermissionDenied
        if mode not in LEGACY:return HttpResponseBadRequest('Noma’lum tarixiy hisobot.')
        from .models import MiniAppSession
        content=legacy_content(request,mode,admin.site._registry[MiniAppSession])
        if isinstance(content,HttpResponse):return content
        report['legacy_html']=content;report['legacy_label']=LEGACY[mode][2]
    return render(request,'admin/tracking/banner_analytics.html' if report['tab']=='banners' else 'admin/tracking/analytics2.html',{**admin.site.each_context(request),**report,'title':'Mini App Analitika — Analytics 2.0 · '+report['title'],'params':request.GET})
