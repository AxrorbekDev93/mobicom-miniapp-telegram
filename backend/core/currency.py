"""Explicit money units. Display rates never change historical accounting rates."""
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from django.core.exceptions import ValidationError
from django.db.models import Case, When, F, Value, DecimalField, ExpressionWrapper
from django.db.models.functions import Round, Coalesce
from contextvars import ContextVar
from functools import wraps
from contextlib import contextmanager

CHOICES = [('UZS', 'So‘m'), ('USD', 'USD')]
CENT = Decimal('0.01')
_request_config = ContextVar('mobicom_currency_config', default=None)


def config():
    from pricing.models import CurrencyConfiguration
    scope = _request_config.get()
    if scope is None:
        return CurrencyConfiguration.objects.defer('migration_audit').get(pk=1)
    if 'value' not in scope:
        scope['value'] = CurrencyConfiguration.objects.defer('migration_audit').get(pk=1)
    return scope['value']


@contextmanager
def currency_scope():
    token = _request_config.set({})
    try:
        yield
    finally:
        _request_config.reset(token)


def currency_request(function):
    @wraps(function)
    def wrapped(*args, **kwargs):
        with currency_scope():
            return function(*args, **kwargs)
    return wrapped


def default_currency():
    return config().base_currency


def refresh_config():
    from pricing.models import CurrencyConfiguration
    value=CurrencyConfiguration.objects.defer('migration_audit').get(pk=1)
    scope=_request_config.get()
    if scope is not None:scope['value']=value
    return value


def decimal(value):
    try:
        result = Decimal(str(value))
    except (InvalidOperation, ValueError, TypeError):
        raise ValidationError('Pul qiymati noto‘g‘ri.') from None
    if not result.is_finite():
        raise ValidationError('Pul qiymati chekli son bo‘lishi kerak.')
    return result


def money(value):
    return decimal(value).quantize(CENT, rounding=ROUND_HALF_UP)


def convert(value, source, target=None, *, rate=None):
    value = decimal(value)
    target = target or default_currency()
    if source not in dict(CHOICES) or target not in dict(CHOICES):
        raise ValidationError('Valyuta noto‘g‘ri.')
    if source == target:
        return money(value)
    rate = decimal(rate if rate is not None else config().legacy_usd_uzs_rate)
    if rate <= 0:
        raise ValidationError('Tasdiqlangan Smartup kursi kerak.')
    return money(value / rate if target == 'USD' else value * rate)


def label(currency=None):
    return 'USD' if (currency or default_currency()) == 'USD' else 'so‘m'


def display(value, currency=None):
    return f'{money(value):,.2f}'.replace(',', ' ') + ' ' + label(currency)


def price_value(value, source, target=None):
    target = target or default_currency()
    if source not in dict(CHOICES) or target not in dict(CHOICES):
        raise ValidationError('Valyuta noto‘g‘ri.')
    value = decimal(value)
    if source == target:
        return value
    rate = decimal(config().legacy_usd_uzs_rate)
    if rate <= 0:
        raise ValidationError('Tasdiqlangan Smartup kursi kerak.')
    return (value/rate if target == 'USD' else value*rate).quantize(Decimal('.000001'),rounding=ROUND_HALF_UP)


def price_display(value, source):
    text = format(price_value(value,source),'f')
    return text.rstrip('0').rstrip('.') if '.' in text else text


def normalize_decimal(value, source):
    """Unrounded reporting equivalent, for sums that round only at display time."""
    value = decimal(value)
    target = default_currency()
    if source not in dict(CHOICES):
        raise ValidationError('Valyuta noto‘g‘ri.')
    if source == target:
        return value
    rate = decimal(config().legacy_usd_uzs_rate)
    if rate <= 0:
        raise ValidationError('Tasdiqlangan Smartup kursi kerak.')
    return value/rate if target == 'USD' else value*rate


def amount_expr(field='total_amount', currency_field='currency', *, target=None):
    """Normalize before aggregating; never add UZS directly to USD."""
    cfg = config()
    target = target or cfg.base_currency
    output = DecimalField(max_digits=24, decimal_places=8)
    other = 'UZS' if target == 'USD' else 'USD'
    if not cfg.activated_at:
        return F(field)
    rate = decimal(cfg.legacy_usd_uzs_rate)
    expression = F(field) / Value(rate) if target == 'USD' else F(field) * Value(rate)
    return Case(When(**{currency_field: other}, then=ExpressionWrapper(expression, output_field=output)),
                default=F(field), output_field=output)


def ledger_amount(entry, target=None):
    """Balance deltas preserve every cent across a wallet currency transition."""
    target = target or default_currency()
    if entry.currency == target:
        return money(entry.amount)
    projection = getattr(entry,'currency_conversion',None)
    if target == 'USD' and projection is not None:
        return projection.amount_usd
    return convert(entry.balance_after, entry.currency, target) - convert(entry.balance_before, entry.currency, target)


def ledger_balances(entry, target=None):
    target = target or default_currency()
    projection = getattr(entry,'currency_conversion',None) if entry.currency != target else None
    if target == 'USD' and projection is not None:
        return projection.balance_before_usd, projection.balance_after_usd
    return convert(entry.balance_before,entry.currency,target),convert(entry.balance_after,entry.currency,target)


def ledger_expr():
    cfg = config()
    if not cfg.activated_at:
        return F('amount')
    rate = Value(decimal(cfg.legacy_usd_uzs_rate))
    output = DecimalField(max_digits=24, decimal_places=2)
    return Case(When(currency='UZS', then=Coalesce(F('currency_conversion__amount_usd'),
                    Round(F('balance_after') / rate, 2) - Round(F('balance_before') / rate, 2))),
                default=F('amount'), output_field=output)


def public_config():
    cfg = config()
    return {'currency': cfg.base_currency, 'currency_label': label(cfg.base_currency),
            'usd_uzs_rate': str(cfg.display_usd_uzs_rate) if cfg.display_usd_uzs_rate else None,
            'rate_date': cfg.rate_date.isoformat() if cfg.rate_date else None,
            'rate_source': 'Smartup', 'price_version': 'usd-v1' if cfg.activated_at else 'uzs-v1'}


def present_order(data, source):
    """API views use the base unit, while immutable order storage keeps its unit."""
    target = default_currency()
    if source == target:
        return data
    original = data.get('total_amount')
    keys = {'amount', 'base_price', 'final_price', 'unit_price', 'old_price', 'new_price',
            'line_total', 'total_amount', 'final_amount', 'cashback_spent', 'cashback_to_earn', 'cashback_earned', 'credited_cashback_earned',
            'cashback_eligible_amount', 'eligible_amount', 'balance', 'redemption_limit',
            'amount_before_cashback', 'final_payable', 'subtotal', 'existing_discount',
            'amount_before_first_purchase_discount', 'final_total', 'discount_amount'}

    def visit(value):
        if isinstance(value, list):
            return [visit(v) for v in value]
        if not isinstance(value, dict):
            return value
        result = {}
        for key, item in value.items():
            monetary = key in keys or (key == 'value' and value.get('type') == 'fixed')
            if key == 'currency' and item in ('UZS','USD'):
                result[key]=target
            elif monetary and item is not None:
                unit = key in {'base_price','final_price','unit_price','old_price','new_price'}
                result[key]=str(price_value(item,source,target) if unit else convert(item,source,target))
            else:
                result[key]=visit(item)
        return result

    result = visit(data)
    result.update(currency=target, original_currency=source, original_total_amount=original)
    return result
