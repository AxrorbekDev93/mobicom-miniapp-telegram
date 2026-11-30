import traceback
import logging
from django.conf import settings
from rest_framework.views import APIView
from rest_framework.response import Response

logger = logging.getLogger(__name__)
from rest_framework import status

from customers.models import Customer
from .models import Order
from cart.services import CartValidationError
from cart.quotes import request_quote
from .serializers import OrderSerializer
from .services import create_order_from_cart, cancel_order, update_order_status
from notifications.services import (
    notify_customer_order_created,
    notify_customer_order_status,
    notify_sale_group_order_status,
    delete_sale_group_order_message,
)



def has_internal_access(request):
    incoming_key = request.headers.get("X-Internal-API-Key", "")
    return bool(settings.INTERNAL_API_KEY) and incoming_key == settings.INTERNAL_API_KEY



class CreateOrderAPIView(APIView):
    def post(self, request):
        telegram_id = getattr(request, "telegram_id", None)

        if not telegram_id:
            return Response({"detail": "telegram_id required"}, status=400)

        try:
            customer = Customer.objects.get(telegram_id=telegram_id, is_active=True)
        except Customer.DoesNotExist:
            return Response({"detail": "Customer not found"}, status=404)

        if not isinstance(request.data, dict):
            return Response({"detail": "INVALID_REQUEST"}, status=400)
        try:
            token = request_quote(request.data)
            order = create_order_from_cart(customer, checkout_quote=token, discount_breakdown=request.data.get("discount_breakdown"), use_cashback=request.data.get("use_cashback",False), idempotency_key=request.data.get("idempotency_key"), currency=request.data.get('currency'))
        except CartValidationError as e:
            payload = e.response()
            payload["stock_issue"] = True  # Existing Mini App error branch remains usable.
            return Response(payload, status=409)
        except ValueError as e:
            return Response({
                "detail": str(e),
                "stock_issue": True
            }, status=200)
        except Exception as e:
            return Response({"detail": "CREATE_ORDER_ERROR"}, status=400)

        # Analytics failure must never turn a committed order into a checkout failure.
        try:
            from tracking.order_metrics import link_miniapp_order
            link_miniapp_order(order, request.headers.get("X-Mobicom-Analytics-Session", ""))
        except Exception:
            logger.error("ANALYTICS_ORDER_LINK_FAILED")

        if getattr(order,"cashback_replayed",False):
            return Response(OrderSerializer(order).data,status=200)

        # Both group and private created-notices are queued atomically by checkout.
        # Telegram network latency never delays this accepted-order response.

        serializer = OrderSerializer(order)
        return Response(serializer.data, status=status.HTTP_201_CREATED)


class OrderListAPIView(APIView):
    def get(self, request):
        telegram_id = getattr(request, "telegram_id", None) or getattr(request, "telegram_id", None)

        if not telegram_id:
            return Response({"detail": "telegram_id is required"}, status=400)

        try:
            customer = Customer.objects.get(telegram_id=telegram_id, is_active=True)
        except Customer.DoesNotExist:
            return Response({"detail": "Customer not found"}, status=404)

        orders = _visible_mini_orders(customer.orders).prefetch_related("items").all()
        serializer = OrderSerializer(orders, many=True)
        return Response(serializer.data, status=200)


class OrderDetailAPIView(APIView):
    def get(self, request, order_number):
        telegram_id = getattr(request, "telegram_id", None) or getattr(request, "telegram_id", None)

        if not telegram_id:
            return Response({"detail": "telegram_id is required"}, status=400)

        try:
            customer = Customer.objects.get(telegram_id=telegram_id, is_active=True)
        except Customer.DoesNotExist:
            return Response({"detail": "Customer not found"}, status=404)

        try:
            order = _visible_mini_orders(customer.orders).prefetch_related("items").get(order_number=order_number)
        except Order.DoesNotExist:
            return Response({"detail": "Order not found"}, status=404)

        serializer = OrderSerializer(order)
        return Response(serializer.data, status=200)


class CancelOrderAPIView(APIView):
    def post(self, request, order_number):
        telegram_id = getattr(request, "telegram_id", None)

        if not telegram_id:
            return Response({"detail": "telegram_id is required"}, status=400)

        try:
            customer = Customer.objects.get(telegram_id=telegram_id, is_active=True)
        except Customer.DoesNotExist:
            return Response({"detail": "Customer not found"}, status=404)

        try:
            order = _visible_mini_orders(customer.orders).prefetch_related("items").get(order_number=order_number)
        except Order.DoesNotExist:
            return Response({"detail": "Order not found"}, status=404)

        try:
            order = cancel_order(order)
        except ValueError as e:
            return Response({
                "detail": str(e),
                "stock_issue": True
            }, status=200)

        try:
            notify_customer_order_status(order)
        except Exception as e:
            logger.exception("CUSTOMER STATUS NOTIFY ERROR: %s", e)

        try:
            delete_sale_group_order_message(order)
        except Exception as e:
            logger.exception("SALE GROUP MESSAGE DELETE ERROR: %s", e)

        serializer = OrderSerializer(order)
        return Response(serializer.data, status=200)


class UpdateOrderStatusAPIView(APIView):
    def post(self, request, order_number):
        if not has_internal_access(request):
            return Response({"detail": "Forbidden"}, status=403)

        new_status = request.data.get("status")

        if not new_status:
            return Response({"detail": "status is required"}, status=400)

        try:
            order = _visible_mini_orders(Order.objects.all()).prefetch_related("items").get(order_number=order_number)
        except Order.DoesNotExist:
            return Response({"detail": "Order not found"}, status=404)

        try:
            order = update_order_status(order, new_status)
        except ValueError as e:
            return Response({
                "detail": str(e),
                "stock_issue": True
            }, status=200)

        try:
            notify_customer_order_status(order)
        except Exception as e:
            logger.exception("CUSTOMER STATUS NOTIFY ERROR: %s", e)

        try:
            if order.status == "cancelled":
                delete_sale_group_order_message(order)
            else:
                notify_sale_group_order_status(order)
        except Exception as e:
            logger.exception("SALE GROUP STATUS NOTIFY ERROR: %s", e)

        serializer = OrderSerializer(order)
        return Response(serializer.data, status=200)


def _visible_mini_orders(queryset):
    from smartup_analytics.models import BranchReview
    removed=BranchReview.objects.filter(evidence__mini_app_removed=True).values('order_id')
    return queryset.exclude(pk__in=removed)
