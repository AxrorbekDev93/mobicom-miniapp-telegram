from django.core.exceptions import ValidationError
from core.currency import display, convert,price_display,default_currency,label
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from django import template
register = template.Library()
MISSING = 'Ma’lumot mavjud emas'

@register.filter
def known(value):
    return MISSING if value is None or value == '' else value

@register.filter
def money(value,currency=None):
    if value is None: return MISSING
    try: return display(convert(value,currency) if currency else value)
    except (InvalidOperation, ValueError, ValidationError): return MISSING


@register.filter
def unitmoney(value,currency=None):
    if value is None:return MISSING
    try:return price_display(value,currency or default_currency())+' '+label()
    except (InvalidOperation,ValueError,ValidationError):return MISSING

@register.filter
def qty(value):
    if value is None: return MISSING
    try:
        d = Decimal(str(value))
        return f'{d:,.3f}'.rstrip('0').rstrip('.').replace(',', ' ').replace('.', ',')
    except (InvalidOperation, ValueError, ValidationError): return MISSING

@register.filter
def status_label(value):
    return {'unchanged':'O‘zgarishsiz','changed':'O‘zgartirilgan','cancelled':'Bekor qilingan','manual':'Manual review'}.get(value, value)

@register.filter
def change_label(value):
    return {'removed':'Olib tashlangan','reduced':'Kamaytirilgan','increased':'Ko‘paytirilgan original',
            'added':'Qo‘shilgan','unchanged':'O‘zgarmagan'}.get(value, value)

@register.filter
def stamp(value):
    from datetime import datetime
    from django.utils import timezone
    if not value: return MISSING
    try:
        dt = value if isinstance(value, datetime) else datetime.fromisoformat(str(value))
        if timezone.is_naive(dt):
            from datetime import timezone as dt_timezone
            dt = dt.replace(tzinfo=dt_timezone.utc)
        return timezone.localtime(dt).strftime('%d.%m.%Y %H:%M')
    except (ValueError, TypeError): return MISSING

@register.filter
def evidence_json(value):
    import json
    return json.dumps(value,ensure_ascii=False,indent=2,default=str)
