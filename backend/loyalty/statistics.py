"""Read-only, account-scoped ledger reporting. No inferred earnings or writes."""
from decimal import Decimal, InvalidOperation
from django.db.models import Q, Sum, Subquery
from django.utils import timezone
from core.currency import ledger_expr

ZERO = Decimal('0.00')

def ledger_statistics(account):
    entries = account.entries.all()
    earned = Q(kind='EARN') | Q(kind='REVERSAL', reversal_of__kind='EARN')
    spend_orders = entries.filter(kind='SPEND', order_id__isnull=False).values('order_id')
    # Same refund semantics as remaining_redemption(); ordinary adjustments are not spending.
    spent = (Q(kind='SPEND') | Q(kind='REVERSAL', reversal_of__kind='SPEND') |
             Q(kind='ADJUSTMENT', reference__startswith='smartup-refund:',
               order_id__in=Subquery(spend_orders)))
    totals = entries.aggregate(earned=Sum(ledger_expr(), filter=earned),
        spent=Sum(ledger_expr(), filter=spent),
        earned_today=Sum(ledger_expr(), filter=earned & Q(created_at__date=timezone.localdate())))
    return {'earned': str(totals['earned'] or ZERO),
            'spent': str(-(totals['spent'] or ZERO) or ZERO),
            'earned_today': str(totals['earned_today'] or ZERO)}

def historical_percent(entry):
    """Only a uniform rate from the immutable credited order snapshot is meaningful."""
    if entry.kind != 'EARN' or not entry.order_id:
        return None
    record = getattr(entry.order, 'cashback_record', None)
    if not record:
        return None
    try:
        rates = {Decimal(str(row['cashback_percent'])) for row in record.snapshot.get('items', [])
                 if Decimal(str(row.get('cashback_earned', 0))) > 0}
        if len(rates) == 1:
            rate = rates.pop()
            if rate.is_finite() and 0 <= rate <= 100:
                return str(rate)
    except (InvalidOperation, KeyError, TypeError, ValueError):
        pass
    return None
