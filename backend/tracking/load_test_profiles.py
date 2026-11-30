"""Recognize only reserved, synthetic production-load-test customer identities.

The raw order/admin audit remains intact. Business reports call this helper at
query roots so archived/cancelled test records cannot distort customer cohorts.
"""
from django.db.models import Q

PREFIX = 'LOADTEST50-'
TELEGRAM_ID_MIN = 9000000000000
TELEGRAM_ID_MAX = 9000001000000


def load_test_profile_query(customer_path='customer'):
    prefix = customer_path + '__' if customer_path else ''
    return Q(**{
        prefix + 'sap_id__startswith': PREFIX,
        prefix + 'telegram_id__gte': TELEGRAM_ID_MIN,
        prefix + 'telegram_id__lt': TELEGRAM_ID_MAX,
    })


def exclude_load_test_profiles(queryset, customer_path='customer'):
    return queryset.exclude(load_test_profile_query(customer_path))


def is_load_test_profile(customer):
    return (str(getattr(customer, 'sap_id', '')).startswith(PREFIX)
            and TELEGRAM_ID_MIN <= int(getattr(customer, 'telegram_id', 0) or 0) < TELEGRAM_ID_MAX)
