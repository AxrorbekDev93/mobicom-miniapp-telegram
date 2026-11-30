import re
from .errors import ProtocolError, ValidationIssue

ADD_FORM = "/deal/deal_add+x"
PRODUCT_FORM = "/deal/deal_product_list+x"
ARCHIVE_FORM = "/deal/deal_his_list"
DETAIL_FORM = "/deal/deal_view+x"
PRODUCT_COLUMNS = (
    "product_id", "name", "quant", "price", "card_id", "card", "code", "region_id",
    "decimal", "producer_id", "exp_date_id", "exp_date", "class", "box_quant", "box_name",
    "weight_brutto", "weight_netto", "mml", "barcodes", "margin_enabled", "gathered_margins",
    "product_type_name1", "product_type_name2", "product_type_name3", "product_unit_id",
)
DETAIL_COLUMNS = ("product_id", "price_type_id", "price", "delivery_quant", "sold_quant",
                  "margin_kind", "margin", "name", "price_type", "currency_id", "warehouse",
                  "return_quant", "card", "exp_date", "region_id", "producer_id", "code", "mml", "box_quant")


def rows(data, columns):
    if not isinstance(data, list):
        raise ProtocolError()
    result = []
    for row in data:
        if not isinstance(row, list) or len(row) != len(columns):
            raise ProtocolError()
        result.append(dict(zip(columns, row)))
    return result


def matrix(data, columns):
    if data == []:
        return []
    if (not isinstance(data, list) or len(data) != len(columns)
            or not all(isinstance(col, list) for col in data)
            or len({len(col) for col in data}) != 1):
        raise ProtocolError()
    return rows([list(row) for row in zip(*data)], columns)


def model_envelope(data, expected_form):
    if (not isinstance(data, list) or len(data) != 3 or data[0] != "(^_^)"
            or not isinstance(data[1], dict) or not isinstance(data[2], dict)
            or data[1].get("form") != expected_form):
        raise ProtocolError()
    return data[1], data[2]


def table_response(data, columns):
    if not isinstance(data, dict) or "count" not in data or "data" not in data:
        raise ProtocolError()
    actual = data.get("column", columns)
    if actual != list(columns):
        raise ProtocolError()
    try:
        count = int(data["count"])
    except (ValueError, TypeError):
        raise ProtocolError() from None
    if count < 0:
        raise ProtocolError()
    return {"count": count, "rows": rows(data["data"], columns)}


def exact_id_filter(deal_id):
    if not re.fullmatch(r"[0-9]+", str(deal_id)) or int(deal_id) <= 0:
        raise ProtocolError()
    return ["deal_id", "=", str(deal_id)]


def exact_product(products, code):
    matches = [p for p in products if isinstance(p.get("code"), str) and p["code"] == code]
    if not matches:
        raise ValidationIssue("product_not_found")
    if len(matches) != 1:
        raise ValidationIssue("product_ambiguous")
    return matches[0]


class SmartupActionResolver:
    def resolve(self, metadata, key):
        form = metadata.get("form")
        if form not in [ADD_FORM, ARCHIVE_FORM]:
            raise ProtocolError()
        actions = matrix(metadata.get("actions", []), ["key", "title", "uri", "type"])
        matches = [a for a in actions if a["key"] == key]
        if len(matches) != 1:
            raise ProtocolError()
        action = matches[0]
        if key == "save" and form == ADD_FORM and not action["uri"]:
            return "/b" + form + "$save"
        if key == "view" and form == ARCHIVE_FORM and action["uri"] == DETAIL_FORM:
            return DETAIL_FORM
        # Explicit write URIs have not been captured; fail closed.
        raise ProtocolError()
