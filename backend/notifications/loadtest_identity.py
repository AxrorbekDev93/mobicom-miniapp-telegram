"""Narrow identity for the owner-authorized, temporary 50-session production test."""
TEST_SAP_PREFIX = 'LOADTEST50-'
TEST_TELEGRAM_MIN = 9000000000000
TEST_TELEGRAM_MAX = 9000001000000


def is_loadtest_customer(customer):
    if customer is None or not str(getattr(customer, 'sap_id', '')).startswith(TEST_SAP_PREFIX):
        return False
    identity = getattr(customer, 'telegram_id', None)
    return type(identity) is int and TEST_TELEGRAM_MIN <= identity < TEST_TELEGRAM_MAX


def is_loadtest_order(order):
    return is_loadtest_customer(getattr(order, 'customer', None))
