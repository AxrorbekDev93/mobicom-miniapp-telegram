from decimal import Decimal


def format_money(value):
    text = format(Decimal(str(value)), ',.2f')
    whole, fraction = text.split('.')
    return whole.replace(',', ' ') + (',' + fraction.rstrip('0') if fraction != '00' else '')
