"""Audited production money source: payable includes redeemed, not earned cashback."""
from decimal import Decimal
from django.core.exceptions import ObjectDoesNotExist
from .errors import ValidationIssue
from .payload import number


def capture_source(order, items):
    try:
        cashback = order.cashback_record.snapshot
    except (AttributeError, ObjectDoesNotExist):
        cashback = {}
    summary = cashback.get('pricing_summary', {})
    cashback_values = {k: summary.get(k, cashback.get(k)) for k in
                       ('cashback_spent', 'amount_before_cashback', 'final_payable', 'cashback_to_earn')
                       if k in summary or k in cashback}
    conflict = any(k in summary and k in cashback and number(summary[k]) != number(cashback[k])
                   for k in ('cashback_spent', 'final_payable'))
    return {
        'version': 2, 'total_amount': str(order.total_amount), 'total_qty': order.total_qty,
        'line_total_sum': str(sum((number(i.line_total) for i in items), Decimal(0))),
        'base_total': str(sum((number(i.base_price) * i.quantity for i in items), Decimal(0))),
        'discount_breakdown': getattr(order, 'discount_breakdown', {}) or {},
        'cashback': cashback_values, 'cashback_source_conflict': conflict,
        'loyalty_items': cashback.get('items', []),
        'earned_calculation_version': cashback.get('earned_calculation_version'),
        'earned_calculation_source': cashback.get('earned_calculation_source'),
        'earned_state': cashback.get('earned_state'),
    }


def validate_source(source, items):
    from .errors import InvalidPayloadError
    try:
        return _validate_source(source, items)
    except (KeyError, TypeError, InvalidPayloadError):
        raise ValidationIssue('discount_source_mismatch') from None


def _validate_source(source, items):
    if source.get('version') != 2:
        raise ValidationIssue('financial_snapshot_missing')
    base = sum((number(i.base_price) * i.quantity for i in items), Decimal(0))
    lines = sum((number(i.line_total) for i in items), Decimal(0))
    qty = sum(i.quantity for i in items)
    if any(number(i.final_price) * i.quantity != number(i.line_total) for i in items):
        raise ValidationIssue('discount_source_mismatch')
    final = number(source['total_amount'])
    cashback = source.get('cashback', {})
    spent = number(cashback.get('cashback_spent', 0))
    if (number(source['base_total']) != base or number(source['line_total_sum']) != lines
            or source['total_qty'] != qty or source.get('cashback_source_conflict')
            or not 0 <= spent <= lines or not 0 <= final <= base):
        raise ValidationIssue('discount_source_mismatch')
    breakdown = source.get('discount_breakdown', {})
    before_cashback = lines
    if breakdown:
        before_cashback = number(breakdown['final_total'])
        if number(breakdown['subtotal']) != base or not 0 <= before_cashback <= lines:
            raise ValidationIssue('discount_source_mismatch')
        components = breakdown.get('components')
        if components is not None:
            values = components.values() if isinstance(components, dict) else components
        else:
            values = [value for key, value in breakdown.items()
                      if key not in ('subtotal', 'final_total', 'total_discount', 'cashback_spent')
                      and not key.startswith('amount_before_')]
        amounts = [number(value.get('amount', value.get('discount_amount', 0)))
                   if isinstance(value, dict) else number(value) for value in values]
        if any(value < 0 for value in amounts) or base - sum(amounts, Decimal(0)) != before_cashback:
            raise ValidationIssue('discount_source_mismatch')
    if final != before_cashback - spent:
        raise ValidationIssue('discount_source_mismatch')
    for key, expected in [('amount_before_cashback', before_cashback), ('final_payable', final)]:
        if key in cashback and number(cashback[key]) != expected:
            raise ValidationIssue('discount_source_mismatch')
    # cashback_to_earn is future credit, never deducted a second time.
    return final


def refresh_retry_source(job):
    """Retry reads the current production order; historical snapshots stay intact."""
    if job.last_error_code != 'discount_source_mismatch':
        return
    from orders.models import Order
    from types import SimpleNamespace
    from .discovery import SNAPSHOT_FIELDS
    root = job.parent if job.parent_id else job
    if job.write_started_at or root.write_started_at or root.children.filter(write_started_at__isnull=False).exists():
        raise ValidationIssue('split_not_safe')
    order = Order.objects.get(pk=root.order_id)
    items = list(order.items.order_by('pk'))
    if order.status == 'cancelled':
        raise ValidationIssue('order_cancelled')
    source = capture_source(order, items)
    validate_source(source, items)
    originals = [SimpleNamespace(source_order_item_id=i.pk, **{f: getattr(i, f) for f in SNAPSHOT_FIELDS}) for i in items]
    fresh_items = [i for i in originals if not job.parent_id or i.store_code == job.store_code]
    if not fresh_items:
        raise ValidationIssue('discount_source_mismatch')
    # Store partitions cannot be changed underneath already discovered children.
    old_codes = set(root.original_items.values_list('store_code', flat=True))
    if {i.store_code for i in originals} != old_codes:
        raise ValidationIssue('split_not_safe')
    job._fresh_originals, job._fresh_items, job._fresh_financial_source = originals, fresh_items, source
