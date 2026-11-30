from decimal import Decimal
from uuid import uuid4
from django.db import transaction
from cart.quotes import NO_QUOTE

from stores.models import Store, ProductStock
from .models import Order, OrderItem, SmartupOrderSync


ALLOWED_TRANSITIONS = {
    Order.STATUS_NEW: [Order.STATUS_CONFIRMED, Order.STATUS_CANCELLED],
    Order.STATUS_CONFIRMED: [Order.STATUS_PROCESSING, Order.STATUS_CANCELLED],
    Order.STATUS_PROCESSING: [Order.STATUS_SHIPPED],
    Order.STATUS_SHIPPED: [Order.STATUS_COMPLETED],
    Order.STATUS_COMPLETED: [],
    Order.STATUS_CANCELLED: [],
}


def generate_order_number() -> str:
    return f"ORD-{uuid4().hex[:10].upper()}"


@transaction.atomic
def create_order_from_cart(customer, *, checkout_quote=NO_QUOTE, discount_breakdown=None, use_cashback=False, idempotency_key=None, currency=None, _transfer_lines=None, _fulfillment_store=None):
    from cart.services import lock_customer_cart, resolve_store_for_source, lock_and_validate_stock, CartValidationError
    from cart.snapshots import cart_snapshot
    from cart.quotes import verify_quote

    from core.ordering import require_ordering_enabled
    require_ordering_enabled(customer)
    customer, cart, items = lock_customer_cart(customer)
    if _transfer_lines is not None:
        from copy import copy
        from cart.models import CartItem
        customer = copy(customer)
        customer.store_code = _fulfillment_store.store_code
        customer.region = _fulfillment_store.region
        items = [CartItem(id=-(i+1), product=p, store=_fulfillment_store, source_type="local", quantity=q) for i,(p,q) in enumerate(_transfer_lines)]
    from core.currency import refresh_config
    current_currency = refresh_config().base_currency
    if currency not in (None,current_currency) or (current_currency == 'USD' and currency != 'USD'):
        raise CartValidationError('CURRENCY_CONFIRMATION_REQUIRED')
    from loyalty.models import CheckoutKey, LoyaltyAccount
    import hashlib, json
    if use_cashback is None:use_cashback=False
    if not isinstance(use_cashback,bool):raise CartValidationError("INVALID_CASHBACK_REQUEST")
    if idempotency_key is not None and (not isinstance(idempotency_key,str) or not 8<=len(idempotency_key)<=100):raise CartValidationError("INVALID_IDEMPOTENCY_KEY")
    if use_cashback and (idempotency_key is None or checkout_quote is NO_QUOTE):raise CartValidationError("PRICE_CONFIRMATION_REQUIRED")
    request_hash=hashlib.sha256(json.dumps({"quote":checkout_quote if checkout_quote is not NO_QUOTE else None,"use_cashback":use_cashback,"discount":discount_breakdown},sort_keys=True).encode()).hexdigest()
    if idempotency_key:
        prior=CheckoutKey.objects.select_related("order").filter(customer=customer,key=idempotency_key).first()
        if prior:
            if prior.order.customer_id != customer.pk:raise CartValidationError("ORDER_REASSIGNED")
            if prior.request_hash!=request_hash:raise CartValidationError("IDEMPOTENCY_CONFLICT")
            prior.order.cashback_replayed=True
            return prior.order
    # Account lock follows existing Customer/Cart lock, before stock mutations.
    if use_cashback:list(LoyaltyAccount.objects.select_for_update().filter(customer=customer))
    if not items:
        raise CartValidationError("EMPTY_CART")
    lines = []
    for item in items:
        store = resolve_store_for_source(customer, item.source_type)
        if not item.product.is_active or store.pk != item.store_id:
            raise CartValidationError("SOURCE_UNAVAILABLE", [{"sap_id": item.product.sap_id, "source_type": item.source_type}])
        lines.append((item.product, store, item.source_type, item.quantity))
    stocks = lock_and_validate_stock(lines)
    snapshot = cart_snapshot(customer, items, use_cashback=use_cashback, strict_promo=True, promo_code="" if _transfer_lines is not None else None)
    if checkout_quote is not NO_QUOTE:
        verify_quote(customer, snapshot["items"], checkout_quote, snapshot["loyalty"])
    # Optional confirmation echo is compared, never used to calculate money.
    if discount_breakdown is not None and discount_breakdown != snapshot["discount_breakdown"]:
        raise CartValidationError("CART_PRICE_CHANGED")
    if snapshot["total_qty"] > 2147483647 or snapshot["total_amount"] >= Decimal("1000000000000"):
        raise CartValidationError("ORDER_LIMIT_EXCEEDED")
    if any(row["line_total"] < 0 for row in snapshot["items"]):
        raise CartValidationError("INVALID_PRICE")
    from core.currency import default_currency, money
    order = Order.objects.create(currency=default_currency(), customer=customer, order_number=generate_order_number(), status=Order.STATUS_NEW, discount_breakdown=snapshot["discount_breakdown"])
    prices = {row["id"]: row["pricing"] for row in snapshot["items"]}
    for item in items:
        stock = stocks[item.product_id, item.store_id]
        stock.quantity -= item.quantity
        stock.save(update_fields=["quantity", "updated_at"])
        pricing = prices[item.pk]
        order_item = OrderItem.objects.create(
            order=order, product_sap_id=item.product.sap_id, product_name=item.product.name,
            source_type=item.source_type, store_code=item.store.store_code, store_name=item.store.store_name,
            stock_store_code=stock.store.store_code,
            quantity=item.quantity, price_type=pricing["price_type"], base_price=pricing["base_price"],
            final_price=pricing["final_price"], discount_percent=pricing["discount_percent"],
            line_total=money(pricing["final_price"] * item.quantity),
        )
        from tracking.entry_services import transfer_to_order
        if _transfer_lines is None: transfer_to_order(item, order_item)
    order.total_qty = snapshot["total_qty"]
    order.total_amount = snapshot["total_amount"]
    order.save(update_fields=["total_qty", "total_amount", "updated_at"])
    from customers.first_purchases import reserve_for_order
    reserve_for_order(order, snapshot["first_purchase_discount"]["amount"])
    from loyalty.services import commit_order
    loyalty_snapshot={**snapshot["loyalty"], "pricing_summary":{**snapshot["discount_breakdown"], "cashback_spent":snapshot["loyalty"]["cashback_spent"], "final_payable":snapshot["loyalty"]["final_payable"], "cashback_earned":snapshot["loyalty"]["cashback_to_earn"]}}
    commit_order(order,loyalty_snapshot)
    if idempotency_key:CheckoutKey.objects.create(customer=customer,key=idempotency_key,request_hash=request_hash,order=order)
    from django.conf import settings
    if not getattr(settings, "DIRECT_ORDER_GROUP_ROUTING", False):
        SmartupOrderSync.objects.get_or_create(order=order, defaults={"status": SmartupOrderSync.STATUS_PENDING})
    from sales.promo import commit as commit_promo
    commit_promo(order, snapshot["promo"])
    if _transfer_lines is None:
        cart.promo_code = ""
        cart.save(update_fields=["promo_code"])
        cart.items.filter(pk__in=[item.pk for item in items]).delete()
    order.stock_adjustment_message = ""
    from notifications.direct_orders import enqueue_created_notifications
    enqueue_created_notifications(order)
    return order


@transaction.atomic
def cancel_order(order):
    from customers.models import Customer
    Customer.objects.select_for_update().get(pk=order.customer_id)
    order = Order.objects.select_for_update().get(pk=order.pk)
    if order.status not in [Order.STATUS_NEW, Order.STATUS_CONFIRMED]:
        raise ValueError("Only new or confirmed orders can be cancelled")

    restore = {}
    for item in order.items.all():
        if not item.store_code:
            raise ValueError("Order source missing; manual review required")

        store = Store.objects.filter(store_code=item.stock_store_code or item.store_code).first()
        if not store:
            raise ValueError("Order store missing; manual review required")

        from products.models import Product
        product = Product.objects.filter(sap_id=item.product_sap_id).first()
        if not product:
            raise ValueError("Order product missing; manual review required")

        key = product.pk, store.pk
        restore[key] = restore.get(key, 0) + item.quantity

    # Same global stock-row ordering as checkout; refuse missing rows safely.
    rows = list(ProductStock.objects.select_for_update(of=("self",)).filter(
        product_id__in=[key[0] for key in restore], store_id__in=[key[1] for key in restore]
    ).order_by("pk"))
    found = {(row.product_id, row.store_id) for row in rows}
    if set(restore) - found:
        raise ValueError("Stock record missing; manual review required")
    for stock_obj in rows:
        stock_obj.quantity += restore.get((stock_obj.product_id, stock_obj.store_id), 0)
        stock_obj.save(update_fields=["quantity", "updated_at"])

    order.status = Order.STATUS_CANCELLED
    order.save(update_fields=["status", "updated_at"])
    from .restoration import record_cancellation
    record_cancellation(order, [(row, restore.get((row.product_id, row.store_id), 0)) for row in rows])
    return order


@transaction.atomic
def update_order_status(order, new_status: str, *, smartup_origin=False):
    from customers.models import Customer
    Customer.objects.select_for_update().get(pk=order.customer_id)
    order = Order.objects.select_for_update().get(pk=order.pk)
    if smartup_origin and order.smartup_restore_hold:
        raise ValueError('ORDER_RESTORE_HOLD')
    if new_status not in dict(Order.STATUS_CHOICES):
        raise ValueError("Invalid status")

    if new_status == order.status == Order.STATUS_COMPLETED:
        return order
    allowed = ALLOWED_TRANSITIONS.get(order.status, [])
    if new_status not in allowed:
        raise ValueError(f"Cannot change status from {order.status} to {new_status}")

    if new_status == Order.STATUS_CANCELLED:
        return cancel_order(order)

    order.status = new_status
    order.save(update_fields=["status", "updated_at"])
    return order
