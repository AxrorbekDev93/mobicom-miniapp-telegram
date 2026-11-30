"""Stateless, customer-bound price confirmation; contains no Telegram credentials."""
import hashlib
import json
from django.core import signing
from .services import CartValidationError

NO_QUOTE = object()

COOKIE_NAME = "mobicom_cart_quote"
MAX_AGE = 900
SALT = "mobicom.cart-prices.currency.v2"


def price_fingerprint(rows):
    from core.currency import default_currency
    payload = [default_currency(), sorted((row["sap_id"], row["source_type"], row["store_code"], row["quantity"],
                      str(row["pricing"]["final_price"])) for row in rows)]
    return hashlib.sha256(json.dumps(payload, separators=(",", ":")).encode()).hexdigest()


def loyalty_fingerprint(value):
    return hashlib.sha256(json.dumps(value,sort_keys=True,separators=(",", ":")).encode()).hexdigest()

def make_quote(customer, rows, loyalty=None):
    return signing.dumps({"customer": customer.pk, "prices": price_fingerprint(rows), **({"loyalty":loyalty_fingerprint(loyalty)} if loyalty is not None else {})}, salt=SALT)


def verify_quote(customer, rows, token, loyalty=None):
    if not isinstance(token, str) or not token:
        raise CartValidationError("PRICE_CONFIRMATION_REQUIRED")
    try:
        payload = signing.loads(token, salt=SALT, max_age=MAX_AGE)
    except signing.BadSignature:
        raise CartValidationError("PRICE_CONFIRMATION_REQUIRED") from None
    if not isinstance(payload, dict):
        raise CartValidationError("PRICE_CONFIRMATION_REQUIRED")
    if payload.get("customer") != customer.pk or payload.get("prices") != price_fingerprint(rows):
        raise CartValidationError("CART_PRICE_CHANGED")

    if "loyalty" in payload and (loyalty is None or payload["loyalty"]!=loyalty_fingerprint(loyalty)):
        raise CartValidationError("CART_PRICE_CHANGED")
    if loyalty and loyalty.get("use_cashback") and "loyalty" not in payload:
        raise CartValidationError("CART_PRICE_CHANGED")


def attach_quote_cookie(response, token):
    response.set_cookie(COOKIE_NAME, token, max_age=MAX_AGE, path="/api/", secure=True,
                        httponly=True, samesite="Lax")
    return response


def request_quote(data):
    """Only explicit body quotes opt in; cookies never affect checkout."""
    if "checkout_quote" in data:
        return data["checkout_quote"]
    return NO_QUOTE
