"""Backward-compatible child deliveries; no remote calls or business guessing."""
import hashlib
import json
from django.db import transaction
from django.utils import timezone
from .models import SmartupOrderSync, SmartupOrderItemSnapshot, SyncStatus
from .errors import ValidationIssue


def split_by_store(root):
    from .discovery import SNAPSHOT_FIELDS
    with transaction.atomic():
        root = SmartupOrderSync.objects.select_for_update().get(pk=root.pk)
        if root.parent_id:
            raise ValidationIssue("split_not_safe")
        if root.children.exists():
            return list(root.children.order_by("store_code"))
        if root.write_started_at or root.smartup_order_id or root.lock_token or root.status not in (
                SyncStatus.PENDING, SyncStatus.BLOCKED, SyncStatus.DRY_RUN_READY):
            raise ValidationIssue("split_not_safe")
        groups = {}
        for item in root.original_items.order_by("source_order_item_id"):
            groups.setdefault(item.store_code, []).append(item)
        if len(groups) <= 1:
            return [root]
        if "" in groups:
            raise ValidationIssue("store_mapping_missing")
        children = []
        for code, items in sorted(groups.items()):
            child = SmartupOrderSync.objects.create(
                parent=root, store_code=code, mini_app_order_number=root.mini_app_order_number)
            rows = [{**{k: getattr(item, k) for k in SNAPSHOT_FIELDS},
                     "source_order_item_id": item.source_order_item_id} for item in items]
            SmartupOrderItemSnapshot.objects.bulk_create([
                SmartupOrderItemSnapshot(sync=child, **row) for row in rows])
            canonical = json.dumps(rows, default=str, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
            child.payload_hash = hashlib.sha256(canonical.encode()).hexdigest()
            # Full source total stays on the parent. Never assign the entire
            # parent discount independently to every child.
            child.save(update_fields=["payload_hash", "updated_at"])
            children.append(child)
        SmartupOrderSync.objects.filter(pk=root.pk).update(
            status=SyncStatus.PENDING, last_error_code="", last_error_message="", updated_at=timezone.now())
        return children


def refresh_parent(child):
    if not child.parent_id:
        return
    # Serialize sibling completion so the parent cannot keep a stale summary.
    parent = SmartupOrderSync.objects.select_for_update().get(pk=child.parent_id)
    statuses = list(parent.children.values_list("status", flat=True))
    if all(s == SyncStatus.COMPARED for s in statuses):
        status = SyncStatus.COMPARED
    elif all(s in (SyncStatus.SYNCED, SyncStatus.COMPARED) for s in statuses):
        status = SyncStatus.SYNCED
    elif all(s == SyncStatus.DRY_RUN_READY for s in statuses):
        status = SyncStatus.DRY_RUN_READY
    else:
        status = next((s for s in [SyncStatus.UNKNOWN_WRITE_RESULT, SyncStatus.MANUAL_REVIEW, SyncStatus.BLOCKED,
                                  SyncStatus.FAILED, SyncStatus.PROCESSING, SyncStatus.RETRY,
                                  SyncStatus.WAITING_SMARTUP, SyncStatus.COMPARING, SyncStatus.COMPARE_RETRY] if s in statuses), SyncStatus.PENDING)
    SmartupOrderSync.objects.filter(pk=parent.pk).update(status=status, updated_at=timezone.now())
