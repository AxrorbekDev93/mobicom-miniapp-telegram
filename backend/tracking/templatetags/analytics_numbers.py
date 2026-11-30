from datetime import datetime
from decimal import Decimal
from django import template
from django.utils import timezone
register=template.Library()
@register.filter
def a2number(value):
    if value is None:return '—'
    if isinstance(value,datetime):return timezone.localtime(value).strftime('%d.%m.%Y %H:%M')
    if isinstance(value,(int,float,Decimal)):
        return f'{value:,.2f}'.rstrip('0').rstrip('.').replace(',',' ').replace('.',',')
    return str(value)
