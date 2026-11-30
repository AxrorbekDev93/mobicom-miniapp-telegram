from registrations.deep_links import normalize_target, remember_otp_target, otp_target, clear_otp_target, target_route
import json
import random
from datetime import timedelta

from django.contrib.auth.hashers import check_password, make_password
from django.http import JsonResponse
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt

from customers.models import Customer
from .models import MobileOTP, MobileSession


from .guest import guest_in_stock, hidden_category_ids, public_only, strip_prices


def health(request):
    return JsonResponse({"ok": True, "api": "mobile", "version": "v1"})


def _send_eskiz_sms(phone, code):
    import os
    import requests

    email = os.getenv("ESKIZ_EMAIL")
    password = os.getenv("ESKIZ_PASSWORD")

    if not email or not password:
        raise RuntimeError("ESKIZ_CONFIG_MISSING")

    login = requests.post(
        "https://notify.eskiz.uz/api/auth/login",
        data={
            "email": email,
            "password": password,
        },
        timeout=15,
    )
    login.raise_for_status()

    token = login.json()["data"]["token"]

    import time

    last_error = None

    for attempt in range(3):
        try:
            sms = requests.post(
                "https://notify.eskiz.uz/api/message/sms/send",
                headers={
                    "Authorization": f"Bearer {token}",
                },
                data={
                    "mobile_phone": phone.replace("+", "").replace(" ", ""),
                    "message": f"Mobicom ilovasiga kirish kodi: {code}",
                    "from": "4546",
                },
                timeout=(10, 40),
            )
            sms.raise_for_status()
            return sms.json()

        except (requests.exceptions.Timeout, requests.exceptions.ConnectionError) as exc:
            last_error = exc

            if attempt < 2:
                time.sleep(2 ** attempt)
                continue

            raise

    raise last_error


@csrf_exempt
def request_code(request):
    if request.method != "POST":
        return JsonResponse({"error": "METHOD_NOT_ALLOWED"}, status=405)

    try:
        data = json.loads(request.body or "{}")
    except json.JSONDecodeError:
        return JsonResponse({"error": "INVALID_JSON"}, status=400)

    phone = str(data.get("phone", "")).strip()

    if not phone:
        return JsonResponse({"error": "PHONE_REQUIRED"}, status=400)

    code = f"{random.SystemRandom().randint(0, 999999):06d}"

    # Local development only: with DEBUG on and MOBILE_DEV_OTP set (6 digits), no SMS is sent and
    # that fixed code is accepted. Production runs with DEBUG=False, so this branch never runs there.
    import os
    from django.conf import settings as _settings
    dev_code = os.getenv("MOBILE_DEV_OTP", "").strip()
    dev_mode = bool(_settings.DEBUG and dev_code.isdigit() and len(dev_code) == 6)
    if dev_mode:
        code = dev_code

    try:
        if not dev_mode:
            _send_eskiz_sms(phone, code)
    except Exception as exc:
        print(
            "ESKIZ_SMS_ERROR:",
            type(exc).__name__,
            str(exc),
            getattr(getattr(exc, "response", None), "text", "")[:1000],
            flush=True,
        )
        return JsonResponse(
            {"error": "SMS_SEND_FAILED"},
            status=502,
        )

    MobileOTP.objects.filter(
        phone=phone,
        is_used=False,
    ).update(is_used=True)

    otp = MobileOTP.objects.create(
        phone=phone,
        code_hash=make_password(code),
        expires_at=timezone.now() + timedelta(minutes=5),
    )

    target = normalize_target(data.get("startapp"))
    if target:
        try:
            remember_otp_target(otp.pk, target)
        except OSError:
            # The code was already sent; preserve a canonical client-side hint.
            return JsonResponse({"ok": True, "expires_in": 300, "startapp": target,
                                 "continuation_saved": False})
    result = {"ok": True, "expires_in": 300}
    if target:
        result.update({"startapp": target, "continuation_saved": True})
    return JsonResponse(result)


@csrf_exempt
def verify_code(request):
    if request.method != "POST":
        return JsonResponse({"error": "METHOD_NOT_ALLOWED"}, status=405)

    try:
        data = json.loads(request.body or "{}")
    except json.JSONDecodeError:
        return JsonResponse({"error": "INVALID_JSON"}, status=400)

    phone = str(data.get("phone", "")).strip()
    code = str(data.get("code", "")).strip()

    otp = (
        MobileOTP.objects
        .filter(phone=phone, is_used=False)
        .order_by("-created_at")
        .first()
    )

    if not otp or otp.expires_at <= timezone.now():
        return JsonResponse({"error": "OTP_EXPIRED_OR_NOT_FOUND"}, status=400)

    if otp.attempts >= 5:
        return JsonResponse({"error": "TOO_MANY_ATTEMPTS"}, status=429)

    if not check_password(code, otp.code_hash):
        otp.attempts += 1
        otp.save(update_fields=["attempts"])
        return JsonResponse({"error": "INVALID_CODE"}, status=400)

    customers = list(Customer.objects.filter(phone=phone).order_by("id"))

    if len(customers) == 0:
        return JsonResponse({"error": "CUSTOMER_NOT_FOUND"}, status=404)

    if len(customers) > 1:
        import os

        test_phone = os.getenv("MOBILE_TEST_PHONE")
        test_customer_id = os.getenv("MOBILE_TEST_CUSTOMER_ID")

        if phone == test_phone and test_customer_id:
            customer = next(
                (
                    c for c in customers
                    if str(c.id) == str(test_customer_id)
                ),
                None,
            )

            if customer is None:
                return JsonResponse({
                    "error": "TEST_CUSTOMER_NOT_FOUND",
                }, status=500)
        else:
            return JsonResponse({
                "error": "ACCOUNT_LINK_REQUIRED",
                "matches": len(customers),
            }, status=409)
    else:
        customer = customers[0]

    otp.is_used = True
    otp.save(update_fields=["is_used"])

    session = MobileSession.objects.create(
        customer=customer,
        token=MobileSession.generate_token(),
    )

    target = otp_target(otp.pk) or normalize_target(data.get("startapp"))
    clear_otp_target(otp.pk)
    result = {"ok": True, "token": session.token, "customer_id": customer.id}
    if target:
        result["return_to"] = target_route(target)
    return JsonResponse(result)


def me(request):
    from .auth import get_mobile_customer

    customer = get_mobile_customer(request)
    if customer is None:
        return JsonResponse({"error": "UNAUTHORIZED"}, status=401)

    return JsonResponse({
        "ok": True,
        "customer": {
            "id": customer.id,
            "phone": customer.phone,
            "telegram_id": customer.telegram_id,
            "sap_id": customer.sap_id,
            "store_name": customer.store_name,
            "status": customer.status,
        },
    })


class MobileCategoriesAPIView:
    @staticmethod
    def as_view():
        from rest_framework.views import APIView
        from rest_framework.response import Response
        from products.campaign_access import CampaignScopedResponseMixin

        class View(CampaignScopedResponseMixin, APIView):
            def get(self, request):
                from products.models import Category
                from products.serializers import CategorySerializer
                from .auth import get_mobile_customer

                customer = get_mobile_customer(request)  # None = guest: catalogue without prices

                categories = Category.objects.filter(is_active=True).order_by("name")
                from products.campaign_access import hidden_campaign_category_ids
                categories = categories.exclude(pk__in=hidden_category_ids(customer))
                serializer = CategorySerializer(
                    categories,
                    many=True,
                    context={"customer": customer, "request": request},
                )
                return Response(serializer.data)

        return View.as_view()


class MobileProductsAPIView:
    @staticmethod
    def as_view():
        from rest_framework.views import APIView
        from rest_framework.response import Response
        from products.campaign_access import CampaignScopedResponseMixin

        class View(CampaignScopedResponseMixin, APIView):
            def get(self, request):
                from django.db.models import Q
                from django.utils import timezone

                from products.models import Product
                from new_arrivals.models import NewArrival
                from products.serializers import ProductSerializer
                from products.views import (
                    _local_store_ready_only,
                    _collapse_color_variant_groups,
                    DEFAULT_PAGE_SIZE,
                    MAX_PAGE_SIZE,
                )
                from .auth import get_mobile_customer

                customer = get_mobile_customer(request)  # None = guest: catalogue without prices

                category_id = request.GET.get("category_id")
                search = request.GET.get("search")
                from products.campaign_access import hidden_campaign_category_ids
                hidden = hidden_category_ids(customer)
                if str(category_id).isascii() and str(category_id).isdigit() and len(str(category_id)) <= 16 and int(category_id) in hidden:
                    return Response({'error': 'CATEGORY_NOT_FOUND'}, status=404)

                try:
                    page = max(1, int(request.GET.get("page", 1)))
                    page_size = max(1, int(request.GET.get("page_size", DEFAULT_PAGE_SIZE)))
                except (TypeError, ValueError):
                    return Response({"error": "INVALID_PAGINATION"}, status=400)

                page_size = min(page_size, MAX_PAGE_SIZE)

                products = Product.objects.filter(
                    is_active=True
                ).exclude(category_id__in=hidden).select_related("category")

                if str(category_id) == "1051":
                    today = timezone.localdate()
                    product_ids = (
                        NewArrival.objects
                        .filter(
                            status=NewArrival.Status.ACTIVE,
                            start_date__lte=today,
                        )
                        .filter(
                            Q(end_date__isnull=True) |
                            Q(end_date__gte=today)
                        )
                        .values_list("product_id", flat=True)
                    )
                    products = products.filter(id__in=product_ids)

                elif category_id:
                    products = products.filter(category_id=category_id)

                if search:
                    products = products.filter(name__icontains=search)

                if category_id:
                    products = list(
                        products.order_by("-category_sort_order", "name")
                    )
                else:
                    products = list(
                        products.order_by("-home_sort_order", "name")
                    )

                if str(category_id) != "1051":
                    products = _local_store_ready_only(products, customer) if customer else guest_in_stock(products)

                products = _collapse_color_variant_groups(products)

                total = len(products)

                start = (page - 1) * page_size
                end = start + page_size
                products = products[start:end]

                serializer = ProductSerializer(
                    products,
                    many=True,
                    context={
                        "customer": customer,
                        "request": request,
                    },
                )

                items = serializer.data
                if customer is None:
                    items = [strip_prices(dict(item)) for item in items]

                return Response({
                    "page": page,
                    "page_size": page_size,
                    "total": total,
                    "items": items,
                })

        return View.as_view()


def mobile_product_detail(request, product_id):
    from products.models import Product
    from products.serializers import ProductSerializer
    from .auth import get_mobile_customer

    customer = get_mobile_customer(request)  # None = guest: catalogue without prices

    try:
        product = (
            Product.objects
            .select_related("category")
            .prefetch_related("color_variants__variant")
            .get(id=product_id, is_active=True)
        )
    except Product.DoesNotExist:
        return JsonResponse({"error": "PRODUCT_NOT_FOUND"}, status=404)

    context = {
        "customer": customer,
        "request": request,
    }

    product_data = ProductSerializer(
        product,
        context=context,
    ).data

    variants = []
    for relation in product.color_variants.filter(
        is_active=True,
        variant__is_active=True,
    ).order_by("sort_order", "id"):
        variants.append({
            "id": relation.variant_id,
            "color_name": relation.color_name,
            "sort_order": relation.sort_order,
            "product": ProductSerializer(
                relation.variant,
                context=context,
            ).data,
        })

    similar_qs = (
        Product.objects
        .filter(
            category=product.category,
            is_active=True,
        )
        .exclude(id=product.id)
        .select_related("category")
        .order_by("-home_sort_order", "name")[:6]
    )

    similar_products = ProductSerializer(
        similar_qs,
        many=True,
        context=context,
    ).data

    if customer is None:
        strip_prices(product_data)
        for variant in variants:
            strip_prices(variant["product"])
        similar_products = [strip_prices(dict(item)) for item in similar_products]

    return JsonResponse({
        "ok": True,
        "product": product_data,
        "variants": variants,
        "similar_products": similar_products,
    })


class MobileCartAPIView:
    @staticmethod
    def as_view():
        from rest_framework.views import APIView
        from rest_framework.response import Response

        class View(APIView):
            def get(self, request):
                from decimal import Decimal
                from cart.serializers import CartItemSerializer
                from pricing.services import calculate_final_price
                from .auth import get_mobile_customer

                customer = get_mobile_customer(request)
                if customer is None:
                    return Response({"error": "UNAUTHORIZED"}, status=401)

                from django.db import transaction
                from cart.services import lock_customer_cart
                from cart.snapshots import cart_snapshot
                from cart.quotes import attach_quote_cookie
                with transaction.atomic():
                    customer, cart, items = lock_customer_cart(customer)
                    snapshot = cart_snapshot(customer, items, use_cashback=request.query_params.get("use_cashback") in ("1", "true"))
                return attach_quote_cookie(Response(snapshot), snapshot["checkout_quote"])

        return View.as_view()


class MobileCartAddAPIView:
    @staticmethod
    def as_view():
        from rest_framework.views import APIView
        from rest_framework.response import Response
        from rest_framework import status

        class View(APIView):
            def post(self, request):
                from products.models import Product
                from cart.services import add_to_cart
                from cart.serializers import CartItemSerializer
                from .auth import get_mobile_customer

                customer = get_mobile_customer(request)
                if customer is None:
                    return Response({"error": "UNAUTHORIZED"}, status=401)

                sap_id = request.data.get("sap_id")
                source_type = request.data.get("source_type")

                try:
                    from cart.services import validate_quantity
                    quantity = validate_quantity(request.data.get("quantity", 1))
                except (TypeError, ValueError):
                    return Response({"error": "INVALID_QUANTITY"}, status=400)

                try:
                    product = Product.objects.get(
                        sap_id=sap_id,
                        is_active=True,
                    )
                except Product.DoesNotExist:
                    return Response({"error": "PRODUCT_NOT_FOUND"}, status=404)

                try:
                    item = add_to_cart(
                        customer,
                        product,
                        source_type,
                        quantity,
                    )
                except ValueError as exc:
                    return Response({"detail": str(exc)}, status=400)

                return Response(
                    CartItemSerializer(
                        item,
                        context={"customer": customer},
                    ).data,
                    status=status.HTTP_201_CREATED,
                )

        return View.as_view()


@csrf_exempt
def mobile_cart_update(request, item_id):
    from cart.models import CartItem
    from cart.services import update_cart_item_quantity
    from cart.serializers import CartItemSerializer
    from .auth import get_mobile_customer

    customer = get_mobile_customer(request)
    if customer is None:
        return JsonResponse({"error": "UNAUTHORIZED"}, status=401)

    if request.method != "PATCH":
        return JsonResponse({"error": "METHOD_NOT_ALLOWED"}, status=405)

    try:
        data = json.loads(request.body or "{}")
        from cart.services import validate_quantity
        quantity = validate_quantity(data.get("quantity"))
    except (json.JSONDecodeError, TypeError, ValueError):
        return JsonResponse({"error": "INVALID_QUANTITY"}, status=400)

    if quantity < 1:
        return JsonResponse({"error": "INVALID_QUANTITY"}, status=400)

    try:
        item = CartItem.objects.select_related("cart").get(
            id=item_id,
            cart__customer=customer,
        )
    except CartItem.DoesNotExist:
        return JsonResponse({"error": "CART_ITEM_NOT_FOUND"}, status=404)

    try:
        item = update_cart_item_quantity(item, quantity)
    except ValueError as exc:
        return JsonResponse({"detail": str(exc)}, status=400)

    return JsonResponse(
        CartItemSerializer(item, context={"customer": customer}).data
    )


@csrf_exempt
def mobile_cart_remove(request, item_id):
    from cart.models import CartItem
    from .auth import get_mobile_customer

    customer = get_mobile_customer(request)
    if customer is None:
        return JsonResponse({"error": "UNAUTHORIZED"}, status=401)

    if request.method != "DELETE":
        return JsonResponse({"error": "METHOD_NOT_ALLOWED"}, status=405)

    from cart.services import remove_cart_items
    deleted = remove_cart_items(customer, item_id)

    if not deleted:
        return JsonResponse({"error": "CART_ITEM_NOT_FOUND"}, status=404)

    return JsonResponse({"ok": True})


def mobile_orders(request):
    from orders.serializers import OrderSerializer
    from .auth import get_mobile_customer

    customer = get_mobile_customer(request)
    if customer is None:
        return JsonResponse({"error": "UNAUTHORIZED"}, status=401)

    if request.method != "GET":
        return JsonResponse({"error": "METHOD_NOT_ALLOWED"}, status=405)

    orders = customer.orders.prefetch_related("items").all()

    return JsonResponse({
        "items": OrderSerializer(orders, many=True).data
    })


def mobile_order_detail(request, order_number):
    from orders.models import Order
    from orders.serializers import OrderSerializer
    from .auth import get_mobile_customer

    customer = get_mobile_customer(request)
    if customer is None:
        return JsonResponse({"error": "UNAUTHORIZED"}, status=401)

    if request.method != "GET":
        return JsonResponse({"error": "METHOD_NOT_ALLOWED"}, status=405)

    try:
        order = customer.orders.prefetch_related("items").get(
            order_number=order_number
        )
    except Order.DoesNotExist:
        return JsonResponse({"error": "ORDER_NOT_FOUND"}, status=404)

    return JsonResponse({
        "order": OrderSerializer(order).data
    })


@csrf_exempt
def mobile_checkout(request):
    from django.db import transaction
    from orders.services import create_order_from_cart
    from orders.serializers import OrderSerializer
    from .auth import get_mobile_customer

    customer = get_mobile_customer(request)
    if customer is None:
        return JsonResponse({"error": "UNAUTHORIZED"}, status=401)

    if request.method != "POST":
        return JsonResponse({"error": "METHOD_NOT_ALLOWED"}, status=405)

    try:
        data = json.loads(request.body or "{}")
        if not isinstance(data, dict):
            return JsonResponse({"error": "INVALID_REQUEST"}, status=400)
    except (json.JSONDecodeError, UnicodeDecodeError):
        return JsonResponse({"error": "INVALID_REQUEST"}, status=400)
    from cart.quotes import request_quote
    from cart.services import CartValidationError
    try:
        with transaction.atomic():
            order = create_order_from_cart(customer, checkout_quote=request_quote(data), currency=data.get('currency'),
                                           use_cashback=data.get('use_cashback', False), idempotency_key=data.get('idempotency_key'))
    except CartValidationError as exc:
        return JsonResponse(exc.response(), status=409)
    except ValueError as exc:
        return JsonResponse({"detail": str(exc)}, status=400)

    return JsonResponse(
        {
            "ok": True,
            "order": OrderSerializer(order).data,
        },
        status=201,
    )


def mobile_category_layout(request):
    from products.models import CategorySection
    from products.serializers import CategorySerializer
    from .auth import get_mobile_customer

    customer = get_mobile_customer(request)  # None = guest: catalogue without prices

    if request.method != "GET":
        return JsonResponse({"error": "METHOD_NOT_ALLOWED"}, status=405)

    sections = (
        CategorySection.objects
        .filter(is_active=True)
        .prefetch_related("items__category")
        .order_by("sort_order", "id")
    )

    from products.visibility import visible_configs
    sections = visible_configs(sections, customer) if customer else public_only(sections)
    result = []

    from products.campaign_access import hidden_campaign_category_ids, private_campaign_response
    hidden_campaigns = hidden_category_ids(customer)

    for section in sections:
        items = [
            item
            for item in section.items.all()
            if item.category.is_active and item.category_id not in hidden_campaigns
        ]
        items.sort(key=lambda item: (item.position, item.id))

        if not items and any(item.category_id in hidden_campaigns for item in section.items.all()):
            continue

        categories = [
            {
                "position": item.position,
                "category": CategorySerializer(
                    item.category,
                    context={
                        "customer": customer,
                        "request": request,
                    },
                ).data,
            }
            for item in items
        ]

        result.append({
            "id": section.id,
            "title": section.title,
            "layout_preset": section.layout_preset,
            "sort_order": section.sort_order,
            "categories": categories,
        })

    return private_campaign_response(JsonResponse({
        "sections": result,
    }))


def mobile_loyalty(request):
    """Cashback wallet for the mobile app: same payload as loyalty/api.py (mini app), bearer-token auth."""
    from core.currency import default_currency, ledger_amount, ledger_balances
    from loyalty.models import LoyaltyAccount
    from loyalty.services import settings_limit
    from loyalty.statistics import historical_percent, ledger_statistics
    from .auth import get_mobile_customer

    customer = get_mobile_customer(request)
    if customer is None:
        return JsonResponse({"error": "UNAUTHORIZED"}, status=401)
    if request.method != "GET":
        return JsonResponse({"error": "METHOD_NOT_ALLOWED"}, status=405)

    account = LoyaltyAccount.objects.filter(customer=customer).first()
    if not account:
        return JsonResponse({"error": "LOYALTY_ACCOUNT_NOT_READY"}, status=503)
    if account.currency != default_currency():
        return JsonResponse({"error": "WALLET_CURRENCY_MISMATCH"}, status=503)
    try:
        page = max(1, int(request.GET.get("page", 1)))
    except (TypeError, ValueError):
        return JsonResponse({"error": "INVALID_PAGE"}, status=400)

    size = 50
    entries = account.entries.select_related("order__cashback_record", "currency_conversion").all()
    items = []
    for e in entries[(page - 1) * size:page * size]:
        before, after = ledger_balances(e)
        items.append({
            "id": e.pk, "type": e.kind, "amount": str(ledger_amount(e)),
            "balance_before": str(before), "balance_after": str(after),
            "order_number": e.order.order_number if e.order else None,
            "cashback_percent": historical_percent(e), "description": e.description,
            "created_at": e.created_at.isoformat() if e.created_at else None,
        })
    return JsonResponse({
        "currency": default_currency(),
        "balance": str(account.balance),
        "available_balance": str(account.balance if account.status == "active" else 0),
        "status": account.status,
        "redemption_limit": str(settings_limit()),
        "statistics": ledger_statistics(account),
        "history": {"page": page, "page_size": size, "total": entries.count(), "items": items},
    }, json_dumps_params={"default": str})
