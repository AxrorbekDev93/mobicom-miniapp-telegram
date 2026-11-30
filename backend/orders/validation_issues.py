"""Read-only UI projection of connector evidence. Never calls Smartup or changes orders."""
import json
from decimal import Decimal, InvalidOperation
from django.db import connection


def number(value):
    try:
        result = Decimal(str(value))
        return str(result) if result.is_finite() and result >= 0 else None
    except (ValueError, TypeError, InvalidOperation):
        return None


def load_outcomes(order_ids):
    # Connector is a separate Django application sharing this database. Its optional
    # existing table is read directly: no registration, schema change or remote call.
    table = 'smartup_smartupvalidationoutcome'
    if not order_ids or table not in connection.introspection.table_names():
        return {}
    with connection.cursor() as cursor:
        cursor.execute(
            'SELECT order_id, evidence FROM smartup_smartupvalidationoutcome WHERE order_id IN ('
            + ','.join(['%s'] * len(order_ids)) + ')', list(order_ids))
        result = {}
        for order_id, evidence in cursor.fetchall():
            if isinstance(evidence, str):
                try:
                    evidence = json.loads(evidence)
                except (ValueError, TypeError):
                    continue
            if isinstance(evidence, dict):
                result[order_id] = evidence
        return result


def public_issues(order, evidence):
    if order.status != 'cancelled' or not isinstance(evidence, dict):
        return []
    items = list(order.items.all())
    result = []
    for line in evidence.get('lines', []):
        if not isinstance(line, dict):
            continue
        errors = [e for e in line.get('errors', []) if e in ('price_mismatch', 'zero_stock', 'insufficient_stock')]
        if not errors:
            continue
        item = next((i for i in items if str(i.pk) == str(line.get('source_order_item_id'))
                     and i.product_sap_id == line.get('code')), None)
        if item is None:
            continue  # Never expose evidence for an unrelated SKU/order item.
        result.append({
            'sap_id': item.product_sap_id, 'product_name': item.product_name,
            'source_type': item.source_type, 'store_code': item.store_code,
            'errors': errors, 'requested_quantity': number(line.get('requested_qty')),
            'available_quantity': number(line.get('available')),
            'old_price': number(line.get('mini_app_price')),
            'new_price': number(line.get('smartup_price')),
            'price_basis': 'base_price', 'observed_at': 'order_validation',
        })
    return result
