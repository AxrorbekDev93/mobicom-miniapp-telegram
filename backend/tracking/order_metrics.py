from core.currency import amount_expr
"""Sales metrics read authoritative orders, without mutating pricing/status/stock."""
from decimal import Decimal
from django.db import transaction
from django.db.models import Count, Sum, Q, Exists, OuterRef
from django.utils import timezone
from .models import AnalyticsOrderLink, AnalyticsSaleLine, MiniAppSession
from .ingestion import session_prefix

@transaction.atomic
def link_miniapp_order(order, client_session_id=''):
    # Endpoint-created provenance. An idempotency replay never reassigns an order.
    existing = AnalyticsOrderLink.objects.filter(order=order).first()
    if existing: return existing
    session = None
    if client_session_id and len(client_session_id) <= 128:
        candidates = MiniAppSession.objects.filter(customer_id=order.customer_id,
            started_at__lte=order.created_at, last_seen_at__gte=order.created_at-timezone.timedelta(minutes=30))
        session = candidates.filter(session_id=client_session_id).first()
        if session is None:
            session = candidates.filter(Q(session_id__startswith=session_prefix(order.customer, client_session_id, 3))|Q(session_id__startswith=session_prefix(order.customer, client_session_id, 2))).order_by('-last_seen_at').first()
    link, created = AnalyticsOrderLink.objects.get_or_create(order=order, defaults={'session': session, 'schema_version': 3, 'customer_branch_code': order.customer.store_code, 'customer_branch_name': order.customer.store_name})
    if created:
        from .dimensions import allocate_amount, category_snapshot
        from products.models import Product
        lines = list(order.items.order_by('pk'))
        amounts = allocate_amount(order.total_amount, lines)
        products = dict(Product.objects.filter(sap_id__in=[line.product_sap_id for line in lines]).values_list('sap_id', 'category_id'))
        snapshots = {category:category_snapshot(category) for category in set(products.values())}
        AnalyticsSaleLine.objects.bulk_create([AnalyticsSaleLine(link=link, order_item=line,
            sap_id=line.product_sap_id, product_name=line.product_name, branch_code=line.store_code,
            branch_name=line.store_name, stock_source=line.stock_store_code, quantity=line.quantity,
            amount=amounts[line.pk], category_path=snapshots.get(products.get(line.product_sap_id),([],{}))[0],
            category_labels=snapshots.get(products.get(line.product_sap_id),([],{}))[1]) for line in lines])
    from .assistant_attribution import attribute_order
    attribute_order(order)
    return link


def order_summary(orders):
    """total_amount is the saved post-discount merchandise total; never reprice."""
    result = orders.aggregate(total=Count('pk'), amount=Sum(amount_expr('total_amount','currency')),
        confirmed=Count('pk', filter=Q(status='confirmed')),
        cancelled=Count('pk', filter=Q(status='cancelled')),
        completed=Count('pk', filter=Q(status='completed')),
        new=Count('pk', filter=Q(status='new')),
        processing=Count('pk', filter=Q(status='processing')),
        shipped=Count('pk', filter=Q(status='shipped')),
        cancelled_amount=Sum(amount_expr('total_amount','currency'), filter=Q(status='cancelled')),
        completed_amount=Sum(amount_expr('total_amount','currency'), filter=Q(status='completed')))
    for key in ['amount', 'cancelled_amount', 'completed_amount']:
        result[key] = result[key] or Decimal('0')
    result['average'] = (result['amount']/result['total']).quantize(Decimal('.01')) if result['total'] else Decimal('0')
    # Cashback is a payment instrument, not a merchandise discount. Saved payable
    # is intentionally not added/subtracted again from Order.total_amount.
    return result


def linked_orders(orders):
    return orders.filter(Exists(AnalyticsOrderLink.objects.filter(order_id=OuterRef('pk'))))
