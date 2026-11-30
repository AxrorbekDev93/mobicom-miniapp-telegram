"""Archive adapter is deliberately not wired to a scheduler in stage one."""
from datetime import timedelta
from .client import SmartupUnavailable


def comparison_due_at(synced_at):
    return synced_at + timedelta(hours=24)


def reconcile_order(sync, client):
    snapshot = capture_archive_snapshot(sync, client)
    if snapshot is None:
        return {"archive_found": False, "comparison_finalized": False}
    return comparison_inputs(sync, snapshot)


def capture_archive_snapshot(sync, client):
    from .models import SmartupArchiveSnapshot
    from .protocol import SmartupActionResolver
    from .sanitize import sanitize
    from .errors import ValidationIssue
    if not sync.smartup_order_id:
        raise ValidationIssue("mapping_error")
    metadata, _ = client.get_archive_model()
    SmartupActionResolver().resolve(metadata, "view")
    if client.find_archive_order_by_id(sync.smartup_order_id) is None:
        return None
    detail = client.get_order_detail(sync.smartup_order_id)
    if detail.get("services_present"):
        raise ValidationIssue("remote_order_mismatch")
    if str(detail["deal_data"].get("deal_id")) != str(sync.smartup_order_id):
        raise ValidationIssue("remote_order_mismatch")
    return SmartupArchiveSnapshot.objects.create(
        sync=sync, smartup_order_id=sync.smartup_order_id,
        products=sanitize(detail["products"]), deal_data=sanitize(detail["deal_data"]), quantity_policy="unresolved")


def comparison_inputs(sync, archive_snapshot):
    """No guessed final quantity, no computed diff, no automatic compared state."""
    if archive_snapshot.sync_id != sync.pk:
        raise ValueError("Arxiv nusxasi boshqa buyurtmaga tegishli.")
    return {"original": list(sync.original_items.values()), "archive": archive_snapshot.products,
            "quantity_policy": "unresolved", "comparison_finalized": False}


def run_comparison_once(client, now=None, lease_seconds=180):
    """Bounded restart-safe READ worker. Unknown quantity semantics => review."""
    from uuid import uuid4
    from django.conf import settings
    from django.db.models import Q
    from django.utils import timezone
    from .config import integration_boundary
    from .models import SmartupOrderSync, SyncStatus
    from .comparison import compare_three_way
    from .errors import ValidationIssue
    from .sanitize import sanitize
    from . import monitoring
    boundary = integration_boundary()
    if boundary is None:
        return False
    if lease_seconds < 1:
        raise ValueError("Lease must be positive")
    now = now or timezone.now()
    eligible = (Q(status=SyncStatus.SYNCED, compare_after__lte=now) |
                Q(status=SyncStatus.COMPARE_RETRY, next_attempt_at__lte=now) |
                Q(status=SyncStatus.COMPARING, locked_until__lte=now))
    candidates = SmartupOrderSync.objects.filter(
        Q(order__created_at__gte=boundary) | Q(parent__order__created_at__gte=boundary),
        eligible, children__isnull=True).exclude(smartup_order_id="")
    pk = candidates.order_by("compare_after", "pk").values_list("pk", flat=True).first()
    if pk is None:
        return False
    token = uuid4()
    if not candidates.filter(pk=pk).update(status=SyncStatus.COMPARING, lock_token=token,
                                           locked_until=now + timedelta(seconds=lease_seconds)):
        return False
    job = SmartupOrderSync.objects.get(pk=pk)
    report, retry_at, compared_at = {}, None, None
    try:
        snapshot = capture_archive_snapshot(job, client)
        if snapshot is None:
            # Keep bounded polling (one day); absence is not proof of deletion.
            status, retry_at = SyncStatus.COMPARE_RETRY, now + timedelta(days=1)
            report = {"archive_found": False}
        else:
            try:
                sent = job.sent_snapshot
            except SmartupOrderSync.sent_snapshot.RelatedObjectDoesNotExist:
                raise ValidationIssue("sent_snapshot_missing") from None
            policy = getattr(settings, "SMARTUP_RECONCILIATION_QUANTITY_FIELD", "")
            report = compare_three_way(list(job.original_items.values()), sent.payload, sent.report,
                                      {"deal_data": snapshot.deal_data, "products": snapshot.products},
                                      quantity_field=policy)
            snapshot.quantity_policy = policy
            snapshot.save(update_fields=["quantity_policy"])
            status = SyncStatus.MANUAL_REVIEW if report["missing_fields"] else SyncStatus.COMPARED
            compared_at = now if status == SyncStatus.COMPARED else None
    except ValidationIssue as exc:
        status, report = SyncStatus.MANUAL_REVIEW, {"error_code": exc.code}
    except Exception:
        # No raw transport errors, payloads, or credentials in persisted errors.
        status, retry_at = SyncStatus.COMPARE_RETRY, now + timedelta(minutes=5)
        report = {"error_code": "comparison_read_failed"}
    changed = SmartupOrderSync.objects.filter(pk=pk, status=SyncStatus.COMPARING,
        lock_token=token, locked_until__gt=timezone.now()).update(
            status=status, comparison_report=sanitize(report), compared_at=compared_at,
            next_attempt_at=retry_at, lock_token=None, locked_until=None, updated_at=timezone.now())
    if changed:
        from django.db import transaction
        from .splitting import refresh_parent
        with transaction.atomic():
            refresh_parent(job)
        difference = any(row["change"] != "unchanged" or row["price_changed"] or row["discount_changed"]
                         for row in report.get("lines", [])) or report.get("total_changed") or report.get("state_changed")
        try:
            monitoring.safe_notify("reconciliation_difference" if difference else status, pk)
        except Exception:
            pass
    return True
