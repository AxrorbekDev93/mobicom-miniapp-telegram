from django import template
from core.currency import label, convert, ledger_amount

register = template.Library()


@register.simple_tag
def money_unit():
    return label()


@register.filter
def base_money(value, currency):
    return f'{convert(value or 0,currency):,.2f}'.replace(',',' ')


@register.filter
def wallet_amount(entry):
    return f'{ledger_amount(entry):,.2f}'.replace(',',' ')


@register.filter
def wallet_value(entry):
    return format(ledger_amount(entry),'f')


@register.filter
def base_value(value,currency):
    return format(convert(value or 0,currency),'f')
