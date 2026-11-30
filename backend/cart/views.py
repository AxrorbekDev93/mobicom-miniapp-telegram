from django.db import transaction
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status

from customers.models import Customer
from products.models import Product
from .models import CartItem
from .services import (add_to_cart, update_cart_item_quantity, add_batch_to_cart,
                       remove_cart_items, lock_customer_cart, CartValidationError, normalize_items)
from .snapshots import cart_snapshot
from .quotes import attach_quote_cookie


class CartView(APIView):
    def get(self, request):
        telegram_id = getattr(request, "telegram_id", None)

        if not telegram_id:
            return Response({"detail": "telegram_id is required"}, status=400)

        try:
            customer = Customer.objects.get(telegram_id=telegram_id, is_active=True)
        except Customer.DoesNotExist:
            return Response({"detail": "Customer not found"}, status=404)

        with transaction.atomic():
            customer, cart, items = lock_customer_cart(customer)
            snapshot = cart_snapshot(customer, items, use_cashback=request.query_params.get("use_cashback") in ("1", "true"))
        return attach_quote_cookie(Response(snapshot), snapshot["checkout_quote"])


class AddToCartView(APIView):
    @transaction.atomic
    def post(self, request):
        telegram_id = getattr(request, "telegram_id", None)
        if not isinstance(request.data, dict):
            return Response({"detail": "INVALID_ITEM"}, status=400)
        sap_id = request.data.get("sap_id")
        source_type = request.data.get("source_type")
        quantity = request.data.get("quantity", 1)

        try:
            customer = Customer.objects.get(telegram_id=telegram_id, is_active=True)
        except Customer.DoesNotExist:
            return Response({"detail": "Customer not found"}, status=404)

        try:
            normalize_items([{"sap_id": sap_id, "source_type": source_type, "quantity": quantity}])
        except CartValidationError as exc:
            return Response({"detail": exc.code}, status=400)
        try:
            product = Product.objects.get(sap_id=sap_id, is_active=True)
        except Product.DoesNotExist:
            return Response({"detail": "Product not found"}, status=404)

        try:
            item = add_to_cart(customer, product, source_type, quantity, promotion_context=request.data.get("promotion_context"))
        except CartValidationError as e:
            return Response(e.response(), status=400)
        except ValueError as e:
            return Response({"detail": str(e)}, status=400)

        snapshot = cart_snapshot(customer, item.cart.items.select_related("product", "store"))
        row = next(row for row in snapshot["items"] if row["id"] == item.pk)
        row = {key: value for key, value in row.items() if key != 'cashback'}
        return attach_quote_cookie(Response(row, status=status.HTTP_201_CREATED), snapshot["checkout_quote"])


class UpdateCartItemView(APIView):
    @transaction.atomic
    def post(self, request):
        telegram_id = getattr(request, "telegram_id", None)
        item_id = request.data.get("item_id")
        quantity = request.data.get("quantity", 1)

        try:
            customer = Customer.objects.get(telegram_id=telegram_id, is_active=True)
        except Customer.DoesNotExist:
            return Response({"detail": "Customer not found"}, status=404)

        try:
            item = CartItem.objects.select_related("cart", "product", "store").get(
                id=item_id,
                cart__customer=customer
            )
        except CartItem.DoesNotExist:
            return Response({"detail": "Cart item not found"}, status=404)

        try:
            updated_item = update_cart_item_quantity(item, quantity)
        except CartValidationError as e:
            return Response(e.response(), status=400)
        except ValueError as e:
            return Response({"detail": str(e)}, status=400)

        if updated_item is None:
            snapshot = cart_snapshot(customer, item.cart.items.select_related("product", "store"))
            return attach_quote_cookie(Response({"detail": "Item removed"}, status=200), snapshot["checkout_quote"])

        snapshot = cart_snapshot(customer, updated_item.cart.items.select_related("product", "store"))
        row = next(row for row in snapshot["items"] if row["id"] == updated_item.pk)
        row = {key: value for key, value in row.items() if key != 'cashback'}
        return attach_quote_cookie(Response(row, status=200), snapshot["checkout_quote"])


class RemoveCartItemView(APIView):
    @transaction.atomic
    def post(self, request):
        telegram_id = getattr(request, "telegram_id", None)
        item_id = request.data.get("item_id")

        try:
            customer = Customer.objects.get(telegram_id=telegram_id, is_active=True)
        except Customer.DoesNotExist:
            return Response({"detail": "Customer not found"}, status=404)

        try:
            item = CartItem.objects.get(id=item_id, cart__customer=customer)
        except CartItem.DoesNotExist:
            return Response({"detail": "Cart item not found"}, status=404)

        remove_cart_items(customer, item.pk)
        snapshot = cart_snapshot(customer, item.cart.items.select_related("product", "store"))
        return attach_quote_cookie(Response({"detail": "Item removed"}, status=200), snapshot["checkout_quote"])


class ClearCartView(APIView):
    @transaction.atomic
    def post(self, request):
        telegram_id = getattr(request, "telegram_id", None)

        if not telegram_id:
            return Response({"detail": "telegram_id is required"}, status=400)

        try:
            customer = Customer.objects.get(telegram_id=telegram_id, is_active=True)
        except Customer.DoesNotExist:
            return Response({"detail": "Customer not found"}, status=404)

        cart = getattr(customer, "cart", None)
        if not cart:
            return Response({"detail": "Cart already empty"}, status=200)

        deleted_count = remove_cart_items(customer)
        return Response({"detail": "Cart cleared", "deleted_items": deleted_count}, status=200)


class AddBatchToCartView(APIView):
    @transaction.atomic
    def post(self, request):
        telegram_id = getattr(request, "telegram_id", None)
        if not telegram_id:
            return Response({"detail": "telegram_id is required"}, status=400)
        customer = Customer.objects.filter(telegram_id=telegram_id, is_active=True).first()
        if not customer:
            return Response({"detail": "Customer not found"}, status=404)
        if not isinstance(request.data, dict) or ("items" not in request.data or set(request.data) - {"items", "promotion_context"}):
            return Response(CartValidationError("INVALID_ITEMS").response(), status=400)
        try:
            # Snapshot validation belongs to the same savepoint as the additions.
            # A rejected price/line must leave the existing cart untouched.
            with transaction.atomic():
                cart, added, quantity = add_batch_to_cart(customer, request.data["items"], promotion_context=request.data.get("promotion_context"))
                snapshot = cart_snapshot(customer, cart.items.select_related("product", "store"))
        except CartValidationError as exc:
            return Response(exc.response(), status=400)
        ids = {item.pk for item in added}
        response = Response({"ok": True, "added_items": [row for row in snapshot["items"] if row["id"] in ids],
                             "total_added_quantity": quantity, "cart": snapshot}, status=201)
        return attach_quote_cookie(response, snapshot["checkout_quote"])
