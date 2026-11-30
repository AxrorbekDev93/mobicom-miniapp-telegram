from core.currency import amount_expr
"""Trusted entry events and commercial allocations; never consumes legacy caller meta."""
from datetime import timedelta, datetime, time
from zoneinfo import ZoneInfo
from customers.models import Customer
from decimal import Decimal, ROUND_HALF_UP
from django.conf import settings
from django.db import transaction
from django.db.models import Q, Count, Sum
from django.utils import timezone
from products.models import ProductVariant
from .models import EntryPromotion, MiniAppEvent, CartPromotionAllocation, OrderPromotionAllocation

PREFIX = 'entry_promotion_'
BEHAVIOR = {'claim', 'impression', 'click', 'close', 'product_view'}


def window_seconds():
    # Approved V2 business default: click → new attribution, 30 minutes.
    value = getattr(settings, 'ENTRY_PROMOTION_ATTRIBUTION_SECONDS', 30 * 60)
    return value if type(value) is int and 1 <= value <= 86400 else None


def scheduled(qs=None):
    now = timezone.now()
    return (qs if qs is not None else EntryPromotion.objects.all()).filter(archived_at__isnull=True, is_active=True, starts_at__lte=now, ends_at__gt=now)


def matches(promotion, product):
    if not product.is_active: return False
    if promotion.destination_type == 'category':
        return promotion.category.is_active and product.category_id == promotion.category_id
    if product.pk == promotion.product_id: return True
    return ProductVariant.objects.filter(parent_id=promotion.product_id, variant=product, is_active=True, parent__is_active=True).exists()


def destination_ready(promotion, customer):
    if promotion.destination_type == 'category':
        return bool(promotion.category_id and promotion.category.is_active)
    product = promotion.product
    if not product or not product.is_active: return False
    # Use the authoritative, read-only detail selector, including customer stock,
    # exact-SKU landing policy. No second readiness rule.
    from products.views import ProductDetailAPIView
    from types import SimpleNamespace
    response = ProductDetailAPIView().get(SimpleNamespace(telegram_id=customer.telegram_id, GET={"exact": "1"}, build_absolute_uri=lambda value: value), product.sap_id)
    return response.status_code == 200


CLAIM_SECONDS = 15
TASHKENT = ZoneInfo('Asia/Tashkent')


def day_bounds(now):
    day = now.astimezone(TASHKENT).date()
    return datetime.combine(day, time.min, TASHKENT), datetime.combine(day + timedelta(days=1), time.min, TASHKENT)


def daily_events(customer, promotion, now):
    start, end = day_bounds(now)
    # Existing historical impressions count unchanged. Pending leases count only
    # while live and disappear from analytics when never displayed.
    return MiniAppEvent.objects.filter(customer=customer, promotion=promotion).filter(
        Q(event_type=PREFIX+'impression', created_at__gte=start, created_at__lt=end) |
        Q(event_type=PREFIX+'claim', created_at__gt=now-timedelta(seconds=CLAIM_SECONDS)))


def below_limit(customer, promotion, now):
    return promotion.daily_impression_limit == 0 or daily_events(customer, promotion, now).count() < promotion.daily_impression_limit


def current_promotion(customer):
    now = timezone.now()
    for promotion in scheduled().select_related('product', 'category').order_by('-priority', '-id').iterator():
        if promotion.image and below_limit(customer, promotion, now) and destination_ready(promotion, customer): return promotion
    return None


@transaction.atomic
def record_behavior(customer, promotion, session_id, kind, *, reason='', product=None):
    if kind not in BEHAVIOR: raise ValueError('INVALID_EVENT')
    key = dict(promotion=promotion, customer=customer, session_id=session_id)
    if kind in ('claim', 'impression'):
        # Serialize all claims for a real customer, including different sessions.
        Customer.objects.select_for_update().get(pk=customer.pk)
        promotion = EntryPromotion.objects.select_related('product', 'category').get(pk=promotion.pk)
        now = timezone.now()
        existing = MiniAppEvent.objects.filter(**key, event_type=PREFIX+'impression').first()
        if existing:
            if kind == 'claim': raise ValueError('ALREADY_SHOWN')
            return existing, False
        if not scheduled(EntryPromotion.objects.filter(pk=promotion.pk)).exists() or not destination_ready(promotion, customer):
            raise ValueError('PROMOTION_INACTIVE')
        lease = MiniAppEvent.objects.filter(**key, event_type=PREFIX+'claim').first()
        if lease:
            if lease.created_at <= now-timedelta(seconds=CLAIM_SECONDS): raise ValueError('CLAIM_EXPIRED')
            if kind == 'claim': return lease, False
            # Confirm only after the client paints. A lease is not an impression.
            # Across midnight, recheck the new day's impressions under the lock.
            others = daily_events(customer, promotion, now).exclude(pk=lease.pk).count()
            if promotion.daily_impression_limit and others >= promotion.daily_impression_limit: raise ValueError('DAILY_LIMIT')
            lease.event_type = PREFIX+'impression'
            lease.created_at = now
            lease.save(update_fields=['event_type', 'created_at'])
            return lease, True
        if not below_limit(customer, promotion, now): raise ValueError('DAILY_LIMIT')
        # Legacy clients may still send a visible impression directly; enforce
        # the same atomic cap, without inventing impressions during GET.
        return MiniAppEvent.objects.create(**key, event_type=PREFIX+kind, meta={'source':'entry_promotion'}), True
    if not MiniAppEvent.objects.filter(**key, event_type=PREFIX+'impression').exists():
        raise ValueError('IMPRESSION_REQUIRED')
    if kind == 'product_view':
        if not product or not matches(promotion, product) or not MiniAppEvent.objects.filter(**key, event_type=PREFIX+'click').exists():
            raise ValueError('INVALID_DESTINATION')
    meta = {'source': 'entry_promotion'}
    if kind == 'close': meta['reason'] = reason
    return MiniAppEvent.objects.get_or_create(**key, event_type=PREFIX+kind,
        product_sap_id=product.sap_id if kind == 'product_view' else '', defaults={'meta': meta})


def validated_click(customer, context):
    if not isinstance(context, dict) or set(context) != {'click_id', 'session_id'}: return None
    if type(context['click_id']) is not int or not isinstance(context['session_id'], str): return None
    seconds = window_seconds()
    if not seconds: return None
    return MiniAppEvent.objects.select_related('promotion__product', 'promotion__category').filter(
        pk=context['click_id'], customer=customer, session_id=context['session_id'], promotion__isnull=False,
        event_type=PREFIX+'click', created_at__gt=timezone.now()-timedelta(seconds=seconds)).first()


def allocate_add(customer, item, delta, context):
    click = validated_click(customer, context)
    if not click or not matches(click.promotion, item.product): return
    row, _ = CartPromotionAllocation.objects.get_or_create(cart_item=item, click=click, defaults={'quantity': delta})
    if not _: row.quantity += delta; row.save(update_fields=['quantity'])
    MiniAppEvent.objects.create(promotion=click.promotion, customer=customer, session_id=click.session_id,
        event_type=PREFIX+'add_to_cart', product_sap_id=item.product.sap_id,
        meta={'source': 'entry_promotion', 'quantity': delta, 'source_type': item.source_type})


def update_allocations(item, previous_quantity):
    """Called under the existing customer/cart lock, in the cart transaction.

    A = sum credited units, U = previous_quantity - A (uncredited units).
    Decrease d: A' = max(0, A - d), U' = min(U, final quantity).
    Increase d: credit d to the latest valid existing click, otherwise U grows.
    Never resurrect a removed allocation or turn old uncredited units into credit.
    """
    rows = list(item.promotion_allocations.select_related('click').order_by('-click__created_at', '-id'))
    delta = item.quantity - previous_quantity
    if delta > 0:
        for row in rows:
            click = validated_click(item.cart.customer, {'click_id': row.click_id, 'session_id': row.click.session_id})
            if click and matches(click.promotion, item.product):
                row.quantity += delta
                row.save(update_fields=['quantity'])
                break
    elif delta < 0:
        remaining = -delta
        for row in rows:
            take = min(remaining, row.quantity)
            row.quantity -= take
            remaining -= take
            if row.quantity: row.save(update_fields=['quantity'])
            else: row.delete()
            if not remaining: break


def transfer_to_order(cart_item, order_item):
    remaining = order_item.quantity
    allocated_quantity = 0
    allocated_revenue = Decimal('0.00')
    for row in cart_item.promotion_allocations.order_by('id'):
        qty = min(row.quantity, remaining)
        if qty <= 0: break
        allocated_quantity += qty
        total_revenue = (order_item.line_total * Decimal(allocated_quantity) / Decimal(order_item.quantity)).quantize(Decimal('.01'), rounding=ROUND_HALF_UP)
        OrderPromotionAllocation.objects.create(order_item=order_item, click=row.click, quantity=qty,
            revenue=total_revenue - allocated_revenue)
        allocated_revenue = total_revenue
        remaining -= qty


def metrics(promotions):
    """Three grouped queries for any admin page, not per-row aggregates."""
    ids = [p.pk for p in promotions]
    result = {pk: dict(impressions=0, clicks=0, closes=0, views=0, add_actions=0, orders=0, completed_orders=0, quantity=0, completed_quantity=0, revenue=Decimal(0), completed_revenue=Decimal(0)) for pk in ids}
    mapping = {'impression':'impressions','click':'clicks','close':'closes','product_view':'views','add_to_cart':'add_actions'}
    for row in MiniAppEvent.objects.filter(promotion_id__in=ids).values('promotion_id','event_type').annotate(n=Count('id')):
        key = mapping.get(row['event_type'].removeprefix(PREFIX))
        if key: result[row['promotion_id']][key] = row['n']
    allocations = OrderPromotionAllocation.objects.filter(click__promotion_id__in=ids)
    for completed in [False, True]:
        qs = allocations.filter(order_item__order__status='completed') if completed else allocations
        for row in qs.values('click__promotion_id').annotate(orders=Count('order_item__order_id',distinct=True), quantity=Sum('quantity'), revenue=Sum(amount_expr('revenue','order_item__order__currency'))):
            target = result[row['click__promotion_id']]
            for key in ['orders','quantity','revenue']:
                target[('completed_'+key) if completed else key] = row[key]
    for data in result.values():
        data.update(ctr=percent(data['clicks'],data['impressions']), cart_conversion=percent(data['add_actions'],data['clicks']), order_conversion=percent(data['orders'],data['clicks']), completed_conversion=percent(data['completed_orders'],data['clicks']))
    return result


def percent(n, d):
    return round(n*100/d, 2) if d else 0
