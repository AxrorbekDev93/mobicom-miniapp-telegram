import hashlib
import json

from django.db import transaction
from django.db.models import Exists, OuterRef
from orders.models import Order
from .config import discovery_boundary
from .models import SmartupOrderSync, SmartupOrderItemSnapshot

SNAPSHOT_FIELDS = (
    "product_sap_id", "product_name", "store_code", "store_name", "source_type",
    "quantity", "price_type", "base_price", "final_price", "discount_percent", "line_total",
)


def discover_orders(limit=100, *, allowed_smartup_ids=None):
    boundary = discovery_boundary()
    if boundary is None:
        return 0
    if limit < 1:
        raise ValueError("Buyurtmalar chegarasi musbat bo‘lishi kerak.")
    existing = SmartupOrderSync.objects.filter(order_id=OuterRef("pk"))
    orders = Order.objects.filter(created_at__gte=boundary, smartup_restore_hold=False).exclude(status=Order.STATUS_CANCELLED)
    if allowed_smartup_ids:
        orders = orders.filter(customer__smartup_id__in=allowed_smartup_ids)
    candidates = list(orders
                      .annotate(has_sync=Exists(existing)).filter(has_sync=False)
                      .order_by("pk").values_list("pk", flat=True)[:limit])
    created_count = 0
    for order_id in candidates:
        # Root record and all original rows commit together, or neither does.
        with transaction.atomic():
            order = Order.objects.select_for_update().get(pk=order_id, created_at__gte=boundary)
            if order.status == Order.STATUS_CANCELLED or order.smartup_restore_hold:
                continue
            if allowed_smartup_ids is not None:
                from .pilot import validate_pilot_order
                validate_pilot_order(order)
            sync, created = SmartupOrderSync.objects.get_or_create(
                order=order, defaults={"mini_app_order_number": order.order_number})
            if not created:
                continue
            rows = []
            for item in order.items.order_by("pk"):
                row = {field: getattr(item, field) for field in SNAPSHOT_FIELDS}
                row["source_order_item_id"] = item.pk
                rows.append(row)
            SmartupOrderItemSnapshot.objects.bulk_create([
                SmartupOrderItemSnapshot(sync=sync, **row) for row in rows])
            canonical = json.dumps(rows, default=str, ensure_ascii=False, sort_keys=True,
                                   separators=(",", ":"))
            from .financial_source import capture_source
            sync.original_amounts = capture_source(order, list(order.items.order_by("pk")))
            sync.payload_version = 2
            sync.payload_hash = hashlib.sha256((canonical + json.dumps(sync.original_amounts, sort_keys=True)).encode("utf-8")).hexdigest()
            sync.save(update_fields=["payload_hash", "payload_version", "original_amounts", "updated_at"])
            from .splitting import split_by_store
            from .errors import ValidationIssue
            try:
                split_by_store(sync)
            except ValidationIssue as exc:
                from .models import SyncStatus
                sync.status, sync.last_error_code = SyncStatus.BLOCKED, exc.code
                sync.save(update_fields=["status", "last_error_code", "updated_at"])
            created_count += 1
    return created_count
