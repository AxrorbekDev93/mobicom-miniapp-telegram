"""Strict read-after-write checks. No 'latest order' heuristics or write retries."""
from collections import Counter
import re
from django.conf import settings
from .errors import UnknownWriteResult, ValidationIssue
from .payload import number
from .margin_guard import zero_margin_key


def parse_deal_id(response):
    # Narrow candidate parser only. The actual save envelope remains unverified;
    # this helper never turns an HTTP 200 or unrelated scalar into success.
    value = response.get("deal_id") if isinstance(response, dict) else None
    if isinstance(value, bool) or not re.fullmatch(r"[1-9][0-9]*", str(value)):
        raise UnknownWriteResult()
    return str(value)


def verify_detail(deal_id, detail, payload, *, quantity_field=None):
    if quantity_field not in ("delivery_quant", "sold_quant", "return_quant"):
        raise ValidationIssue("remote_quantity_policy_unknown")
    data = detail.get("deal_data", {})
    if str(data.get("deal_id")) != str(deal_id):
        raise ValidationIssue("remote_order_mismatch")
    for key in ("person_id", "room_id", "user_id", "state"):
        if key not in data or str(data[key]) != str(payload[key]):
            raise ValidationIssue("remote_order_mismatch")
    # deal_add saves the entered comment as a Marketing-authored history note;
    # deal_view.note is a separate extra-note field and may correctly be empty.
    history_match = any(n.get("note") == payload["note"] and
                        str(n.get("user_id")) == str(getattr(settings, "SMARTUP_EXPECTED_USER_ID", ""))
                        for n in detail.get("order_notes", []))
    if data.get("note") != payload["note"] and not history_match:
        raise ValidationIssue("remote_order_mismatch")
    if data.get("deal_time") and data["deal_time"] != payload.get("deal_date"):
        raise ValidationIssue("remote_order_mismatch")
    if "total_amount" not in data or number(data["total_amount"]) != number(payload["payment"]["total_amount"]):
        raise ValidationIssue("remote_order_mismatch")
    expected = Counter((str(pid), number(q), number(p), *zero_margin_key(str(kind), m))
                       for pid, q, p, kind, m in zip(payload["product_ids"], payload["quants"],
                           payload["prices"], payload["margin_kinds"], payload["margins"]))
    actual = Counter((str(p["product_id"]), number(p[quantity_field]), number(p["price"]),
                      *zero_margin_key(str(p["margin_kind"]), p["margin"])) for p in detail["products"])
    if actual != expected:
        raise ValidationIssue("remote_order_mismatch")
    return True


def verify_remote(client, deal_id, payload):
    detail = client.get_order_detail(deal_id)
    if detail.get("services_present"):
        raise ValidationIssue("remote_order_mismatch")
    if not detail.get("identity_echoed", True):
        if (client.find_archive_order_by_id(deal_id) is None
                and client.find_live_order_by_id(deal_id) is None):
            raise ValidationIssue("remote_lookup_empty")
    verify_detail(deal_id, detail, payload,
                  quantity_field=getattr(settings, "SMARTUP_CONFIRM_QUANTITY_FIELD", ""))
    return detail


def select_unique_candidate(candidates, payload, *, quantity_field, earliest, latest):
    """Candidates are already READ detail plus aware observed order datetime.

    An adapter must obtain a complete candidate window and parse remote dates;
    never pass a truncated 'latest N orders' list as exhaustive lookup evidence.
    """
    matches = []
    for candidate in candidates:
        if not earliest <= candidate["created_at"] <= latest:
            continue
        try:
            deal_id = parse_deal_id(candidate["detail"].get("deal_data"))
            verify_detail(deal_id, candidate["detail"], payload, quantity_field=quantity_field)
        except ValidationIssue as exc:
            if exc.code == "remote_quantity_policy_unknown":
                raise
            continue
        except (KeyError, UnknownWriteResult):
            continue
        matches.append(deal_id)
    if len(matches) != 1:
        raise ValidationIssue("remote_lookup_empty" if not matches else "remote_lookup_ambiguous")
    return matches[0]
