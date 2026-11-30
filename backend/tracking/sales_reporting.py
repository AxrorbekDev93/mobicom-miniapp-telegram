from .load_test_profiles import exclude_load_test_profiles
from core.currency import normalize_decimal, amount_expr
"""P2 read-only business reporting. Current taxonomy; saved seller, price and status.

SQL aggregates are separate from V3. Sparse header/line discrepancies use the same
cent-exact allocation as provenance, in memory only. No model.save()/backfill.
"""
from collections import defaultdict
from datetime import timedelta
from decimal import Decimal
from types import SimpleNamespace
from django.db.models import Count, Sum, Min, Max, Q, F, Exists, OuterRef
from django.db.models.functions import TruncDate
from django.conf import settings
from django.utils import timezone
from customers.models import Customer
from orders.models import Order, OrderItem
from products.models import Product, Category
from stores.models import StoreUserAccess
from .models import AnalyticsOrderLink
from .dimensions import allocate_amount
from .p1_reporting import InvalidFilter, ReportLimit, bounded, percent, change

ZERO=Decimal('0.00')
STATUSES=('new','confirmed','processing','shipped','completed','cancelled')


def allowed_codes(user):
    if user.is_superuser:return None
    return list(StoreUserAccess.objects.filter(user=user,is_active=True,store__is_active=True).values_list('store__store_code',flat=True))


def category_tree():
    rows={r['id']:r for r in Category.objects.values('id','name','parent_id')}
    paths={}
    for key in rows:
        path=[];current=key
        while current in rows:
            if current in path or len(path)>=20:raise ReportLimit('INVALID_CATEGORY_HIERARCHY')
            path.append(current);current=rows[current]['parent_id']
        paths[key]=list(reversed(path))
    return rows,paths


class Sales:
    def __init__(self,filters,now,user,channel='all'):
        if channel not in ('all','miniapp_verified','unknown'):raise InvalidFilter('Noto‘g‘ri savdo manbasi.')
        self.f=filters;self.end=min(filters.end,now);self.now=now;self.channel=channel
        self.codes=allowed_codes(user);self.categories,self.paths=category_tree()
        self.catalog=Product.objects.all()
        self.orders=Order.objects.all()
        # Reuse OrdersAdmin's customer access boundary AND limit seller lines. The
        # latter is stricter for mixed-store orders, never expands staff access.
        self.customers=exclude_load_test_profiles(Customer.objects.all(), "")
        if self.codes is not None:
            self.customers=self.customers.filter(store_code__in=self.codes)
            self.orders=self.orders.filter(customer__store_code__in=self.codes)
        if filters.customer:self.customers=self.customers.filter(pk=filters.customer)
        self.orders=self.orders.filter(customer_id__in=self.customers.values('pk'))
        linked=AnalyticsOrderLink.objects.filter(order_id=OuterRef('pk'))
        self.orders=self.orders.annotate(verified=Exists(linked))
        if channel!='all':self.orders=self.orders.filter(verified=channel=='miniapp_verified')
        self.history=self.orders.exclude(status='cancelled')
        if filters.segment in ('new','returning'):
            prior=self.history.filter(created_at__lt=filters.start).values('customer_id')
            if filters.segment=='returning':self.orders=self.orders.filter(customer_id__in=prior)
            else:self.orders=self.orders.exclude(customer_id__in=prior)
        self.orders=self.orders.filter(created_at__gte=filters.start,created_at__lt=self.end)
        self.items=OrderItem.objects.filter(order_id__in=self.orders.values('pk'))
        if self.codes is not None:self.items=self.items.filter(store_code__in=self.codes)
        if filters.branch:self.items=self.items.filter(store_code='' if filters.branch=='__unknown' else filters.branch)
        if filters.product:self.items=self.items.filter(product_sap_id=filters.product)
        if filters.category:
            descendants=[k for k,path in self.paths.items() if filters.category in path]
            self.items=self.items.filter(product_sap_id__in=self.catalog.filter(category_id__in=descendants).values('sap_id'))
        self.scoped=bool(self.codes is not None or filters.branch or filters.product or filters.category)
        if self.scoped:self.orders=self.orders.filter(pk__in=self.items.values('order_id'))
        self.items=self.items.filter(order_id__in=self.orders.values('pk'))
        # Customer active/ordered/no_orders refer to business purchase cohorts here,
        # unlike the explicitly retained v3.0 compatibility visitor segments.
        if filters.segment=='no_orders':
            self.customers=self.customers.exclude(pk__in=self.orders.exclude(status='cancelled').values('customer_id'))
            self.orders=self.orders.none();self.items=self.items.none()
        elif filters.segment in ('active','ordered','new','returning'):
            self.customers=self.customers.filter(pk__in=self.orders.exclude(status='cancelled').values('customer_id'))
            self.orders=self.orders.filter(customer_id__in=self.customers.values('pk'))
            self.items=self.items.filter(order_id__in=self.orders.values('pk'))
        self.corrections=self._allocation_corrections()
        history_items=OrderItem.objects.filter(order_id__in=self.history.values('pk'))
        if self.codes is not None:history_items=history_items.filter(store_code__in=self.codes)
        if filters.branch:history_items=history_items.filter(store_code='' if filters.branch=='__unknown' else filters.branch)
        if filters.product:history_items=history_items.filter(product_sap_id=filters.product)
        if filters.category:history_items=history_items.filter(product_sap_id__in=self.catalog.filter(category_id__in=[k for k,path in self.paths.items() if filters.category in path]).values('sap_id'))
        self.historical=self.history.filter(created_at__lt=self.end,customer_id__in=self.customers.values('pk'))
        if self.scoped:self.historical=self.historical.filter(pk__in=history_items.values('order_id'))

    def _allocation_corrections(self):
        # Evaluate only mismatches in the selected cohort, including all its lines
        # before applying entity filters. Standard balanced orders stay SQL-only.
        mismatches=bounded(Order.objects.filter(pk__in=self.orders.values('pk')).annotate(line_sum=Sum('items__line_total')).filter(~Q(line_sum=F('total_amount'))|Q(line_sum__isnull=True)).values('id','total_amount','currency'),getattr(settings,'ANALYTICS_P2_MAX_ALLOCATIONS',1000),'Allocation')
        if not mismatches:return {}
        ids=[r['id'] for r in mismatches]
        raw=bounded(OrderItem.objects.filter(order_id__in=ids).order_by('pk').values('id','order_id','line_total'),getattr(settings,'ANALYTICS_P2_MAX_CORRECTION_LINES',50000),'Allocation qatorlari')
        groups=defaultdict(list)
        for row in raw:groups[row['order_id']].append(SimpleNamespace(pk=row['id'],line_total=row['line_total']))
        result={}
        for order in mismatches:
            try:allocated=allocate_amount(order['total_amount'],groups[order['id']])
            except ValueError as exc:raise ReportLimit('INCONSISTENT_ORDER_TOTAL') from exc
            for line in groups[order['id']]:result[line.pk]=normalize_decimal(allocated[line.pk]-line.line_total,order['currency'])
        return result

    def grouped(self,fields,items=None):
        items=items if items is not None else self.items
        rows=bounded(items.order_by().values(*fields).annotate(orders=Count('order_id',distinct=True),buyers=Count('order__customer_id',distinct=True),amount=Sum(amount_expr('line_total','order__currency')),units=Sum('quantity'),last_order_at=Max('order__created_at')),getattr(settings,'ANALYTICS_P2_MAX_GROUPS',100000),'Savdo guruhlari')
        if self.corrections:
            deltas=defaultdict(lambda:ZERO)
            for row in items.filter(pk__in=self.corrections).values('pk',*fields):deltas[tuple(row[k] for k in fields)]+=self.corrections[row['pk']]
            for row in rows:row['amount']+=deltas[tuple(row[k] for k in fields)]
        for row in rows:row['amount']=row['amount'].quantize(Decimal('0.01'))
        return rows

    def amount(self,orders,items):
        if not self.scoped:return orders.aggregate(v=Sum(amount_expr('total_amount','currency')))['v'] or ZERO
        value=items.aggregate(v=Sum(amount_expr('line_total','order__currency')))['v'] or ZERO
        if self.corrections:value+=sum((self.corrections[r] for r in items.filter(pk__in=self.corrections).values_list('pk',flat=True)),ZERO)
        return value

    def summary(self):
        status_rows=list(self.orders.order_by().values('status').annotate(orders=Count('pk'),buyers=Count('customer_id',distinct=True),amount=Sum(amount_expr('total_amount','currency'))))
        line_rows={r['order__status']:r for r in self.grouped(['order__status'])}
        if self.scoped:
            for row in status_rows:row['amount']=line_rows.get(row['status'],{}).get('amount',ZERO)
        def combine(rows,buyers):
            count=sum(r['orders'] for r in rows);amount=sum((r['amount'] for r in rows),ZERO).quantize(Decimal('0.01'))
            return {'orders':count,'amount':amount,'buyers':buyers,'average_check':round(amount/count,2) if count else None,'units':sum(line_rows.get(r['status'],{}).get('units',0) for r in rows)}
        result={}
        for name,status in [('created',None),('cancelled','cancelled'),('non_cancelled','!cancelled'),('completed','completed')]:
            rows=[r for r in status_rows if not status or (r['status']!=status[1:] if status.startswith('!') else r['status']==status)]
            qs=self.orders
            if status:qs=qs.exclude(status=status[1:]) if status.startswith('!') else qs.filter(status=status)
            result[name]=combine(rows,qs.values('customer_id').distinct().count())
        channel_rows=list(self.orders.order_by().values('verified').annotate(orders=Count('pk'),amount=Sum(amount_expr('total_amount','currency'))))
        if self.scoped:
            channel_amounts={r['verified_line']:r['amount'] for r in self.grouped(['verified_line'],self.items.annotate(verified_line=Exists(AnalyticsOrderLink.objects.filter(order_id=OuterRef('order_id')))))}
            for row in channel_rows:row['amount']=channel_amounts.get(row['verified'],ZERO)
        result['channels']=[{'channel':'miniapp_verified' if r['verified'] else 'unknown','orders':r['orders'],'amount':r['amount'].quantize(Decimal('0.01'))} for r in channel_rows]
        result['statuses']=[{'status':status,'count':next((r['orders'] for r in status_rows if r['status']==status),0),'amount':next((r['amount'] for r in status_rows if r['status']==status),ZERO)} for status in STATUSES]
        return result

    def customer_summary(self):
        buyers=self.orders.exclude(status='cancelled').values('customer_id')
        visible=self.customers
        # Entity filters define a historical buyer population, never today's
        # customer branch. Registration totals without these use permitted roster.
        if self.f.branch or self.f.product or self.f.category:visible=visible.filter(pk__in=buyers)
        prior=self.history.filter(created_at__lt=self.f.start).values('customer_id')
        return {'registered_total':visible.filter(created_at__lt=self.end).count(),'registered_new':visible.filter(created_at__gte=self.f.start,created_at__lt=self.end).count(),'ordering_customers':buyers.distinct().count(),'first_time_buyers':buyers.exclude(customer_id__in=prior).distinct().count(),'returning_buyers':buyers.filter(customer_id__in=prior).distinct().count(),'repeat_buyers_in_period':self.orders.exclude(status='cancelled').order_by().values('customer_id').annotate(n=Count('pk')).filter(n__gte=2).count(),'not_ordering_customers':visible.exclude(pk__in=buyers).count()}

    def daily(self):
        orders=self.orders.exclude(status='cancelled').annotate(day=TruncDate('created_at',tzinfo=timezone.get_current_timezone()))
        counts={r['day']:r for r in orders.order_by().values('day').annotate(orders=Count('pk'),amount=Sum(amount_expr('total_amount','currency')))}
        if self.scoped:
            groups=self.grouped(['day'],self.items.exclude(order__status='cancelled').annotate(day=TruncDate('order__created_at',tzinfo=timezone.get_current_timezone())))
            counts={r['day']:r for r in groups}
        rows=[];day=self.f.start.date()
        while day<=timezone.localtime(self.end-timedelta(microseconds=1)).date():
            row=counts.get(day,{})
            rows.append({'label':day.isoformat(),'orders':row.get('orders',0),'amount':row.get('amount',ZERO).quantize(Decimal('0.01'))});day+=timedelta(days=1)
        return rows

    def rows(self,tab):
        items=self.items.exclude(order__status='cancelled')
        field={'customers':'order__customer_id','products':'product_sap_id','branches':'store_code','categories':'product_sap_id'}[tab]
        # Categories aggregate leaves in SQL, then roll up actual parent chains.
        raw=self.grouped([field],items)
        names={}
        if tab=='products':
            names={r['sap_id']:r['name'] for r in self.catalog.filter(sap_id__in=[r[field] for r in raw]).values('sap_id','name')}
            for r in items.order_by().values('product_sap_id').annotate(name=Max('product_name')):names.setdefault(r['product_sap_id'],r['name'])
        if tab=='branches':names={r['store_code']:r['name'] for r in items.order_by().values('store_code').annotate(name=Max('store_name'))}
        if tab=='customers':
            last_purchases=dict(self.historical.order_by().values('customer_id').annotate(last=Max('created_at')).values_list('customer_id','last'))
            for row in raw:row['last_order_at']=last_purchases.get(row[field])
            existing={r[field] for r in raw}
            visible=self.customers
            if self.f.branch or self.f.product or self.f.category:visible=visible.filter(pk__in=existing)
            raw += [{field:pk,'orders':0,'buyers':0,'amount':ZERO,'units':0,'last_order_at':last_purchases.get(pk)} for pk in bounded(visible.exclude(pk__in=existing).values_list('pk',flat=True),getattr(settings,'ANALYTICS_P2_MAX_GROUPS',100000),'Mijozlar ro‘yxati')]
        if tab=='categories':return self.category_rows(items)
        completed={r[field]:r['units'] for r in self.grouped([field],items.filter(order__status='completed'))}
        return [{'id':r[field] or '__unknown','name':names.get(r[field],str(r[field])),'orders':r['orders'],'buyers':r['buyers'],'amount':r['amount'],'units':r['units'],'units_sold':completed.get(r[field],0),'average_check':round(r['amount']/r['orders'],2) if r['orders'] else None,'last_order_at':r['last_order_at']} for r in raw]

    def category_rows(self,items):
        current=dict(bounded(self.catalog.values_list('sap_id','category_id'),getattr(settings,'ANALYTICS_P2_MAX_GROUPS',100000),'Katalog'));groups=defaultdict(set)
        for sku,cat in current.items():
            for ancestor in self.paths.get(cat,[]):groups[ancestor].add(sku)
        # Batch rolled up distinct orders/buyers using bounded compact memberships;
        # no customer names and no monetary cartesian joins. Unknown stays visible.
        raw=self.grouped(['product_sap_id'],items);sums=defaultdict(lambda:{'amount':ZERO,'units':0,'units_sold':0})
        completed={r['product_sap_id']:r['units'] for r in self.grouped(['product_sap_id'],items.filter(order__status='completed'))}
        memberships=bounded(items.order_by().values('product_sap_id','order_id','order__customer_id').distinct(),getattr(settings,'ANALYTICS_P2_MAX_MEMBERSHIPS',100000),'Kategoriya a’zoliklari')
        orders=defaultdict(set);buyers=defaultdict(set)
        for r in raw:
            for key in self.paths.get(current.get(r['product_sap_id']),['__unknown']):
                sums[key]['amount']+=r['amount'];sums[key]['units']+=r['units'];sums[key]['units_sold']+=completed.get(r['product_sap_id'],0)
        for r in memberships:
            for key in self.paths.get(current.get(r['product_sap_id']),['__unknown']):orders[key].add(r['order_id']);buyers[key].add(r['order__customer_id'])
        total=self.amount(self.orders.exclude(status='cancelled'),items)
        return [{'id':key,'name':self.categories.get(key,{}).get('name','Noma’lum kategoriya'),'hierarchy':' › '.join(self.categories[k]['name'] for k in self.paths.get(key,[])) or 'Noma’lum kategoriya','orders':len(orders[key]),'buyers':len(buyers[key]),**v,'share':percent(v['amount'],total)} for key,v in sums.items()]

    def order_history(self,page=1,size=25,q='',sort='-created_at'):
        orders=self.orders.exclude(status='cancelled')
        if q:orders=orders.filter(order_number__icontains=q)
        if sort not in ['created_at','-created_at','total_amount','-total_amount','status','-status','order_number','-order_number']:raise InvalidFilter('Noto‘g‘ri buyurtma saralashi.')
        count=orders.count();pages=max(1,(count+size-1)//size);page=min(page,pages)
        rows=list(orders.order_by(sort,'pk').values('id','order_number','status','created_at','total_amount','currency')[(page-1)*size:page*size])
        scoped_amounts={r['order_id']:r['amount'] for r in self.grouped(['order_id'],self.items.filter(order_id__in=[r['id'] for r in rows]))} if self.scoped else {}
        for r in rows:
            r['total_amount']=normalize_decimal(r['total_amount'],r['currency'])
            if self.scoped:r['total_amount']=scoped_amounts.get(r['id'],ZERO)
        return {'results':rows,'count':count,'pages':pages,'page':page}


def readonly_report(view):
    """One repeatable read snapshot per response; never inherits production writes."""
    from functools import wraps
    from django.db import connection, transaction
    @wraps(view)
    def wrapped(*args,**kwargs):
        outer=connection.in_atomic_block
        with transaction.atomic():
            if connection.vendor=='postgresql' and not outer:
                with connection.cursor() as cursor:
                    cursor.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY')
                    cursor.execute("SET LOCAL statement_timeout='5000ms'")
                    cursor.execute("SET LOCAL lock_timeout='500ms'")
            if connection.vendor=='postgresql':
                with connection.cursor() as cursor:cursor.execute('SET LOCAL jit=off')
            return view(*args,**kwargs)
    return wrapped
