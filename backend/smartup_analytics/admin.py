from decimal import Decimal
from django.conf import settings
from django.contrib import admin
from django.core.exceptions import PermissionDenied
from django.http import HttpResponseNotAllowed, Http404
from django.template.response import TemplateResponse
from django.urls import path, reverse
from .models import OrderChanges
from .forms import AnalyticsFilter
from .query import EvidenceQuery
from .detail import order_detail
from .source import EvidenceNotFound

try:
    from unfold.admin import ModelAdmin
except ImportError:
    ModelAdmin = admin.ModelAdmin


from .navigation import can_view, navigation_section

@admin.register(OrderChanges)
class OrderChangesAdmin(ModelAdmin):
    actions = None
    def has_module_permission(self, request): return can_view(request)
    def has_view_permission(self, request, obj=None): return can_view(request)
    def has_add_permission(self, request): return False
    def has_change_permission(self, request, obj=None): return False
    def has_delete_permission(self, request, obj=None): return False

    def get_urls(self):
        from .handoff import view
        return [path('manual-link/', self.admin_site.admin_view(lambda request: view(self, request)), name='smartup_analytics_manual_link'),
                path('order/<int:order_id>/', self.admin_site.admin_view(self.order_view), name='smartup_analytics_daily_order'),
                path('', self.admin_site.admin_view(self.changelist_view), name='smartup_analytics_orderchanges_changelist'),
                path('<int:record_id>/', self.admin_site.admin_view(self.detail_view), name='smartup_analytics_orderchanges_detail')]

    def allowed(self, request):
        if not can_view(request): raise PermissionDenied
        return request.method in ('GET','HEAD')

    def context(self, request, title):
        return {**self.admin_site.each_context(request), 'title':title, 'opts':self.model._meta,
                'preview_demo':getattr(settings,'SMARTUP_ANALYTICS_DEMO',False)}

    def changelist_view(self, request, extra_context=None):
        if not self.allowed(request):return HttpResponseNotAllowed(['GET','HEAD'])
        if request.GET.get('view') != 'changes':
            return self.daily_view(request)
        form=AnalyticsFilter(request.GET or {'period':'30'})
        ctx=self.context(request,'Buyurtma o‘zgarishlari')
        from .handoff import can_link
        ctx['can_link_manual']=can_link(request.user)
        ctx['form']=form
        if form.is_valid():
            query=EvidenceQuery(form.cleaned_data)
            summary=query.summary()
            checked=summary['checked'] or 0
            summary['rate']=round(Decimal(summary['changed'] or 0)*100/checked,1) if checked else None
            pages=max(1,(summary['total']+49)//50)
            try:page=min(pages,max(1,int(request.GET.get('page',1))))
            except ValueError:page=1
            rows=query.orders(page)
            from .source import parse_json
            for row in rows:
                row['url']=reverse('admin:smartup_analytics_orderchanges_detail',args=[row['id']])
                row['manual_source']=(parse_json(row.get('contract')) or {}).get('source')=='MANUAL'
            stores=query.stores()
            for row in stores:row['rate']=round(Decimal(row['changed'] or 0)*100/row['checked'],1) if row['checked'] else None
            params=request.GET.copy();params.pop('page',None)
            def page_url(number):
                params['page']=number
                return '?'+params.urlencode()
            ctx.update(summary=summary, orders=rows, removed_products=query.products(), added_products=query.products(True),
                       stores=stores,page=page,pages=pages,previous=page_url(page-1) if page>1 else None,
                       next=page_url(page+1) if page<pages else None, period_start=form.cleaned_data['start'],period_end=form.cleaned_data['end'])
        return TemplateResponse(request,'admin/smartup_analytics/dashboard.html',ctx)

    def detail_view(self, request, record_id):
        if not self.allowed(request):return HttpResponseNotAllowed(['GET','HEAD'])
        try:detail=order_detail(record_id)
        except EvidenceNotFound:raise Http404
        ctx=self.context(request,detail.get('order_number') or 'Buyurtma tafsiloti')
        ctx.update(detail=detail,dashboard_url=reverse('admin:smartup_analytics_orderchanges_changelist'))
        return TemplateResponse(request,'admin/smartup_analytics/detail.html',ctx)

    def daily_view(self, request):
        from .daily import DailyQuery, METRICS
        data=request.GET.copy();data.setdefault('period','today')
        form=AnalyticsFilter(data)
        ctx=self.context(request,'Kunlik Smartup hisoboti')
        ctx['form']=form
        if form.is_valid():
            query=DailyQuery(form.cleaned_data)
            summary=query.summary()
            metric=request.GET.get('metric','total')
            if metric not in {k for k,_ in METRICS}|{'untracked','cancelled'}:metric='total'
            try:page=max(1,int(request.GET.get('page',1)))
            except ValueError:page=1
            rows,count,page,pages=query.orders(metric,page)
            params=request.GET.copy();params.pop('page',None);params.pop('view',None)
            def link(**kwargs):
                copied=params.copy()
                for key,value in kwargs.items():copied[key]=value
                return '?'+copied.urlencode()
            for row in rows:row['url']=reverse('admin:smartup_analytics_daily_order',args=[row['id']])
            cards=[dict(key=k,label=label,value=summary[k],url=link(metric=k),selected=metric==k) for k,label in METRICS]
            ctx.update(summary=summary,cards=cards,orders=rows,metric=metric,count=count,page=page,pages=pages,
                previous=link(page=page-1) if page>1 else None,next=link(page=page+1) if page<pages else None,
                untracked_url=link(metric='untracked'),cancelled_url=link(metric='cancelled'),
                period_start=form.cleaned_data['start'],period_end=form.cleaned_data['end'])
        return TemplateResponse(request,'admin/smartup_analytics/daily.html',ctx)

    def order_view(self, request, order_id):
        if not self.allowed(request):return HttpResponseNotAllowed(['GET','HEAD'])
        from .daily import deliveries
        from django.db import connection
        with connection.cursor() as cursor:
            cursor.execute('SELECT order_number,created_at FROM orders WHERE id=%s',[order_id])
            order=cursor.fetchone()
        if order is None:raise Http404
        rows=deliveries(order_id)
        for row in rows:
            if row['reconciliation_id']:
                row['url']=reverse('admin:smartup_analytics_orderchanges_detail',args=[row['reconciliation_id']])
        ctx=self.context(request,order[0])
        ctx.update(order_number=order[0],created_at=order[1],deliveries=rows,
            dashboard_url=reverse('admin:smartup_analytics_orderchanges_changelist'))
        return TemplateResponse(request,'admin/smartup_analytics/daily_order.html',ctx)
