"""Inventory aliases only. Never use these codes for pricing, customer identity or messaging."""
STOCK_SOURCES = {"10": "55", "23": "44", "24": "44", "26": "44", "61": "44"}


def stock_store_code(code):
    code = str(code or "").strip()
    return STOCK_SOURCES.get(code, code)


def customer_stock_code(customer):
    return stock_store_code(getattr(customer, "store_code", ""))
