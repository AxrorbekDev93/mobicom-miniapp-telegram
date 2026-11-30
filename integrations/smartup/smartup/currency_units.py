"""Never compare wallet USD with an immutable old UZS contract."""
from decimal import Decimal
from core.currency import convert


def source_amount(entry,currency):
    source_currency=getattr(entry,'source_currency','')
    amount=getattr(entry,'source_amount',None)
    if amount is not None and source_currency==currency:return amount
    stored=getattr(entry,'currency','UZS')
    return entry.amount if stored==currency else convert(entry.amount,stored,currency)


def require_order_currency(order,record):
    from .errors import ValidationIssue
    expected=getattr(order,'currency','UZS')
    names={str(record.get(key,'')).strip().upper() for key in ('code','iso_code','currency_code','name')}
    known_usd=bool(names & {'USD','US DOLLAR','US DOLLARS','ДОЛЛАР США','ДОЛЛАРЫ США'})
    if (expected=='USD' and not known_usd) or (expected=='UZS' and known_usd):
        raise ValidationIssue('order_currency_mismatch',{'expected_currency':expected})
    if expected not in ('USD','UZS'):raise ValidationIssue('order_currency_unknown')
    return expected
