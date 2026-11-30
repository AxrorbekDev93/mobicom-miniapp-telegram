"""Cart-level discounts. No external integrations and no balance/stock mutations."""
from decimal import Decimal, ROUND_DOWN
from django.utils import timezone
from cart.services import CartValidationError
from loyalty.services import money, ZERO
from .models import PromoCode, PromoUsage

MESSAGES = {
    'PROMO_NOT_FOUND': 'Promokod topilmadi', 'PROMO_EXPIRED': 'Promokod muddati tugagan',
    'PROMO_FUTURE': 'Promokod hali faol emas', 'PROMO_INACTIVE': 'Promokod faol emas',
    'PROMO_CUSTOMER': 'Bu promokod siz uchun mavjud emas', 'PROMO_STORE': 'Bu do‘konda amal qilmaydi',
    'PROMO_MINIMUM': 'Minimal buyurtma summasi yetarli emas', 'PROMO_LIMIT': 'Foydalanish limiti tugagan',
    'PROMO_EMPTY': 'Savat bo‘sh', 'PROMO_INVALID': 'Promokod noto‘g‘ri',
}

class PromoError(CartValidationError):
    def response(self):
        return {**super().response(), 'message': MESSAGES.get(self.code, 'Promokodni tekshiring')}


def normalize(code):
    if not isinstance(code, str) or len(code.strip()) > 64:
        raise PromoError('PROMO_INVALID')
    return code.strip().upper()


def apply(customer, items, rows, code, *, strict=False):
    if not code:
        return None
    code = normalize(code)
    try:
        # Checkout holds Customer/Cart/Stock locks first. Promo lock serializes global limits.
        qs = PromoCode.objects.select_for_update() if strict else PromoCode.objects
        promo = qs.filter(code=code).first()
        if not promo: raise PromoError('PROMO_NOT_FOUND')
        now = timezone.now()
        if not promo.active: raise PromoError('PROMO_INACTIVE')
        from core.currency import default_currency
        if promo.currency != default_currency(): raise PromoError('PROMO_INACTIVE')
        if now < promo.valid_from: raise PromoError('PROMO_FUTURE')
        if now >= promo.valid_until: raise PromoError('PROMO_EXPIRED')
        if promo.audience == 'customers' and not promo.customers.filter(pk=customer.pk).exists(): raise PromoError('PROMO_CUSTOMER')
        usages = promo.usages.filter(status='used')
        if promo.global_usage_limit is not None and usages.count() >= promo.global_usage_limit: raise PromoError('PROMO_LIMIT')
        if promo.per_customer_limit is not None and usages.filter(customer=customer).count() >= promo.per_customer_limit: raise PromoError('PROMO_LIMIT')
        stores = set(promo.stores.values_list('pk', flat=True)) if promo.scope == 'stores' else None
        eligible = [(i, r) for i, r in zip(items, rows) if stores is None or i.store_id in stores]
        if not items: raise PromoError('PROMO_EMPTY')
        if not eligible: raise PromoError('PROMO_STORE')
        base = sum((money(r['line_total']) for _, r in eligible), ZERO)
        if base < (promo.minimum_order_amount or ZERO): raise PromoError('PROMO_MINIMUM')
        discount = money(base * promo.value / 100) if promo.discount_type == 'percent' else promo.value
        if promo.maximum_discount_amount is not None: discount = min(discount, promo.maximum_discount_amount)
        discount = min(base, discount)
        # Floor proportional shares, then allocate residual cents only within line capacity.
        shares = [(discount * money(row['line_total']) / base).quantize(Decimal('.01'), rounding=ROUND_DOWN) if base else ZERO for _, row in eligible]
        remainder = discount-sum(shares, ZERO)
        for n, (_, row) in enumerate(eligible):
            extra = min(remainder, money(row['line_total'])-shares[n])
            shares[n] += extra
            remainder -= extra
        for (_, row), share in zip(eligible, shares):
            line = money(row['line_total'])
            row['amount_before_promo'] = line
            row['promo_discount'] = share
            row['line_total'] = line-share
        return {'id': promo.pk, 'code': code, 'type': promo.discount_type, 'value': str(promo.value), 'applied': discount > ZERO, 'discount_amount': str(discount), 'eligible_amount': str(base), 'message': 'Promokod qo‘llandi'}
    except PromoError as exc:
        if strict: raise
        return {'code': code, 'applied': False, 'discount_amount': '0.00', 'error': exc.code, 'message': MESSAGES[exc.code]}


def commit(order, snapshot):
    if snapshot and snapshot['applied']:
        PromoUsage.objects.create(promo_id=snapshot['id'], customer_id=order.customer_id, order=order, discount_amount=snapshot['discount_amount'])


def release(order):
    if order.status != order.STATUS_CANCELLED: return
    usage = PromoUsage.objects.filter(order=order).first()
    if usage:
        PromoCode.objects.select_for_update().get(pk=usage.promo_id)
        PromoUsage.objects.filter(pk=usage.pk, status='used').update(status='released', released_at=timezone.now())
