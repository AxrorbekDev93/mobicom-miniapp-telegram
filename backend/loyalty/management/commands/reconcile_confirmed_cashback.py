import json
from decimal import Decimal
from django.core.management.base import BaseCommand
from loyalty.models import OrderCashback, LoyaltyLedger
from loyalty.services import money, settle_order
from orders.models import Order


class Command(BaseCommand):
    help = 'Dry-run confirmed cashback reconciliation; --apply posts missing earnings through the ledger.'

    def add_arguments(self, parser):
        parser.add_argument('--apply', action='store_true')

    def handle(self, *args, **options):
        eligible = already = applied = 0
        missing = []
        total = Decimal('0.00')
        accounts = set()
        records = OrderCashback.objects.filter(order__status=Order.STATUS_CONFIRMED).select_related('order')
        for record in records.iterator():
            amount = money(record.snapshot.get('cashback_to_earn', 0))
            if amount <= 0:
                continue
            eligible += 1
            if LoyaltyLedger.objects.filter(order=record.order, kind='EARN').exists():
                already += 1
                continue
            total += amount
            missing.append({'order': record.order.order_number, 'customer_id': record.order.customer_id, 'amount': str(amount)})
            if options['apply']:
                # Rechecks status and idempotency under customer/order/account locks.
                entry = settle_order(record.order)
                if entry:
                    applied += 1
                    accounts.add(entry.account_id)
        self.stdout.write(json.dumps({'mode': 'apply' if options['apply'] else 'dry-run',
            'eligible_orders': eligible, 'already_earned': already, 'missing_earn': len(missing),
            'total_missing_cashback': str(total), 'settled_orders': applied,
            'accounts': len(accounts), 'orders': missing}))
