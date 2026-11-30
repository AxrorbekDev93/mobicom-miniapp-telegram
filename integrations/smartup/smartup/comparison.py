"""Three-way comparison, with explicit remote quantity policy and raw money.

Caller supplies the configured business policy (delivery_quant). Margin values
are compared as raw protocol values, not guessed discount amounts.
"""
from collections import defaultdict
from decimal import Decimal
from .errors import ValidationIssue
from .payload import number
from .margin_guard import zero_margin_key


def compare_three_way(original, sent_payload, sent_report, detail, *, quantity_field):
    if quantity_field not in ("delivery_quant", "sold_quant", "return_quant"):
        raise ValidationIssue("remote_quantity_policy_unknown")
    original_qty = defaultdict(Decimal)
    sent_qty = defaultdict(Decimal)
    remote_qty = defaultdict(Decimal)
    sent_prices, remote_prices = defaultdict(set), defaultdict(set)
    sent_margins, remote_margins = defaultdict(set), defaultdict(set)
    for line in original:
        original_qty[str(line["product_sap_id"])] += number(line["quantity"])
    lines = [line for line in sent_report["lines"] if number(line["sent_qty"]) > 0]
    indexed = []
    for fallback_index, line in enumerate(lines):
        for i in line.get("payload_indices", [fallback_index]):
            indexed.append((i, line))
    if sorted(i for i, _ in indexed) != list(range(len(sent_payload["product_ids"]))):
        raise ValidationIssue("sent_snapshot_missing")
    for i, line in indexed:
        code = str(line["code"])
        sent_qty[code] += number(sent_payload["quants"][i])
        sent_prices[code].add(str(number(sent_payload["prices"][i]).normalize()))
        sent_margins[code].add(zero_margin_key(sent_payload["margin_kinds"][i], sent_payload["margins"][i]))
    for line in detail["products"]:
        code = str(line["code"])
        remote_qty[code] += number(line[quantity_field])
        remote_prices[code].add(str(number(line["price"]).normalize()))
        remote_margins[code].add(zero_margin_key(line["margin_kind"], line["margin"]))
    quantity_totals = {key: defaultdict(Decimal) for key in ("delivery_quant", "sold_quant", "return_quant")}
    for line in detail["products"]:
        for key in quantity_totals:
            if key in line:
                quantity_totals[key][str(line["code"])] += number(line[key])
    result = []
    for code in sorted(set(original_qty) | set(sent_qty) | set(remote_qty)):
        requested, sent, final = original_qty[code], sent_qty[code], remote_qty[code]
        change = ("product_added" if not sent and final else "product_removed" if sent and not final
                  else "quantity_increased" if final > sent else "quantity_decreased" if final < sent else "unchanged")
        result.append({"code": code, "requested_qty": str(requested), "sent_qty": str(sent),
                       "final_qty": str(final), "system_shortage": str(requested - sent),
                       "remote_quantities": {k: str(v[code]) for k, v in quantity_totals.items()},
                       "post_sync_change": str(final - sent), "change": change,
                       "price_changed": sent_prices[code] != remote_prices[code],
                       "discount_changed": sent_margins[code] != remote_margins[code]})
    data = detail["deal_data"]
    missing = [key for key in ("total_amount", "state") if key not in data]
    return {"quantity_policy": quantity_field, "lines": result, "missing_fields": missing,
            "total_changed": (number(data["total_amount"]) != number(sent_payload["payment"]["total_amount"]))
                             if "total_amount" in data else None,
            "state_changed": str(data["state"]) != str(sent_payload["state"]) if "state" in data else None}
