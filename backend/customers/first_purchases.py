"""First-three lifecycle. Customer row lock is the common checkout/import/status mutex."""
from django.db import transaction
from django.utils import timezone
from .models import Customer, FirstPurchaseProgress, FirstPurchaseUsage

PERCENT = 3
MAX_USES = 3


def progress_for(customer):
    from django.db.models import Q
    from orders.models import Order
    progress = FirstPurchaseProgress.objects.filter(customer=customer).first()
    successful_statuses = [Order.STATUS_CONFIRMED, Order.STATUS_PROCESSING,
                           Order.STATUS_SHIPPED, Order.STATUS_COMPLETED]
    # Existing order history counts even before promo/loyalty enrollment.
    # A consumed (completed) benefit stays consumed after a manual cancellation,
    # preserving the existing non-refundable completed-purchase policy.
    successful = Q(status__in=successful_statuses) | Q(first_purchase_usage__state='consumed')
    boundary = progress.cycle_after_order_id if progress else 0
    historical = Order.objects.filter(customer=customer, pk__gt=boundary).filter(successful).count()
    tracked = FirstPurchaseUsage.objects.filter(progress__customer=customer, order_id__gt=boundary).filter(
        Q(state='consumed') | Q(order__status__in=successful_statuses)).count()
    baseline = progress.initial_used_count if progress else 0
    # Baseline may describe the same legacy orders: never count that overlap twice.
    used = min(MAX_USES, max(historical, baseline + tracked))
    pending = FirstPurchaseUsage.objects.filter(progress__customer=customer,
        state='reserved', order__status=Order.STATUS_NEW, order_id__gt=boundary).count()
    reserved = min(MAX_USES-used, pending)
    available = MAX_USES-used-reserved
    return {'percent': PERCENT, 'max_uses': MAX_USES, 'used_count': used,
            'remaining_count': MAX_USES-used, 'reserved_count': reserved,
            'available_count': available,
            'is_active': available > 0, 'initialized': bool(progress)}



@transaction.atomic
def initialize_progress(customer, used_count):
    if type(used_count) is not int or not 0 <= used_count <= MAX_USES:
        raise ValueError('used_count must be an integer from 0 to 3')
    customer = Customer.objects.select_for_update().get(pk=customer.pk)
    progress = FirstPurchaseProgress.objects.filter(customer=customer).first()
    if progress and progress.usages.exists():
        raise ValueError('Progress already has order usage; initial import cannot overwrite it')
    progress, _ = FirstPurchaseProgress.objects.update_or_create(customer=customer, defaults={
        'initial_used_count': used_count, 'used_count': used_count, 'reserved_count': 0})
    return progress


def reserve_for_order(order, discount_amount):
    # Caller holds customer lock within order transaction; this update cannot overbook.
    if discount_amount <= 0:
        return
    progress, _ = FirstPurchaseProgress.objects.select_for_update().get_or_create(customer=order.customer)
    if progress.used_count + progress.reserved_count >= MAX_USES:
        raise ValueError('No first-purchase slots available')
    FirstPurchaseUsage.objects.create(progress=progress, order=order, discount_amount=discount_amount)
    progress.reserved_count += 1
    progress.save(update_fields=['reserved_count', 'updated_at'])


def settle_order(order):
    # Caller holds customer + order locks. An order's unique usage makes repeats no-ops.
    usage = FirstPurchaseUsage.objects.select_for_update().filter(order=order).first()
    if not usage or usage.state == 'consumed':
        return
    if usage.state == 'released':
        if order.status != order.STATUS_CANCELLED:
            raise ValueError('Cancelled promotional order cannot be reopened; create a new order')
        return
    progress = FirstPurchaseProgress.objects.select_for_update().get(pk=usage.progress_id)
    # Pre-reset orders retain their historical usage and cannot consume the new cycle.
    if order.pk <= progress.cycle_after_order_id:
        # Restored historical benefits stay outside the current cycle counters.
        if usage.state == 'reserved' and order.status in (order.STATUS_CANCELLED, order.STATUS_COMPLETED):
            usage.state = 'released' if order.status == order.STATUS_CANCELLED else 'consumed'
            if usage.state == 'released': usage.released_at = timezone.now()
            else: usage.consumed_at = timezone.now()
            usage.save(update_fields=['state', 'released_at', 'consumed_at'])
        return
    if order.status == order.STATUS_COMPLETED:
        progress.reserved_count -= 1
        progress.used_count += 1
        usage.purchase_number = progress.used_count
        usage.state, usage.consumed_at = 'consumed', timezone.now()
    elif order.status == order.STATUS_CANCELLED:
        progress.reserved_count -= 1
        usage.state, usage.released_at = 'released', timezone.now()
    else:
        return
    progress.save(update_fields=['reserved_count','used_count', 'updated_at'])
    usage.save(update_fields=['state','consumed_at','released_at','purchase_number'])


@transaction.atomic
def set_admin_baseline(customer, initial):
    """Correct only baseline; historical usages and their order snapshots never change."""
    if type(initial) is not int or not 0 <= initial <= MAX_USES:
        raise ValueError('Boshlang‘ich qiymat faqat 0–3 bo‘lishi kerak.')
    customer = Customer.objects.select_for_update().get(pk=customer.pk)
    progress = FirstPurchaseProgress.objects.select_for_update().filter(customer=customer).first()
    successful = progress.usages.filter(state='consumed', order_id__gt=progress.cycle_after_order_id).count() if progress else 0
    reserved = progress.usages.filter(state='reserved', order_id__gt=progress.cycle_after_order_id).count() if progress else 0
    if initial + successful + reserved > MAX_USES:
        raise ValueError('Boshlang‘ich + yakunlangan + band qilingan xaridlar 3 dan oshmasligi kerak.')
    old = progress.initial_used_count if progress else None
    if progress is None:
        progress = FirstPurchaseProgress(customer=customer)
    progress.initial_used_count = initial
    progress.used_count = initial + successful
    progress.reserved_count = reserved
    progress.save()
    return progress, old


@transaction.atomic
def reset_test_cycle(customer, *, note):
    """Explicit operator action only. Preserve all orders/usages; start counting future orders."""
    from django.db.models import Max
    from .models import CustomerLog
    import json
    customer = Customer.objects.select_for_update().get(pk=customer.pk)
    progress, _ = FirstPurchaseProgress.objects.select_for_update().get_or_create(customer=customer)
    old = {key: getattr(progress, key) for key in ('initial_used_count','used_count','reserved_count','cycle_after_order_id')}
    progress.cycle_after_order_id = customer.orders.aggregate(value=Max('pk'))['value'] or 0
    progress.initial_used_count = progress.used_count = progress.reserved_count = 0
    progress.save(update_fields=['cycle_after_order_id','initial_used_count','used_count','reserved_count','updated_at'])
    CustomerLog.objects.create(customer=customer, action_type='updated', field_name='first_purchase_test_cycle',
        old_value=json.dumps(old), new_value=json.dumps({key:getattr(progress,key) for key in old}), note=note)
    return progress
