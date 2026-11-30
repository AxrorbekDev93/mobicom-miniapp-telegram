"""SELECT-only access to existing Connector tables; no worker Python dependency.

Exact table/column names come from production preflight, not mutable order models.
This layer has no model manager, save(), update(), delete() or schema operations.
"""
import json
from types import SimpleNamespace
from django.db import connection
from django.utils.dateparse import parse_datetime


class EvidenceNotFound(Exception):
    pass


_QUERIES = {
    'archive': ('SELECT id,products,quantity_policy,captured_at,smartup_order_id,deal_data FROM smartup_smartuparchivesnapshot WHERE id=%s', ('products','deal_data')),
    'corrections': ('SELECT id,correction_type,status,refund_amount,loyalty_transaction_id,created_at,processed_at,reason FROM smartup_smartupcorrection WHERE reconciliation_id=%s ORDER BY created_at,id', ('reason',)),
    'events': ('SELECT id,event,data,created_at FROM smartup_smartupreconciliationevent WHERE reconciliation_id=%s ORDER BY created_at,id', ('data',)),
}


def parse_json(value):
    if isinstance(value, str):
        try:
            return json.loads(value)
        except (ValueError, TypeError):
            return None
    return value


def record(values):
    values = dict(values)
    for key in ('checked_at', 'completed_at', 'created_at', 'processed_at', 'captured_at'):
        if isinstance(values.get(key), str):
            values[key] = parse_datetime(values[key])
    values['pk'] = values.get('id')
    return SimpleNamespace(**values)


def read(kind, identifier):
    sql, json_fields = _QUERIES[kind]
    with connection.cursor() as cursor:
        cursor.execute(sql, [identifier])
        names = [col[0] for col in cursor.description]
        rows = [dict(zip(names, row)) for row in cursor.fetchall()]
    for row in rows:
        for field in json_fields:
            row[field] = parse_json(row[field])
    return [record(row) for row in rows]
