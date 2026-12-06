"""Reject ambiguous units and invalid prices before updating catalog values."""
import re
from decimal import Decimal, InvalidOperation
from core.currency import default_currency,refresh_config


def lock_import_currency():
    from pricing.models import CurrencyConfiguration
    # Caller holds an atomic transaction. Same lock order as the currency cutover.
    CurrencyConfiguration.objects.select_for_update().get(pk=1)
    return refresh_config().base_currency


def clean_price(value):
    if value is None or value == '':
        return Decimal(0)
    # Excel numeric cells may be returned as 1e-06. Preserve a valid numeric
    # six-decimal price without allowing exponent notation in free-form text.
    if isinstance(value,bool):
        raise ValueError('Narx raqam bo‘lishi kerak.')
    text = (format(Decimal(str(value)),'f') if isinstance(value,(int,float,Decimal)) else str(value))
    text = text.strip().replace('\u00a0','').replace(' ','').replace(',','.')
    if not re.fullmatch(r'\d+(?:\.\d{1,6})?',text):
        raise ValueError('Narx raqam bo‘lishi kerak: masalan 5.25; valyuta belgisisiz.')
    try:
        result = Decimal(text)
    except InvalidOperation:
        raise ValueError('Narx noto‘g‘ri.') from None
    if not result.is_finite() or result < 0 or result >= Decimal('1000000000000'):
        raise ValueError('Narx diapazoni noto‘g‘ri.')
    return result


def validate_currency(sheet, headers):
    currency = default_currency()
    if currency == 'USD' and 'currency' not in headers:
        raise ValueError('USD narx faylida currency ustuni va har qatorda USD qiymati kerak.')
    has_rows=False
    for number,row in enumerate(sheet.iter_rows(min_row=2,values_only=True),2):
        if any(value is not None and value != '' for value in row):
            has_rows=True
            if 'currency' in headers:
                value = str(row[headers['currency']] or '').strip().upper()
                if value != currency:
                    raise ValueError(f'{number}-qator: {currency} narx kutilgan, {value or "bo‘sh"} kelgan.')
            if currency == 'USD':
                for field in ('price_tashkent','price_navoiy','price_viloyat','old_price','new_price'):
                    if field in headers:
                        value=row[headers[field]]
                        if value is None or value == '':
                            raise ValueError(f'{number}-qator: {field} bo‘sh; narx yoki 0 ni aniq kiriting.')
                        clean_price(value)
    if not has_rows:
        raise ValueError('Faylda narx yozuvlari yo‘q.')
    return currency
