from django.conf import settings
from . import monitoring
from .client import (StubSmartupClient, SmartupBiruniClient, SmartupUnavailable, TemporarySmartupError,
                     MappingError, InvalidPayloadError)
from .errors import SessionExpired, ValidationIssue, UnknownWriteResult, WriteNotReady, AuthenticationResponseError, SessionConfigurationError
from .models import SyncStatus
from .queue import claim_job, finish_error, finish_dry_run, reserve_future_write, finish_synced
from .preparation import prepare_order
from .finalizer import DisabledFinalizer
from .verification import verify_remote


def emit(event, job):
    try:
        monitoring.safe_notify(event, job.pk)
    except Exception:
        pass


def run_once(client=None, finalizer=None, lease_seconds=180, *, allowed_smartup_ids=None, sync_id=None):
    job = claim_job(lease_seconds=lease_seconds, allowed_smartup_ids=allowed_smartup_ids, sync_id=sync_id)
    if job is None:
        return False
    if client is None:
        # No configured session => keep stage-one offline behavior, zero HTTP.
        configured = getattr(settings, "SMARTUP_SESSION_COOKIE", "") or (
            getattr(settings, "SMARTUP_USERNAME", "") and getattr(settings, "SMARTUP_PASSWORD", ""))
        client = SmartupBiruniClient() if configured else StubSmartupClient()
    if finalizer is None:
        finalizer = DisabledFinalizer()

    report = None
    write_reserved = False
    try:
        if allowed_smartup_ids is not None:
            from .pilot import fresh_pilot_guard
            fresh_pilot_guard(job)
        if isinstance(client, StubSmartupClient):
            client.health_check()
            status, code = SyncStatus.WAITING_SMARTUP, "protocol_not_configured"
        else:
            payload, report = prepare_order(job, client)
            if not report.get("stock_ok", True):
                emit("partial_quantity", job)

            # Default va WRITE=false holatda avvalgi xavfsiz dry-run saqlanadi.
            if not getattr(settings, "SMARTUP_WRITE_ENABLED", False):
                if finish_dry_run(job, payload, report):
                    emit(
                        "smartup_recovered"
                        if job.last_error_code in ["session_expired", "smartup_unavailable"]
                        else "session_available",
                        job,
                    )
                    emit("dry_run_ready", job)
                return True

            # Write boshlanishidan OLDIN persistent marker.
            # Shu marker qo'yilgach timeout/noaniq natija avtomatik ikkinchi
            # Smartup POSTga olib kelmasligi kerak.
            if isinstance(finalizer, DisabledFinalizer):
                raise WriteNotReady()
            identity = client.refresh_automation_identity(room_id=payload["room_id"], representative_id=payload["user_id"])
            prepared = {"payload": payload, "report": report, "automation_identity": identity}
            stage = getattr(finalizer, "prepare", None)
            if stage is not None:
                stage(sync=job, prepared=prepared, client=client)
            # Missing capture-backed expected UI evidence blocks before write.
            preflight = getattr(finalizer, "preflight", None)
            if preflight is not None:
                preflight(prepared, client=client)
            if allowed_smartup_ids is not None:
                fresh_pilot_guard(job, payload)
            if not reserve_future_write(job, payload=payload, report=report):
                return True

            write_reserved = True
            emit("write_started", job)

            result = finalizer.finalize(
                sync=job,
                prepared=prepared,
                client=client,
            )

            smartup_order_id = str(result.smartup_order_id or "").strip()
            if not smartup_order_id:
                raise UnknownWriteResult()

            verify_remote(client, smartup_order_id, payload)
            if finish_synced(job, smartup_order_id=smartup_order_id):
                from .order_routing import route_synced_order
                route_synced_order(job)

                emit("synced", job)

            return True
    except SessionConfigurationError:
        status, code = SyncStatus.WAITING_SMARTUP, "session_configuration_error"
    except AuthenticationResponseError:
        status, code = SyncStatus.WAITING_SMARTUP, "authentication_response"
    except SessionExpired:
        status, code = SyncStatus.WAITING_SMARTUP, "session_expired"
    except SmartupUnavailable:
        status, code = SyncStatus.WAITING_SMARTUP, "smartup_unavailable"
    except ValidationIssue as exc:
        status, code, report = SyncStatus.BLOCKED, exc.code, exc.report

        if code == 'discount_source_mismatch' and not job.write_started_at:
            status = SyncStatus.RETRY

    except UnknownWriteResult:
        status, code = SyncStatus.UNKNOWN_WRITE_RESULT, "unknown_write_result"
    except WriteNotReady:
        status, code = SyncStatus.BLOCKED, "write_not_ready"
    except TemporarySmartupError:
        status, code = SyncStatus.RETRY, "temporary_error"
    except MappingError:
        status, code = SyncStatus.BLOCKED, "mapping_error"
    except InvalidPayloadError:
        status, code = SyncStatus.FAILED, "invalid_payload"
    except Exception:
        status, code = SyncStatus.RETRY, "unexpected_error"
    # Any exception after reservation may follow a committed remote write.
    if write_reserved:
        status, code = SyncStatus.UNKNOWN_WRITE_RESULT, "unknown_write_result"
    if finish_error(job, status=status, error_code=code, report=report):
        import json
        from .queue import ERROR_MESSAGES
        print(json.dumps({"event":"smartup_order_blocked" if status == SyncStatus.BLOCKED else "smartup_order_error",
                          "order_number":job.mini_app_order_number,"error_code":code,
                          "reason":ERROR_MESSAGES.get(code, "unexpected_error")}, ensure_ascii=False), flush=True)
        from .order_routing import route_customer_missing_order
        route_customer_missing_order(job)
        emit(code, job)
    return True
