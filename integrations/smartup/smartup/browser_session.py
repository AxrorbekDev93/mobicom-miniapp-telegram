"""Bounded synchronous Playwright lock recovery, never an order-write retry.

Use a dedicated context with tracing, video, screenshots and request/console
logging disabled. lock_root must be a capture-backed locator scoped to the lock
panel. expected_page is a fresh DOM readiness check, not cached state.
"""
from urllib.parse import urlsplit
from django.conf import settings
from .errors import ValidationIssue


class SmartupLockRecovery:
    def __init__(self, page, *, lock_root, expected_page, recordings_disabled=False, timeout_ms=15000):
        self.page = page
        self.lock_root = lock_root
        self.expected_page = expected_page
        self.recordings_disabled = recordings_disabled
        self.timeout_ms = timeout_ms

    def _origin(self):
        url = urlsplit(self.page.url)
        if (url.scheme, url.netloc) != ('https', 'aksessuar.smartup.one'):
            raise ValidationIssue('browser_session_unavailable')

    def locked(self):
        self._origin()
        return self.lock_root.get_by_text('Заблокировано', exact=True).is_visible()

    def _settle(self):
        self.page.wait_for_load_state('domcontentloaded', timeout=self.timeout_ms)
        self.page.wait_for_load_state('networkidle', timeout=self.timeout_ms)
        self._origin()

    def _reload(self):
        self.page.reload(wait_until='domcontentloaded', timeout=self.timeout_ms)
        self._settle()

    def _ready(self):
        return not self.locked() and self.expected_page() is True

    def ensure_unlocked(self, client):
        # Do not propagate Playwright exceptions: they may include filled values,
        # request headers or DOM. No screenshot, storage_state export or raw logs.
        try:
            self._ensure_unlocked(client)
        except Exception:
            raise ValidationIssue('browser_session_unavailable') from None

    def _ensure_unlocked(self, client):
        if not self.locked():
            if not self._ready():
                raise ValidationIssue('browser_session_unavailable')
            return
        try:
            self._reload()
            if self._ready():
                return
        except Exception:
            pass
        self._origin()
        if not self.recordings_disabled:
            raise ValidationIssue('browser_session_unavailable')
        password = getattr(settings, 'SMARTUP_PASSWORD', '')
        field = self.lock_root.locator('input[type="password"]')
        try:
            if (self.locked() and password and field.count() == 1
                    and field.is_visible() and field.is_enabled() and field.is_editable()):
                field.fill(password, timeout=self.timeout_ms)
                self.lock_root.get_by_role('button', name='Вход', exact=True).click(timeout=self.timeout_ms)
                self._settle()
                if self._ready():
                    return
        except Exception:
            pass
        finally:
            password = None
            # Clear a still-visible failed unlock field; never expose its value.
            try:
                if field.count() == 1 and field.is_visible():
                    field.fill('', timeout=self.timeout_ms)
            except Exception:
                pass
        self._origin()
        client.login()
        provider = client.session_provider
        provider.headers()  # validate freshly authenticated runtime context
        self.page.context.add_cookies([{
            'name': 'JSESSIONID', 'value': provider.runtime_cookie,
            'url': 'https://aksessuar.smartup.one/', 'secure': True,
            'httpOnly': True, 'sameSite': 'Lax',
        }])
        self._reload()
        if not self._ready():
            raise ValidationIssue('browser_session_unavailable')
