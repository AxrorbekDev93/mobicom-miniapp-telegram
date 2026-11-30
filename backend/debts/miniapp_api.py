from decimal import Decimal
from datetime import timedelta

from django.http import JsonResponse
from django.views import View
from django.utils import timezone
from django.db.models import Sum

from customers.models import Customer
from debts.models import DebtLedgerEntry


class MiniAppDebtsAPIView(View):
    def get(self, request):
        telegram_id = request.GET.get("telegram_id")

        if not telegram_id:
            return JsonResponse({
                "ok": False,
                "error": "telegram_id_required"
            }, status=400)

        customer = Customer.objects.filter(
            telegram_id=str(telegram_id)
        ).first()

        if not customer:
            return JsonResponse({
                "ok": False,
                "error": "customer_not_found"
            }, status=404)

        debt_rows = DebtLedgerEntry.objects.filter(
            customer=customer,
            tx_type="debt",
            status="confirmed"
        ).order_by("-tx_date")

        total_debt = Decimal("0")
        upcoming_payment = Decimal("0")

        today = timezone.now().date()
        upcoming_limit = today + timedelta(days=7)

        active_items = []
        closed_items = []

        for debt in debt_rows:
            paid_total = DebtLedgerEntry.objects.filter(
                customer=customer,
                external_debt_id=debt.external_debt_id,
                tx_type="payment"
            ).aggregate(s=Sum("amount_usd"))["s"] or Decimal("0")

            remaining = Decimal(str(debt.amount_usd or 0)) - Decimal(str(paid_total or 0))

            item = {
                "external_debt_id": debt.external_debt_id,
                "store": getattr(debt.store, "name", None) or getattr(customer, "store_name", None) or "Mobicom showroom",
                "amount": float(debt.amount_usd or 0),
                "paid": float(paid_total or 0),
                "remaining": float(remaining),
                "tx_date": debt.tx_date.isoformat() if debt.tx_date else None,
                "due_date": debt.due_date.isoformat() if debt.due_date else None,
            }

            if remaining > 0:
                total_debt += remaining

                if debt.due_date and today <= debt.due_date <= upcoming_limit:
                    upcoming_payment += remaining

                active_items.append(item)
            else:
                closed_items.append(item)

        return JsonResponse({
            "ok": True,
            "customer": {
                "id": customer.id,
                "full_name": customer.full_name,
                "sap_id": customer.sap_id,
            },
            "summary": {
                "total_debt": float(total_debt),
                "upcoming_payment": float(upcoming_payment),
                "currency": "USD"
            },
            "active_debts": active_items,
            "closed_debts": closed_items
        })
