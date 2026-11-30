from dataclasses import dataclass
from typing import Any

from .errors import WriteNotReady


@dataclass(frozen=True)
class FinalizeResult:
    smartup_order_id: str
    raw_result: Any = None


class SmartupFinalizer:
    """
    Smartupdagi oxirgi write/finalize bosqichi uchun boundary.

    Muhim:
    - customer/product/store resolution bu yerda qilinmaydi;
    - ostatka/narx hisoblanmaydi;
    - payload bu yerda qurilmaydi;
    - default holatda hech qanday write qilinmaydi.
    """

    def finalize(self, *, sync, prepared, client) -> FinalizeResult:
        raise WriteNotReady()


class DisabledFinalizer(SmartupFinalizer):
    pass


def validate_final_state(expected, observed):
    """Canonical UI adapter contract; missing fields never pass by omission."""
    from .errors import ValidationIssue
    fields = ("person_id", "room_id", "user_id", "sku_count", "quantities", "total", "discount", "state")
    if any(key not in expected or key not in observed or expected[key] != observed[key] for key in fields):
        raise ValidationIssue("finalizer_guard_mismatch")


class GuardedUIFinalizer(SmartupFinalizer):
    """Only the final semantic action, on an already prepared form.

    Adapter must use captured DOM/role/text selectors and return canonical
    state. No concrete Playwright adapter is enabled without protocol evidence.
    It must validate the confirmation before clicking and never retry clicks.
    Worker independently verifies the returned ID via remote READ.
    """
    def __init__(self, adapter, *, lock_recovery=None):
        self.adapter = adapter
        self.lock_recovery = lock_recovery

    def preflight(self, prepared, *, client=None):
        from .errors import ValidationIssue
        expected = prepared.get("expected_ui")
        if not expected:
            raise ValidationIssue("finalizer_guard_mismatch")
        if self.lock_recovery is not None:
            self.lock_recovery.ensure_unlocked(client)
        # Always obtain fresh state after reload/unlock/session replacement.
        observed = self.adapter.read_state()
        validate_final_state(expected, observed)
        if "payload" not in prepared or "automation_identity" not in prepared:
            raise ValidationIssue("finalizer_guard_mismatch")
        if "payload" in prepared:
            from .margin_guard import validate_margin_state
            from .identity import validate_browser_identity
            validate_margin_state(prepared["payload"], observed,
                                  discount_total=prepared["report"]["sent_discount_total"])
            validate_browser_identity(prepared.get("automation_identity"),
                                      observed.get("automation_identity"), prepared["payload"]["room_id"])

    def finalize(self, *, sync, prepared, client):
        self.preflight(prepared, client=client)
        result = self.adapter.finish_once()
        # Once finish was attempted, never reload/unlock and repeat it.
        if self.lock_recovery is not None and self.lock_recovery.locked():
            from .errors import UnknownWriteResult
            raise UnknownWriteResult()
        if self.adapter.confirmation_visible():
            if not self.adapter.is_expected_confirmation():
                from .errors import UnknownWriteResult
                raise UnknownWriteResult()
            result = self.adapter.confirm_once()
        from .verification import parse_deal_id
        return FinalizeResult(smartup_order_id=parse_deal_id(result))
