"""Resolve verified identities on read; never create orders or money amounts."""
import logging
from datetime import datetime, time
from zoneinfo import ZoneInfo
from django.db import connections, DatabaseError
from django.db.models.functions import Trim

logger = logging.getLogger(__name__)

def product_history(customer):
    from .models import Customer
    identity = (customer.smartup_id or '').strip()
    if not identity or not customer.pk or not customer.is_active or customer.status != 'approved' or customer.telegram_id <= 0:
        return []
    owners = list(Customer.objects.annotate(history_identity=Trim('smartup_id')).filter(
        history_identity=identity).order_by('pk').values_list('pk', flat=True)[:2])
    if 'purchase_history' not in connections:
        return []
    if owners != [customer.pk]:
        from .history_identity import verified_shared_identity
        if not verified_shared_identity(customer,identity):
            return []
    try:
        with connections['purchase_history'].cursor() as cursor:
            cursor.execute('''SELECT product_code, SUM(quantity),
                MAX(purchase_date) FILTER (WHERE quantity > 0)
                FROM history.purchases WHERE customer_id = %s
                GROUP BY product_code HAVING SUM(quantity) > 0
                ORDER BY MAX(purchase_date) FILTER (WHERE quantity > 0) DESC, product_code
                LIMIT 1000''', [identity])
            return [{'sap_id': code, 'net_quantity': quantity,
                     'last_purchased_at': datetime.combine(day, time.min, tzinfo=ZoneInfo('Asia/Tashkent'))}
                    for code, quantity, day in cursor.fetchall()]
    except DatabaseError:
        logger.warning('Smartup purchase history is temporarily unavailable', exc_info=True)
        return []
