import fcntl
import json
import os
import signal
import time
from django.core.management.base import BaseCommand
from django.db import close_old_connections
from smartup.client import SmartupBiruniClient
from smartup.discovery import discover_orders
from smartup.pilot import validate_pilot_config
from smartup.playwright_finalizer import ThreadedPlaywrightFinalizer
from smartup.worker import run_once


class Command(BaseCommand):
    help = 'Mobicom Smartup autosend worker; exclusive process lock and persistent discovery cutover.'
    requires_system_checks = []

    def handle(self, *args, **options):
        from django.conf import settings
        if not settings.SMARTUP_WRITE_ENABLED:
            raise RuntimeError('pilot_write_disabled')
        lock = open(os.environ.get('SMARTUP_WORKER_LOCK', '/run/mobicom-smartup-pilot/worker.lock'), 'a')
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        from pathlib import Path
        from django.utils import timezone
        boundary_file = Path("/opt/mobicom-smartup/pilot-start-at")
        if not boundary_file.exists():
            with boundary_file.open("x") as boundary:
                boundary.write(timezone.now().isoformat())
                boundary.flush()
                os.fsync(boundary.fileno())
        settings.SMARTUP_INTEGRATION_START_AT = boundary_file.read_text().strip()
        from smartup.config import discovery_boundary
        if not getattr(settings, 'SMARTUP_PRODUCTION_CUTOVER_AT', ''):
            raise RuntimeError('production_cutover_required')
        cutover = discovery_boundary()
        allowed = validate_pilot_config()
        running = True
        def stop(*_):
            nonlocal running
            running = False
        signal.signal(signal.SIGTERM, stop)
        signal.signal(signal.SIGINT, stop)
        self.stdout.write(json.dumps({'event':'autosend_started','allowlist':sorted(allowed),'customer_mode':'explicit' if allowed else 'ALL','cutover':cutover.isoformat(),
            'expected_user_id':'108618','start_at':settings.SMARTUP_INTEGRATION_START_AT}), ending='\n')
        self.stdout.flush()
        last_compare = 0
        coverage_state = None
        while running:
            adapter = ThreadedPlaywrightFinalizer()
            try:
                close_old_connections()
                validate_pilot_config()
                from smartup.branch_review import process_pending as branch_pending, seed_reviews
                branch_pending(SmartupBiruniClient())
                seed_reviews()
                from smartup.manual_handoff import process_pending
                process_pending(SmartupBiruniClient())
                from smartup.order_routing import retry_order_routes
                retry_order_routes()
                discovered = discover_orders(limit=100, allowed_smartup_ids=allowed)
                worked = run_once(finalizer=adapter, lease_seconds=900, allowed_smartup_ids=allowed)
                if discovered or worked:
                    self.stdout.write(json.dumps({'event':'pilot_cycle','discovered':discovered,'processed':worked,
                        'finish_clicked':adapter.finish_clicked,'confirmation_clicked':adapter.confirm_clicked,
                        'save_attempted':adapter.save_attempted,'save_forwarded':adapter.save_forwarded}))
                    self.stdout.flush()
                if time.monotonic() - last_compare > 60:
                    from smartup.recovery import recover_pending_unknown
                    reader = SmartupBiruniClient()
                    recover_pending_unknown(reader)
                    from smartup.store_coverage import load_manifest, health
                    if load_manifest() is not None:
                        coverage = health()
                        encoded = json.dumps(coverage,sort_keys=True)
                        if encoded != coverage_state:
                            self.stdout.write(json.dumps({'event':'store_coverage_health',**coverage}))
                            self.stdout.flush()
                            coverage_state = encoded
                    last_compare = time.monotonic()
            except Exception:
                # Never log exception text: browser errors may include page/credential data.
                self.stderr.write('pilot_cycle_error; inspect persisted sync error code')
                self.stderr.flush()
            finally:
                try:
                    adapter.close()
                except Exception:
                    pass
                close_old_connections()
            for _ in range(10):
                if not running:
                    break
                time.sleep(1)
