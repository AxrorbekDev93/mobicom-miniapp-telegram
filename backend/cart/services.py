from stores.stock_sources import stock_store_code
from collections import defaultdict
from django.db import transaction
from cart.models import Cart, CartItem
from customers.models import Customer
from products.models import Product
from stores.models import Store, ProductStock

TASHKENT_WAREHOUSE_CODE = "11"
MAX_QUANTITY = 2147483647


class CartValidationError(ValueError):
    def __init__(self, code, items=None):
        self.code, self.items = code, items or []
        super().__init__(code)

    def response(self):
        response = {"ok": False, "error": self.code, "detail": self.code, "items": self.items}
        if self.code == 'CURRENCY_CONFIRMATION_REQUIRED':
            response['message'] = 'Narxlar yangilandi. Ilovani qayta oching.'
        if self.code == 'MINIMUM_LINE_AMOUNT':
            response['message'] = 'Bu miqdorda mahsulot summasi 0.01 USDdan kam chiqmoqda. Miqdorni oshiring yoki boshqa mahsulot tanlang.'
        return response


def validate_quantity(value, *, allow_zero=False):
    # Legacy integer strings remain supported; decimals, booleans and coercion do not.
    if isinstance(value, str) and len(value) <= 10 and value.isascii() and value.isdigit():
        value = int(value)
    if type(value) is not int or not (0 if allow_zero else 1) <= value <= MAX_QUANTITY:
        raise CartValidationError("INVALID_QUANTITY")
    return value


def normalize_items(items):
    if not isinstance(items, list) or not 1 <= len(items) <= 500:
        raise CartValidationError("INVALID_ITEMS")
    grouped = defaultdict(int)
    for row in items:
        if not isinstance(row, dict) or set(row) != {"sap_id", "source_type", "quantity"}:
            raise CartValidationError("INVALID_ITEM")
        sap, source = row["sap_id"], row["source_type"]
        if not isinstance(sap, str) or not 1 <= len(sap) <= 100:
            raise CartValidationError("INVALID_SAP_ID")
        if source not in ("local", "tashkent"):
            raise CartValidationError("INVALID_SOURCE", [{"sap_id": sap}])
        try:
            qty = validate_quantity(row["quantity"])
            grouped[sap, source] = validate_quantity(grouped[sap, source] + qty)
        except CartValidationError as exc:
            raise CartValidationError(exc.code, [{"sap_id": sap, "source_type": source}]) from None
    return grouped


def lock_customer_cart(customer):
    # Lock the existing customer first: this also serializes first-cart creation.
    customer = Customer.objects.select_for_update().get(pk=customer.pk, is_active=True)
    cart = Cart.objects.select_for_update().filter(customer=customer).first()
    items = list(CartItem.objects.select_for_update(of=("self",)).filter(cart=cart)
                 .select_related("product", "store").order_by("pk")) if cart else []
    return customer, cart, items


def resolve_store_for_source(customer, source_type):
    code = customer.store_code if source_type == "local" else TASHKENT_WAREHOUSE_CODE if source_type == "tashkent" else None
    if not code:
        raise CartValidationError("INVALID_SOURCE")
    store = Store.objects.filter(store_code=str(code), is_active=True).first()
    if not store:
        raise CartValidationError("SOURCE_UNAVAILABLE")
    return store


def lock_and_validate_stock(lines):
    """lines: (product, store, source, final quantity). No writes, including absent stock."""
    # Keep CartItem.store as the selling store; aggregate and lock physical stock.
    physical_codes = {stock_store_code(store.store_code) for _, store, _, _ in lines}
    physical = {store.store_code: store for store in Store.objects.filter(
        store_code__in=physical_codes, is_active=True)}
    resolved = {}
    totals = defaultdict(int)
    for product, store, source, qty in lines:
        warehouse = physical.get(stock_store_code(store.store_code))
        if warehouse is None:
            raise CartValidationError("SOURCE_UNAVAILABLE")
        key = product.pk, warehouse.pk
        resolved[product.pk, store.pk] = key
        totals[key] += qty
    rows = ProductStock.objects.select_for_update(of=("self",)).select_related("store").filter(
        product_id__in=[key[0] for key in totals], store_id__in=[key[1] for key in totals]
    ).order_by("pk")
    stocks = {(row.product_id, row.store_id): row for row in rows}
    errors = []
    for product, store, source, qty in lines:
        key = resolved[product.pk, store.pk]
        available = max(stocks[key].quantity, 0) if key in stocks else 0
        if totals[key] > available:
            errors.append(dict(sap_id=product.sap_id, source_type=source,
                               requested_quantity=qty, available_quantity=available,
                               requested_stock_quantity=totals[key]))
    if errors:
        raise CartValidationError("INSUFFICIENT_STOCK", errors)
    return {logical: stocks[key] for logical, key in resolved.items()}



@transaction.atomic
def add_batch_to_cart(customer, items, *, promotion_context=None):
    grouped = normalize_items(items)
    customer, cart, existing = lock_customer_cart(customer)
    products = {p.sap_id: p for p in Product.objects.filter(sap_id__in=[key[0] for key in grouped], is_active=True)}
    missing = [{"sap_id": sap, "source_type": source} for sap, source in grouped if sap not in products]
    if missing:
        raise CartValidationError("PRODUCT_UNAVAILABLE", missing)
    current = {(item.product.sap_id, item.source_type): item for item in existing}
    plan = {}
    for key, qty in grouped.items():
        sap, source = key
        try:
            store = resolve_store_for_source(customer, source)
        except CartValidationError as exc:
            raise CartValidationError(exc.code, [{"sap_id": sap, "source_type": source}]) from None
        final_qty = validate_quantity(qty + (current[key].quantity if key in current else 0))
        plan[key] = products[sap], store, source, final_qty
    # Include other lines sharing the same physical stock (local store may itself be 11).
    touched = {(p.pk, stock_store_code(store.store_code)) for p, store, _, _ in plan.values()}
    lines = list(plan.values()) + [(item.product, item.store, item.source_type, item.quantity)
        for key, item in current.items() if key not in plan and (item.product_id, stock_store_code(item.store.store_code)) in touched]
    lock_and_validate_stock(lines)
    # Only now may the cart be created or changed.
    cart = cart or Cart.objects.create(customer=customer)
    added = []
    for key, (product, store, source, qty) in plan.items():
        item, _ = CartItem.objects.update_or_create(cart=cart, product=product, source_type=source,
                                                    defaults={"store": store, "quantity": qty})
        if promotion_context:
            from tracking.entry_services import allocate_add
            allocate_add(customer, item, grouped[key], promotion_context)
        added.append(item)
    return cart, added, sum(grouped.values())


@transaction.atomic
def add_to_cart(customer, product, source_type, quantity, *, promotion_context=None):
    _, items, _ = add_batch_to_cart(customer, [dict(sap_id=product.sap_id, source_type=source_type, quantity=quantity)], promotion_context=promotion_context)
    return items[0]


@transaction.atomic
def update_cart_item_quantity(item, quantity):
    quantity = validate_quantity(quantity, allow_zero=True)
    customer, cart, items = lock_customer_cart(item.cart.customer)
    current = next((row for row in items if row.pk == item.pk), None)
    if current is None:
        raise CartValidationError("ITEM_NOT_FOUND")
    if quantity == 0:
        current.delete()
        return None
    store = resolve_store_for_source(customer, current.source_type)
    if not current.product.is_active or store.pk != current.store_id:
        raise CartValidationError("SOURCE_UNAVAILABLE")
    lines = [(row.product, row.store, row.source_type, quantity if row.pk == current.pk else row.quantity)
             for row in items if (row.product_id, stock_store_code(row.store.store_code)) == (current.product_id, stock_store_code(current.store.store_code))]
    lock_and_validate_stock(lines)
    previous_quantity = current.quantity
    current.quantity = quantity
    current.save(update_fields=["quantity", "updated_at"])
    from tracking.entry_services import update_allocations
    update_allocations(current, previous_quantity)
    return current


@transaction.atomic
def remove_cart_items(customer, item_id=None):
    _, cart, items = lock_customer_cart(customer)
    if not cart:
        return 0
    query = cart.items.all()
    if item_id is not None:
        query = query.filter(pk=item_id)
    count = query.count()
    query.delete()
    return count
