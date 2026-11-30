"""Controlled READ-only remote recovery; this module cannot issue a write."""
from django.db import transaction
from django.utils import timezone
from .models import SmartupOrderSync, SyncStatus
from .errors import ValidationIssue
from .verification import verify_remote
from .reconciliation import comparison_due_at
from .splitting import refresh_parent


def recover_unknown(sync_id, deal_id, client):
    job = SmartupOrderSync.objects.get(pk=sync_id)
    if job.status != SyncStatus.UNKNOWN_WRITE_RESULT or not job.write_started_at:
        raise ValidationIssue("recovery_not_safe")
    # Missing historical sent evidence requires manual review, never rebuilding
    # from current stock/prices or current mutable Mini App rows.
    try:
        snapshot = job.sent_snapshot
    except SmartupOrderSync.sent_snapshot.RelatedObjectDoesNotExist:
        raise ValidationIssue("sent_snapshot_missing") from None
    verify_remote(client, str(deal_id), snapshot.payload)
    now = timezone.now()
    with transaction.atomic():
        changed = SmartupOrderSync.objects.filter(
            pk=job.pk, status=SyncStatus.UNKNOWN_WRITE_RESULT,
            write_started_at=job.write_started_at, smartup_order_id="").update(
                status=SyncStatus.SYNCED, smartup_order_id=str(deal_id), synced_at=now, telegram_next_attempt_at=now,
                compare_after=comparison_due_at(now), next_attempt_at=None,
                last_error_code="", last_error_message="", updated_at=now)
        if changed:
            from .sent_contract import enqueue_confirmed
            enqueue_confirmed(job, str(deal_id), now)
            refresh_parent(job)

    if changed:
        from .order_routing import route_synced_order
        route_synced_order(job)

    return bool(changed)


def recover_pending_unknown(client, limit=20):
    """READ-only lookup of uncertain pilot writes; never clears a write marker."""
    from .pilot import validate_pilot_order
    from .config import integration_boundary
    jobs = SmartupOrderSync.objects.filter(status=SyncStatus.UNKNOWN_WRITE_RESULT,
                write_started_at__isnull=False, smartup_order_id="").order_by('pk')[:limit]
    recovered = 0
    for job in jobs:
        try:
            validate_pilot_order(job.source_order, job.sent_snapshot.payload)
            deal_id = client.find_order_for_payload(job.sent_snapshot.payload)
            if deal_id:
                recovered += bool(recover_unknown(job.pk, deal_id, client))
        except Exception:
            # Absence, ambiguity and changed remote state remain unknown; no retry write.
            continue
    return recovered
