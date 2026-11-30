"""Restore frozen entitlements, never recalculate order prices or cashback policy."""
from decimal import Decimal, InvalidOperation
from django.utils import timezone
from customers.models import FirstPurchaseProgress, FirstPurchaseUsage
from customers.first_purchases import progress_for, MAX_USES
from loyalty.models import OrderCashback, LoyaltyLedger
from sales.models import PromoCode, PromoUsage


def restore_finance(order):
    from .restoration import RestoreConflict
    record = OrderCashback.objects.select_for_update().filter(order=order).first()
    ledger = list(LoyaltyLedger.objects.filter(order=order).order_by('pk').values())
    # Unrelated, immutable manual ADJUSTMENTs are preserved. An unresolved
    # monetary redemption/earning needs reconciliation, never a blind replay.
    try:
        spent = Decimal(str(record.snapshot.get('cashback_spent', 0))) if record else Decimal(0)
    except (InvalidOperation, TypeError, ValueError):
        raise RestoreConflict('CASHBACK_EVIDENCE_INVALID: Cashback dalili noto‘g‘ri.')
    if not spent.is_finite() or spent != 0 or any(e['kind'] in ('SPEND', 'EARN') for e in ledger):
        raise RestoreConflict('CASHBACK_REVIEW_REQUIRED: Pul operatsiyasini alohida solishtirish kerak.')
    evidence = {'ledger': ledger, 'cashback_before': record.snapshot if record else None}
    usage = FirstPurchaseUsage.objects.select_for_update().filter(order=order).first()
    evidence['first_purchase_before'] = dict(FirstPurchaseUsage.objects.filter(pk=usage.pk).values().get()) if usage else None
    if usage and usage.state == 'released':
        progress = FirstPurchaseProgress.objects.select_for_update().get(pk=usage.progress_id)
        current_cycle = order.pk > progress.cycle_after_order_id
        # A historical frozen benefit stays in its original cycle. It cannot
        # consume a slot in a reset cycle or turn into a newly calculated price.
        if current_cycle:
            available = progress_for(order.customer)['available_count']
            if available <= 0 or progress.used_count + progress.reserved_count >= MAX_USES:
                raise RestoreConflict('FIRST_PURCHASE_LIMIT: Chegirma o‘rni boshqa buyurtmalarda ishlatilgan. Narx o‘zgartirilmaydi.')
            progress.reserved_count += 1
            progress.save(update_fields=['reserved_count', 'updated_at'])
        usage.state = 'reserved'; usage.released_at = None
        usage.save(update_fields=['state', 'released_at'])
        evidence['first_purchase_cycle'] = 'current' if current_cycle else 'historical'
    promo_usage = PromoUsage.objects.select_for_update().filter(order=order).first()
    evidence['promo_before'] = dict(PromoUsage.objects.filter(pk=promo_usage.pk).values().get()) if promo_usage else None
    if promo_usage and promo_usage.status == 'released':
        promo = PromoCode.objects.select_for_update().get(pk=promo_usage.promo_id)
        used = promo.usages.filter(status='used')
        if ((promo.global_usage_limit is not None and used.count() >= promo.global_usage_limit) or
            (promo.per_customer_limit is not None and used.filter(customer_id=order.customer_id).count() >= promo.per_customer_limit)):
            raise RestoreConflict('PROMO_LIMIT: Promokod limiti boshqa buyurtmalarda ishlatilgan. Narx o‘zgartirilmaydi.')
        # Reinstates the original contract, including its original discount;
        # expiry does not silently replace the frozen contract with today's offer.
        promo_usage.status = 'used'; promo_usage.released_at = None
        promo_usage.save(update_fields=['status', 'released_at'])
    if record:
        record.snapshot = dict(record.snapshot, earned_state='pending')
        record.save(update_fields=['snapshot'])
    return evidence
