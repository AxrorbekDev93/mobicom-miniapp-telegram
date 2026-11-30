from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
import re
from django.conf import settings
from .errors import InvalidPayloadError, ValidationIssue
from .protocol import exact_product, rows

ARRAY_FIELDS = ("product_unit_id", "product_ids", "mmls", "warehouses", "price_types", "currency_ids",
                "cards", "expiry_dates", "quants", "prices", "margins", "margin_kinds", "bonus_ids", "load_ids")


def number(value):
    try:
        result = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError):
        raise InvalidPayloadError() from None
    if not result.is_finite():
        raise InvalidPayloadError()
    return result


def validate_parallel_arrays(payload):
    if not isinstance(payload, dict) or any(not isinstance(payload.get(f), list) for f in ARRAY_FIELDS):
        raise InvalidPayloadError()
    if len({len(payload[f]) for f in ARRAY_FIELDS}) != 1 or not payload["product_ids"]:
        raise InvalidPayloadError()
    if payload.get("state") != "N" or not isinstance(payload.get("payment"), dict):
        raise InvalidPayloadError()
    def valid_id(value):
        return bool(re.fullmatch(r"[0-9]+", str(value))) and int(value) > 0
    for field in ["room_id", "user_id", "person_id", "expeditor_id"]:
        if not valid_id(payload.get(field)):
            raise ValidationIssue("required_field_missing", {"missing_field": field})
    for field in ["product_ids", "warehouses", "price_types"]:
        if any(not valid_id(value) for value in payload[field]):
            raise ValidationIssue("required_field_missing", {"missing_field": field})
    if any(not re.fullmatch(r"[0-9]+", str(value)) for value in payload["currency_ids"]):
        raise ValidationIssue("required_field_missing", {"missing_field": "currency_ids"})
    if not re.fullmatch(r"[0-9]+", str(payload["payment"].get("currency_id"))):
        raise ValidationIssue("payment_context_missing", {"missing_field": "currency_id"})
    for key in ["payment_type_id"]:
        if not valid_id(payload["payment"].get(key)):
            raise ValidationIssue("payment_context_missing", {"missing_field": key})
    if any(number(q) <= 0 for q in payload["quants"]) or any(number(p) < 0 for p in payload["prices"]):
        raise InvalidPayloadError()


def price_policy(local, catalog, report):
    policy = getattr(settings, "SMARTUP_PRICE_MISMATCH_POLICY", "block")
    if policy not in ["block", "warn"]:
        raise ValidationIssue("price_policy_unknown")
    if number(local) != number(catalog):
        report["price_match"] = False
        if policy == "block":
            raise ValidationIssue("price_mismatch", report)
        report["warnings"].append("Narx mos emas. Smartup katalog narxi ishlatildi.")


def build_order_payload(job, mapping, person_id, model, context, products, price_type):
    report = {"price_match": True, "stock_ok": True, "warnings": [], "lines": []}
    order_currency=getattr(job.source_order,'currency','UZS')
    if order_currency=='USD':
        # Fail before any remote write while a co-owned outgoing adapter still
        # stores six-decimal USD checkout units in a two-decimal snapshot.
        snapshot_model=job.original_items.model
        if any(snapshot_model._meta.get_field(field).decimal_places<6 for field in ('base_price','final_price')):
            raise ValidationIssue('usd_unit_precision_not_ready')
    required_mapping = ["smartup_workplace_code", "smartup_representative_code", "smartup_warehouse_code",
                        "price_type_id", "expeditor_id", "payment_type_id"]
    if any(not getattr(mapping, key) for key in required_mapping):
        raise ValidationIssue("store_mapping_missing")
    for key in ["deal_date", "delivery_date", "round_value"]:
        if model.get(key) in [None, ""]:
            raise ValidationIssue("payment_context_missing", {"missing_field": key})
    currency = price_type.get("currency_id")
    if currency in [None, ""]:
        raise ValidationIssue("payment_context_missing", {"missing_field": "currency_id"})
    payment_types = rows(context.get("payment_types"), ["id", "name", "currency_id"])
    if not any(str(p["id"]) == mapping.payment_type_id and str(p["currency_id"]) == str(currency) for p in payment_types):
        raise ValidationIssue("payment_context_missing", {"missing_field": "payment_type_id"})
    currencies = rows(context.get("currencies"), ["id", "name", "prefix", "suffix", "rate"])
    if not any(str(c["id"]) == str(currency) for c in currencies):
        raise ValidationIssue("payment_context_missing", {"missing_field": "currencies"})
    from .currency_units import require_order_currency
    require_order_currency(job.source_order,next(c for c in currencies if str(c['id'])==str(currency)))
    expeditors = rows(context.get("expeditors"), ["id", "expeditor_name"])
    if not any(str(e["id"]) == mapping.expeditor_id for e in expeditors):
        raise ValidationIssue("payment_context_missing", {"missing_field": "expeditor_id"})
    # Only the captured cash policy is known. Other configured IDs remain blocked
    # until consignment/deadline rules have an explicit fixture-backed policy.
    if mapping.payment_type_id != "1":
        raise ValidationIssue("payment_policy_unknown")
    # Do not silently ignore client bans, minimums, or special pricing restrictions.
    if context.get("bans"):
        raise ValidationIssue("business_restriction")
    try:
        precision = int(model["round_value"])
    except (TypeError, ValueError):
        raise InvalidPayloadError() from None
    if precision < 0 or precision > 6:
        raise InvalidPayloadError()
    if order_currency=='USD':precision=6
    payload = {f: [] for f in ARRAY_FIELDS}
    payload.update(deal_id=None, deal_date=model["deal_date"], delivery_date=model["delivery_date"],
                   room_id=mapping.smartup_workplace_code, user_id=mapping.smartup_representative_code,
                   person_id=person_id, expeditor_id=mapping.expeditor_id, contract_id=context.get("contract_id"),
                   invoice_id=None, bank_account_id=None, van_id=None, delivery_number=None,
                   state="N", note="Mini App | " + job.mini_app_order_number)
    if job.parent_id:
        payload["note"] += " / " + job.store_code
    from .financial_source import validate_source
    from .discounts import allocate_discount
    root = job.parent if job.parent_id else job
    originals = list(root.original_items.order_by("source_order_item_id"))
    source = root.original_amounts
    if hasattr(job, '_fresh_financial_source'):
        originals, source = job._fresh_originals, job._fresh_financial_source
    final = validate_source(source, originals)
    from .catalog_pricing import catalog_price, validate_catalog_source
    validate_catalog_source(originals, source)
    # Freeze economic allocation across the whole parent, before store partition.
    plan = allocate_discount([{"requested_qty": i.quantity, "sent_qty": i.quantity,
                               "catalog_price": catalog_price(i)} for i in originals], final, precision)
    allocation = {i.source_order_item_id: row for i, row in zip(originals, plan["lines"])}
    quantum = Decimal(1).scaleb(-precision)
    total = Decimal("0")
    used = {}
    snapshots = getattr(job, "_fresh_items", None) or list(job.original_items.order_by("source_order_item_id"))
    from .business_validation import validate_items
    validate_items(snapshots, products)
    for item in snapshots:
        product = exact_product(products, item.product_sap_id)
        qty, available, price = number(item.quantity), number(product["quant"]), number(product["price"])
        if qty <= 0 or price < 0:
            raise InvalidPayloadError()
        key = str(product["product_id"])

        already_used = used.get(key, Decimal("0"))
        remaining = max(Decimal("0"), available - already_used)
        send_qty = min(qty, remaining)
        shortage_qty = qty - send_qty

        used[key] = already_used + send_qty

        line = {
            "code": item.product_sap_id,
            "source_order_item_id": str(item.source_order_item_id),
            "mini_app_price": str(item.final_price),
            "smartup_price": str(price),
            "requested_qty": str(qty),
            "sent_qty": str(send_qty),
            "shortage_qty": str(shortage_qty),
            "available": str(available),
        }

        if shortage_qty > 0:
            report["stock_ok"] = False
            report["warnings"].append(
                f"{item.product_sap_id}: Smartup qoldig'i yetarli emas; "
                f"{qty} dan {send_qty} dona yuboriladi."
            )

        report["lines"].append(line)

        # Smartupga 0 dona qator yubormaymiz.
        if send_qty <= 0:
            continue

        # Outlet prices already include the outlet markdown. Additional order
        # discounts are allocated separately, without applying outlet twice.
        price_policy(catalog_price(item), price, report)
        if catalog_price(item) != price:
            # A warning alone cannot silently change a frozen parent's economics.
            raise ValidationIssue("price_mismatch", report)

        allocated = allocation[item.source_order_item_id]
        ordinary_units = allocated["requested_qty"] - allocated["remainder_units"]
        remainder_sent = max(0, int(send_qty) - ordinary_units)
        if send_qty != int(send_qty):
            raise ValidationIssue("discount_source_invalid", report)
        base_discount = allocated["unit_discount_base"]
        sent_discount = send_qty*base_discount + remainder_sent*quantum
        line.update({"payload_indices": [],
            "original_catalog_total": str(allocated["original_catalog_total"]),
            "original_discount_total": str(allocated["original_discount_total"]),
            "original_final_total": str(allocated["original_final_total"]),
            "sent_catalog_total": str(send_qty * price), "sent_discount_total": str(sent_discount),
            "sent_final_total": str(send_qty * price - sent_discount),
            "shortage_catalog_total": str(shortage_qty * price),
            "shortage_discount_total": str(allocated["original_discount_total"] - sent_discount)})
        # One row per resolved SKU; repeated source rows are aggregated below.
        line["payload_indices"] = [len(payload["product_ids"])]
        row = [None, product["product_id"], product.get("mml") or "N", mapping.smartup_warehouse_code,
               mapping.price_type_id, currency, product.get("card_id"), product.get("exp_date_id"),
               str(send_qty), str(price), "0", "P", None, None]
        for field, value in zip(ARRAY_FIELDS, row):
            payload[field].append(value)
    money_keys = ["original_catalog_total", "original_discount_total", "original_final_total",
                  "sent_catalog_total", "sent_discount_total", "sent_final_total",
                  "shortage_catalog_total", "shortage_discount_total"]
    for line in report["lines"]:
        if "original_catalog_total" not in line:  # a zero-stock row
            item = next(i for i in snapshots if str(i.source_order_item_id) == line["source_order_item_id"])
            allocated = allocation[item.source_order_item_id]
            for key in money_keys:
                line[key] = str(allocated.get(key, 0)) if key.startswith("original_") else "0"
            line["shortage_catalog_total"] = str(allocated["original_catalog_total"])
            line["shortage_discount_total"] = str(allocated["original_discount_total"])
            line["payload_indices"] = []
    report.update({key: str(sum((number(line[key]) for line in report["lines"]), Decimal(0))) for key in money_keys})
    if not payload["product_ids"]:
        raise ValidationIssue("zero_stock", report)
    # Collapse repeated SKU source rows before allocation, retaining audit links.
    unique = {f: [] for f in ARRAY_FIELDS}
    positions = {}
    for i, pid in enumerate(payload['product_ids']):
        key = str(pid)
        if key not in positions:
            positions[key] = len(unique['product_ids'])
            for field in ARRAY_FIELDS:
                unique[field].append(payload[field][i])
        else:
            j = positions[key]
            if any(str(unique[f][j]) != str(payload[f][i]) for f in ('prices','warehouses','price_types','cards','expiry_dates')):
                raise ValidationIssue('product_ambiguous', report)
            unique['quants'][j] = str(number(unique['quants'][j])+number(payload['quants'][i]))
        for line in report['lines']:
            if line['payload_indices'] == [i]:
                line['_sku_index'] = positions[key]
    for line in report['lines']:
        if '_sku_index' in line:
            line['payload_indices'] = [line.pop('_sku_index')]
    payload.update(unique)
    from .discounts import allocate_sku_margins
    wanted = number(report['sent_discount_total'])
    tolerance = '0.01' if order_currency=='USD' else getattr(settings, 'SMARTUP_DISCOUNT_ROUNDING_TOLERANCE', '10')
    sku_plan = allocate_sku_margins([
        {'quantity': q, 'price': price,
         'eligible': next(p for p in products if str(p['product_id']) == str(pid)).get('margin_enabled') == 'Y'
                     and price_type.get('margin_disabled') != 'Y'}
        for pid,q,price in zip(payload['product_ids'],payload['quants'],payload['prices'])],
        wanted, precision=precision, tolerance=tolerance)
    report['requested_sent_discount_total'] = str(wanted)
    report['requested_sent_final_total'] = report['sent_final_total']
    report['rounding_delta'] = str(sku_plan['rounding_delta'])
    report['rounding_tolerance'] = str(tolerance)
    report['sku_discount_allocations'] = []
    for i, margin in enumerate(sku_plan['unit_discounts']):
        payload['margins'][i] = str(-margin)
        payload['margin_kinds'][i] = 'A' if margin else 'P'
        report['sku_discount_allocations'].append({'product_id':str(payload['product_ids'][i]),
            'quantity':payload['quants'][i], 'unit_discount':str(margin),
            'line_discount':str(margin*number(payload['quants'][i]))})
    for line in report['lines']:
        line['requested_sent_discount_total'] = line['sent_discount_total']
        if line['payload_indices']:
            margin = sku_plan['unit_discounts'][line['payload_indices'][0]]
            actual_discount = margin*number(line['sent_qty'])
            line['sent_discount_total'] = str(actual_discount)
            line['sent_final_total'] = str(number(line['sent_catalog_total'])-actual_discount)
    report['sent_discount_total'] = str(sku_plan['applied_discount_total'])
    total = number(report['sent_catalog_total']) - sku_plan['applied_discount_total']
    report['sent_final_total'] = str(total)
    report['discount_policy'] = 'capacity_sku_bounded_amount_v3'
    report['margin_semantics'] = 'A_signed_per_unit'
    payload["payment"] = {"payment_type_id": mapping.payment_type_id, "currency_id": currency,
                          "total_amount": str(total), "consignment_amount": "", "consignment_date": ""}
    validate_parallel_arrays(payload)
    from .sent_contract import enrich_report
    enrich_report(job, payload, report, source)
    return payload, report
