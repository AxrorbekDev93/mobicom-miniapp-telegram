from core.currency import convert, amount_expr, display, default_currency
from lototron.currency import coupon_value
import json

from django.contrib.auth.decorators import login_required
from django.db.models import Count, Sum, Avg, Q
from django.http import JsonResponse
from django.views.decorators.http import require_GET, require_POST

from customers.models import Customer
from .models import CouponTransaction, LototronCustomer


COUPON_VALUE = 2_000_000


def _customer_name(customer):
    return customer.full_name or customer.store_name or f"Mijoz #{customer.pk}"


@login_required
@require_GET
def customer_search(request):
    q = request.GET.get("q", "").strip()

    customers = LototronCustomer.objects.filter(is_active=True)

    if q:
        customers = customers.filter(
            Q(full_name__icontains=q)
            | Q(workplace__icontains=q)
            | Q(store_name__icontains=q)
            | Q(phone__icontains=q)
            | Q(external_id__icontains=q)
        )

    customers = customers.order_by("full_name")[:30]

    return JsonResponse({
        "results": [
            {
                "id": customer.id,
                "full_name": customer.full_name,
                "store_name": customer.store_name,
                "workplace": customer.workplace,
                "phone": customer.phone,
                "sap_id": customer.external_id,
            }
            for customer in customers
        ]
    })


@login_required
@require_POST
def create_coupon(request):
    try:
        data = json.loads(request.body or "{}")
    except json.JSONDecodeError:
        return JsonResponse(
            {"ok": False, "error": "JSON noto'g'ri."},
            status=400,
        )

    try:
        customer_id = int(data.get("customer_id"))
        coupon_count = int(data.get("coupon_count"))
    except (TypeError, ValueError):
        return JsonResponse(
            {"ok": False, "error": "Mijoz va kupon sonini to'g'ri kiriting."},
            status=400,
        )

    if coupon_count < 1:
        return JsonResponse(
            {"ok": False, "error": "Kupon soni kamida 1 ta bo'lishi kerak."},
            status=400,
        )

    # Tasodifiy juda katta qiymat kiritilishidan himoya.
    if coupon_count > 1000:
        return JsonResponse(
            {"ok": False, "error": "Kupon soni juda katta."},
            status=400,
        )

    try:
        customer = LototronCustomer.objects.get(pk=customer_id, is_active=True)
    except LototronCustomer.DoesNotExist:
        return JsonResponse(
            {"ok": False, "error": "Mijoz topilmadi."},
            status=404,
        )

    transaction = CouponTransaction.objects.create(
        lototron_customer=customer,
        coupon_count=coupon_count,
        coupon_value=coupon_value(),
        created_by=request.user,
    )

    return JsonResponse({
        "ok": True,
        "transaction": {
            "id": transaction.id,
            "customer_id": customer.id,
            "customer": _customer_name(customer),
            "coupon_count": transaction.coupon_count,
            "currency":default_currency(),
            "coupon_value":convert(transaction.coupon_value,transaction.currency),
            "total_amount":convert(transaction.total_amount,transaction.currency),
            "created_at": transaction.created_at.isoformat(),
        }
    })


@login_required
@require_GET
def history(request):
    transactions = (
        CouponTransaction.objects
        .select_related("lototron_customer", "created_by")
        .order_by("-created_at")[:200]
    )

    return JsonResponse({
        "results": [
            {
                "id": item.id,
                "customer_id": item.lototron_customer_id,
                "customer": _customer_name(item.lototron_customer),
                "store_name": item.lototron_customer.store_name,
                "phone": item.lototron_customer.phone,
                "coupon_count": item.coupon_count,
                "currency":default_currency(),
                "coupon_value":convert(item.coupon_value,item.currency),
                "total_amount":convert(item.total_amount,item.currency),
                "created_by": (
                    item.created_by.get_username()
                    if item.created_by
                    else None
                ),
                "created_at": item.created_at.isoformat(),
            }
            for item in transactions
        ]
    })


@login_required
@require_GET
def dashboard(request):
    transactions = CouponTransaction.objects.all()

    totals = transactions.aggregate(
        total_coupons=Sum("coupon_count"),
        total_amount=Sum(amount_expr('total_amount','currency')),
        transaction_count=Count("id"),
        average_coupons=Avg("coupon_count"),
    )

    customer_stats = (
        transactions
        .values(
            "lototron_customer_id",
            "lototron_customer__full_name",
            "lototron_customer__store_name",
            "lototron_customer__phone",
        )
        .annotate(
            coupon_count=Sum("coupon_count"),
            amount=Sum(amount_expr('total_amount','currency')),
            operations=Count("id"),
        )
    )

    total_customers = customer_stats.count()

    top_customers = customer_stats.order_by(
        "-coupon_count",
        "lototron_customer__full_name",
    )[:10]

    low_customers = customer_stats.order_by(
        "coupon_count",
        "lototron_customer__full_name",
    )[:10]

    def serialize_customer(row):
        return {
            "customer_id": row["lototron_customer_id"],
            "full_name": row["lototron_customer__full_name"],
            "store_name": row["lototron_customer__store_name"],
            "phone": row["lototron_customer__phone"],
            "coupon_count": row["coupon_count"],
            "amount": row["amount"],
            "operations": row["operations"],
        }

    return JsonResponse({
        "summary": {
            "total_coupons": totals["total_coupons"] or 0,
            "total_amount": totals["total_amount"] or 0,
            "customers": total_customers,
            "transactions": totals["transaction_count"] or 0,
            "average_coupons_per_transaction": round(
                float(totals["average_coupons"] or 0),
                2,
            ),
        },
        "top_customers": [
            serialize_customer(row)
            for row in top_customers
        ],
        "low_customers": [
            serialize_customer(row)
            for row in low_customers
        ],
    })


@login_required
@require_POST
def create_customer(request):
    try:
        data = json.loads(request.body or "{}")
    except json.JSONDecodeError:
        return JsonResponse(
            {"ok": False, "error": "JSON noto'g'ri."},
            status=400,
        )

    full_name = str(
        data.get("full_name") or ""
    ).strip()

    phone = str(
        data.get("phone") or ""
    ).strip()

    workplace = str(
        data.get("workplace") or ""
    ).strip()

    if not full_name:
        return JsonResponse(
            {
                "ok": False,
                "error": "Mijoz ismini kiriting."
            },
            status=400,
        )

    # Aynan ism + telefon bilan dublikat tekshiramiz
    duplicate = None

    if phone:
        duplicate = (
            LototronCustomer.objects
            .filter(
                full_name__iexact=full_name,
                phone=phone,
                is_active=True,
            )
            .first()
        )

    if duplicate:
        return JsonResponse(
            {
                "ok": False,
                "error": "Bu mijoz bazada mavjud.",
                "customer": {
                    "id": duplicate.id,
                    "full_name": duplicate.full_name,
                    "phone": duplicate.phone,
                    "workplace": duplicate.workplace,
                },
            },
            status=409,
        )

    customer = LototronCustomer.objects.create(
        full_name=full_name,
        phone=phone,
        workplace=workplace,
        is_active=True,
    )

    return JsonResponse(
        {
            "ok": True,
            "customer": {
                "id": customer.id,
                "full_name": customer.full_name,
                "phone": customer.phone,
                "workplace": customer.workplace,
            },
        },
        status=201,
    )


@login_required
@require_POST
def delete_transaction(request, transaction_id):
    try:
        transaction = CouponTransaction.objects.select_related(
            "lototron_customer"
        ).get(pk=transaction_id)

    except CouponTransaction.DoesNotExist:
        return JsonResponse(
            {
                "ok": False,
                "error": "Tranzaksiya topilmadi."
            },
            status=404,
        )

    deleted = {
        "id": transaction.id,
        "customer": transaction.lototron_customer.full_name,
        "coupon_count": transaction.coupon_count,
        "total_amount":convert(transaction.total_amount,transaction.currency),
    }

    transaction.delete()

    return JsonResponse({
        "ok": True,
        "deleted": deleted,
    })
