"""Short DB transactions only; no client or monitoring calls in this module."""
from datetime import timedelta
import hashlib
import json
from uuid import uuid4

from django.db import transaction
from django.db.models import F, Q
from django.utils import timezone

from .config import integration_boundary
from .models import SmartupOrderSync, SmartupSyncAttempt, SmartupSentSnapshot, SyncStatus
from .splitting import refresh_parent
from .reconciliation import comparison_due_at
from .sanitize import sanitize

READY_STATUSES = [SyncStatus.PENDING, SyncStatus.RETRY, SyncStatus.WAITING_SMARTUP]
ERROR_MESSAGES = {
    "discount_rounding_exceeds_tolerance": "SKU chegirma rounding farqi tolerance chegarasidan katta",
    "pilot_allowlist_denied": "Pilot allowlist yo‘q yoki ruxsatdan keng",
    "pilot_customer_denied": "Mijoz explicit autosend allowlistga kiritilmagan",
    "pilot_boundary_denied": "Order pilot boshlanish chegarasidan tashqarida",
    "pilot_write_disabled": "Pilot write o‘chirilgan",
    "browser_layout_unsupported": "Rounding bir SKU uchun bir nechta qator talab qildi; Smartup split save tasdiqlanmagan",
    "discount_not_allowed": "Smartup mahsulot yoki narx turi chegirmaga ruxsat bermaydi",
    "order_cancelled": "Mini App buyurtmasi bekor qilingan",
    "financial_snapshot_missing": "Moliyaviy asl nusxa mavjud emas; qo‘lda tekshirish kerak",
    "discount_source_mismatch": "Order va chegirma manbasi summalari mos emas",
    "discount_source_invalid": "Chegirma manbasi yaroqsiz",
    "discount_mismatch": "Smartup yakuniy summa kutilgan summaga mos emas",
    "discount_exceeds_unit_price": "Dona chegirmasi uning narxidan oshdi",
    "discount_precision_unsupported": "Chegirma aniqligi qo‘llab-quvvatlanmaydi",
    "promotion_review_required": "Smartup aksiya yoki yuklamasi alohida tekshiruv talab qiladi",
    "legacy_queue_handoff_required": "Eski Smartup navbati bilan cutover tasdiqlanmagan",

    "zero_stock": "Yuborish uchun qoldiq mavjud emas",
    "split_not_safe": "Yuborish boshlangan buyurtmani bo‘lib bo‘lmaydi",
    "finalizer_margin_mismatch": "UI narx/chegirma/summa expected hisobga mos emas",
    "automation_identity_not_configured": "Automation account/context sozlanmagan",
    "automation_identity_mismatch": "Smartup account/context expected identityga mos emas",
    "automation_room_not_allowed": "Automation config workplacega ruxsat bermaydi",
    "session_room_not_allowed": "Smartup sessiyasida kerakli workplace ruxsati yo‘q",
    "session_representative_locked": "Smartup sessiyasi boshqa representative bilan cheklangan",
    "browser_session_unavailable": "Smartup browser sessiyasini tiklab bo‘lmadi",
    "finalizer_guard_mismatch": "Final forma tayyorlangan ma’lumotlarga mos emas",
    "remote_quantity_policy_unknown": "Smartup yakuniy miqdor qoidasi tasdiqlanmagan",
    "remote_order_mismatch": "Remote order yuborilgan nusxaga mos emas",
    "sent_snapshot_missing": "Yuborilgan nusxa topilmadi",

    "authentication_response": "Autentifikatsiya yoki kutilmagan HTML/redirect javobi. Session eskirgani tasdiqlanmagan.",
    "session_configuration_error": "Lokal session yoki header sozlamalari noto‘g‘ri.",
    "session_expired": "Smartup sessiyasi tugagan",
    "customer_room_missing": "Mijoz filialga biriktirilmagan",
    "store_customer_mismatch": "Filial mos emas",
    "validation_cancellation_pending": "Validation cancellation requires retry/review",
    "store_mapping_missing": "Filial mapping topilmadi",
    "store_not_eligible": "Filial auto-send uchun ruxsat etilmagan",
    "store_telegram_mapping_missing": "Filial Telegram yo‘nalishi to‘liq emas",
    "customer_mapping_missing": "Mijoz mapping topilmadi",
    "product_not_found": "Mahsulot topilmadi",
    "product_ambiguous": "Mahsulot kodi bir nechta topildi",
    "insufficient_stock": "Smartupda qoldiq yetarli emas",
    "price_mismatch": "Narx mos emas",
    "price_type_missing": "Narx turi topilmadi",
    "price_policy_unknown": "Narx siyosati sozlanmagan",
    "required_field_missing": "Majburiy identifikator yetishmaydi yoki yaroqsiz",
    "payment_policy_unknown": "Ushbu to‘lov turi qoidasi hali tasdiqlanmagan",
    "payment_context_missing": "To‘lov yoki sana ma’lumotlari yetishmaydi",
    "business_restriction": "Smartup biznes cheklovi mavjud",
    "multi_store_unsupported": "Ko‘p filialli buyurtmani bo‘lish qoidasi belgilanmagan",
    "write_not_ready": "Real yuborish ushbu bosqichda yopiq",
    "unknown_write_result": "Yuborish natijasi noma’lum. Qayta yuborishdan oldin qo‘lda tekshiring",
    "smartup_unavailable": "Smartup ishlashi kutilmoqda.",
    "temporary_error": "Vaqtinchalik xato. Qayta uriniladi.",
    "mapping_error": "Mahalliy va Smartup ma’lumotlari mosligini tekshiring.",
    "invalid_payload": "Yuboriladigan ma’lumotlar yaroqsiz.",
    "unexpected_error": "Kutilmagan xato. Qayta uriniladi.",
    "protocol_not_configured": "Smartup protokoli hali sozlanmagan.",
}


def claim_job(lease_seconds=60, now=None, *, allowed_smartup_ids=None, sync_id=None):
    boundary = integration_boundary()
    if boundary is None:
        return None
    if lease_seconds < 1:
        raise ValueError("Bandlik muddati musbat bo‘lishi kerak.")
    now = now or timezone.now()
    eligible = ((Q(status__in=READY_STATUSES) | Q(status=SyncStatus.BLOCKED, last_error_code='discount_source_mismatch'))
                & (Q(next_attempt_at__isnull=True) | Q(next_attempt_at__lte=now))
                & (Q(locked_until__isnull=True) | Q(locked_until__lte=now)))
    eligible |= Q(status=SyncStatus.PROCESSING, locked_until__lte=now)
    with transaction.atomic():
        # A process can die after committing the marker, before reporting a result.
        expired = SmartupOrderSync.objects.filter(
            status=SyncStatus.PROCESSING, write_started_at__isnull=False,
            locked_until__lte=now)
        expired_ids = list(expired.values_list("pk", flat=True))
        expired.update(status=SyncStatus.UNKNOWN_WRITE_RESULT, lock_token=None,
                       locked_until=None, next_attempt_at=None, telegram_next_attempt_at=now, updated_at=now,
                       last_error_code="unknown_write_result",
                       last_error_message=ERROR_MESSAGES["unknown_write_result"])
        SmartupSyncAttempt.objects.filter(sync_id__in=expired_ids, finished_at__isnull=True).update(
            outcome=SyncStatus.UNKNOWN_WRITE_RESULT, finished_at=now,
            error_code="unknown_write_result", error_message=ERROR_MESSAGES["unknown_write_result"])
        for expired_job in SmartupOrderSync.objects.filter(pk__in=expired_ids):
            refresh_parent(expired_job)
        candidates = SmartupOrderSync.objects.filter(
            (Q(order__created_at__gte=boundary) | Q(parent__order__created_at__gte=boundary)),
            eligible, children__isnull=True, write_started_at__isnull=True).filter(
            Q(order__smartup_restore_hold=False) | Q(parent__order__smartup_restore_hold=False))
        if allowed_smartup_ids:
            candidates = candidates.filter(Q(order__customer__smartup_id__in=allowed_smartup_ids) |
                                           Q(parent__order__customer__smartup_id__in=allowed_smartup_ids))
        if sync_id is not None:
            candidates = candidates.filter(pk=sync_id)
        job_id = candidates.order_by("pk").values_list("pk", flat=True).first()
        if job_id is None:
            return None
        token = uuid4()
        # Compare-and-set remains meaningful on SQLite, unlike select_for_update.
        changed = candidates.filter(pk=job_id).update(
            status=SyncStatus.PROCESSING, lock_token=token,
            locked_until=now + timedelta(seconds=lease_seconds),
            attempt_count=F("attempt_count") + 1, updated_at=now)
        if not changed:
            return None
        SmartupSyncAttempt.objects.filter(sync_id=job_id, finished_at__isnull=True).update(
            outcome=SmartupSyncAttempt.Outcome.EXPIRED, finished_at=now,
            error_code="lease_expired", error_message="Oldingi urinishning bandlik muddati tugagan.")
        job = SmartupOrderSync.objects.get(pk=job_id)
        SmartupSyncAttempt.objects.create(sync=job, number=job.attempt_count, lock_token=token)
        refresh_parent(job)
        return job


def backoff_seconds(attempt_count):
    return min(3600, 30 * (2 ** min(max(attempt_count - 1, 0), 7)))


def _finish(job, *, status, now, **values):
    with transaction.atomic():
        changed = SmartupOrderSync.objects.filter(
            pk=job.pk, status=SyncStatus.PROCESSING, lock_token=job.lock_token,
            locked_until__gt=now,
        ).update(status=status, lock_token=None, locked_until=None, updated_at=now, **values)
        if not changed:
            return False  # Expired/stale worker cannot overwrite the new owner.
        SmartupSyncAttempt.objects.filter(
            sync_id=job.pk, lock_token=job.lock_token, finished_at__isnull=True,
        ).update(outcome=status, finished_at=now,
                 error_code=values.get("last_error_code", ""),
                 error_message=values.get("last_error_message", ""))
        refresh_parent(job)
        return True


def finish_error(job, *, status, error_code, now=None, report=None):
    if status not in [SyncStatus.RETRY, SyncStatus.WAITING_SMARTUP, SyncStatus.BLOCKED, SyncStatus.FAILED, SyncStatus.UNKNOWN_WRITE_RESULT]:
        raise ValueError("Xato holati noto‘g‘ri.")
    now = now or timezone.now()
    # Only fixed error codes/messages are persisted; never str(exception).
    if error_code not in ERROR_MESSAGES:
        error_code = "unexpected_error"
    next_at = (now + timedelta(seconds=backoff_seconds(job.attempt_count))
               if status in [SyncStatus.RETRY, SyncStatus.WAITING_SMARTUP] else None)
    if error_code == 'discount_source_mismatch' and not job.write_started_at:
        status, next_at = SyncStatus.RETRY, now + timedelta(minutes=10)
    return _finish(job, status=status, now=now, next_attempt_at=next_at,
                   telegram_next_attempt_at=now,
                   last_error_code=error_code, last_error_message=ERROR_MESSAGES[error_code],
                   validation_report=sanitize(report or {}))


def finish_synced(job, smartup_order_id, now=None):
    """Future adapter hook; the stage-one stub never calls this."""
    if not isinstance(smartup_order_id, str) or not smartup_order_id.strip() or len(smartup_order_id) > 255:
        raise ValueError("Smartup buyurtma IDsi yaroqsiz.")
    now = now or timezone.now()
    with transaction.atomic():
        changed = _finish(job, status=SyncStatus.SYNCED, now=now,
                   smartup_order_id=smartup_order_id, synced_at=now, telegram_next_attempt_at=now,
                   compare_after=comparison_due_at(now), next_attempt_at=None,
                   last_error_code="", last_error_message="")
        if changed:
            from .sent_contract import enqueue_confirmed
            enqueue_confirmed(job, smartup_order_id, now)
        return changed


def finish_dry_run(job, payload, report, now=None):
    now = now or timezone.now()
    return _finish(job, status=SyncStatus.DRY_RUN_READY, now=now,
                   dry_run_payload=sanitize(payload), validation_report=sanitize(report),
                   payload_validated_at=now, next_attempt_at=None,
                   last_error_code="", last_error_message="")


def reserve_future_write(job, now=None, *, payload=None, report=None):
    """Commit the write-ahead guard and optional prepared evidence.

    A crashed/ambiguous write must never be picked up by normal lease recovery.
    This must commit before any future write HTTP call; only manual resolution
    may clear the marker after checking remote existence.
    """
    now = now or timezone.now()
    values = {"write_started_at": now, "updated_at": now}
    if payload is not None:
        values.update(dry_run_payload=sanitize(payload), validation_report=sanitize(report or {}),
                      payload_validated_at=now)
    with transaction.atomic():
        from orders.models import Order
        source = job.source_order
        source = Order.objects.select_for_update().get(pk=source.pk)
        if source.smartup_restore_hold or source.status == Order.STATUS_CANCELLED:
            return False
        changed = SmartupOrderSync.objects.filter(
            pk=job.pk, status=SyncStatus.PROCESSING, lock_token=job.lock_token,
            locked_until__gt=now, write_started_at__isnull=True,
        ).update(**values)
        if not changed:
            return False
        if payload is not None:
            clean = sanitize(payload)
            canonical = json.dumps(clean, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
            SmartupSentSnapshot.objects.create(
                sync=job, payload=clean, report=sanitize(report or {}),
                payload_hash=hashlib.sha256(canonical.encode()).hexdigest(),
                source_hash=job.payload_hash, attempt_number=job.attempt_count)
        return True
