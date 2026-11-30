from decimal import Decimal

from django.utils import timezone

from debts.models import (
    DebtLedgerEntry,
    DebtDailyNotificationLog,
)


class DebtDailySessionCalculator:

    def __init__(self, session):
        self.session = session

    def collect_customer_ids(self):
        customer_ids = set()

        for batch in self.session.batches.all():
            rows = (batch.preview_json or {}).get("rows", [])

            for row in rows:
                payload = row.get("payload") or {}

                customer_id = payload.get("customer_id")

                if customer_id:
                    customer_ids.add(customer_id)

        return customer_ids


    def get_previous_balance(self, customer_id):
        previous_log = (
            DebtDailyNotificationLog.objects
            .filter(
                customer_id=customer_id,
                is_sent=True,
            )
            .exclude(session=self.session)
            .order_by("-created_at")
            .first()
        )

        if previous_log:
            return previous_log.balance_usd

        return None


    def calculate_customer_balance(self, customer_id):
        entries = (
            DebtLedgerEntry.objects
            .filter(
                customer_id=customer_id,
                status=DebtLedgerEntry.STATUS_CONFIRMED,
            )
            .order_by("tx_date", "id")
        )

        debt_sum = Decimal("0")
        payment_sum = Decimal("0")

        for entry in entries:
            if entry.tx_type == DebtLedgerEntry.TX_TYPE_DEBT:
                debt_sum += entry.amount_usd

            elif entry.tx_type == DebtLedgerEntry.TX_TYPE_PAYMENT:
                payment_sum += entry.amount_usd

        return debt_sum - payment_sum

    def run(self):
        customer_ids = self.collect_customer_ids()

        results = []

        for customer_id in customer_ids:
            balance = self.calculate_customer_balance(customer_id)

            previous_balance = self.get_previous_balance(customer_id)

            if balance <= 0:
                continue

            if previous_balance is not None and balance == previous_balance:
                continue

            results.append({
                "customer_id": customer_id,
                "balance": str(balance),
                "previous_balance": str(previous_balance) if previous_balance is not None else None,
            })

            DebtDailyNotificationLog.objects.update_or_create(
                session=self.session,
                customer_id=customer_id,
                defaults={
                    "balance_usd": balance,
                }
            )

        self.session.changed_customers_count = len(results)
        self.session.calculated_at = timezone.now()

        self.session.calculation_log = {
            "customers": results,
        }

        self.session.status = "ready"

        self.session.save(
            update_fields=[
                "changed_customers_count",
                "calculated_at",
                "calculation_log",
                "status",
            ]
        )

        return {
            "customers_count": len(customer_ids),
        }
