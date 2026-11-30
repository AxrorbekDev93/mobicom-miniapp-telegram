from decimal import Decimal, InvalidOperation

from django.db import transaction
from django.utils import timezone
from openpyxl import load_workbook

from customers.models import Customer
from .models import CRMCustomerRow


REQUIRED_HEADERS = {
    "sap_id": ["sap id", "sap_id", "sap", "код", "kod"],
    "customer_name": ["mijoz", "мижоз", "client", "customer", "клиент"],
    "phone": ["telefon", "телефон", "phone", "raqam", "номер"],
}

OPTIONAL_HEADERS = {
    "store_name": ["do'kon", "dokon", "магазин", "store", "filial"],
    "store_code": ["store code", "store_code", "kod dokon", "код магазина"],
    "region": ["region", "hudud", "ҳудуд", "регион", "viloyat"],
    "sales_2025": ["2025", "2025 savdosi", "2025 продажи"],
    "sales_2026": ["2026", "2026 savdosi", "2026 продажи"],
    "note": ["crm izohi", "izoh", "note", "comment", "комментарий"],
}


def _clean(value):
    if value is None:
        return ""
    return str(value).strip()


def _normalize_header(value):
    return _clean(value).lower().replace("\n", " ").replace("  ", " ")


def _to_decimal(value):
    text = _clean(value).replace(" ", "").replace(",", ".")
    if not text:
        return Decimal("0")
    try:
        return Decimal(text)
    except InvalidOperation:
        return Decimal("0")


def _find_column(headers, variants):
    for idx, header in enumerate(headers):
        h = _normalize_header(header)
        for v in variants:
            if v in h:
                return idx
    return None


def import_crm_excel(batch):
    if not batch.file:
        batch.status = batch.STATUS_FAILED
        batch.result_log = {"error": "Excel fayl yuklanmagan"}
        batch.save(update_fields=["status", "result_log"])
        return batch

    wb = load_workbook(batch.file.path, data_only=True)
    ws = wb.active

    rows = list(ws.iter_rows(values_only=True))
    if not rows:
        batch.status = batch.STATUS_FAILED
        batch.result_log = {"error": "Excel bo‘sh"}
        batch.save(update_fields=["status", "result_log"])
        return batch

    header_row_index = None
    mapping = {}

    for i, row in enumerate(rows[:20]):
        headers = list(row)
        temp = {}
        for field, variants in REQUIRED_HEADERS.items():
            col = _find_column(headers, variants)
            if col is not None:
                temp[field] = col

        if len(temp) >= 2:
            for field, variants in OPTIONAL_HEADERS.items():
                col = _find_column(headers, variants)
                if col is not None:
                    temp[field] = col

            header_row_index = i
            mapping = temp
            break

    if header_row_index is None:
        batch.status = batch.STATUS_FAILED
        batch.result_log = {
            "error": "Header topilmadi. Kamida SAP ID, mijoz yoki telefon ustunlari kerak."
        }
        batch.save(update_fields=["status", "result_log"])
        return batch

    created = 0
    invalid = 0
    errors = []

    data_rows = rows[header_row_index + 1 :]

    with transaction.atomic():
        for excel_row_num, row in enumerate(data_rows, start=header_row_index + 2):
            sap_id = _clean(row[mapping["sap_id"]]) if "sap_id" in mapping and mapping["sap_id"] < len(row) else ""
            customer_name = _clean(row[mapping["customer_name"]]) if "customer_name" in mapping and mapping["customer_name"] < len(row) else ""
            phone = _clean(row[mapping["phone"]]) if "phone" in mapping and mapping["phone"] < len(row) else ""

            if not sap_id and not phone and not customer_name:
                continue

            if not sap_id:
                invalid += 1
                errors.append({"row": excel_row_num, "error": "SAP ID bo‘sh"})
                continue

            customer = Customer.objects.filter(sap_id=sap_id).first()
            if not customer and phone:
                customer = Customer.objects.filter(phone=phone).first()

            def val(field):
                col = mapping.get(field)
                if col is None or col >= len(row):
                    return ""
                return _clean(row[col])

            CRMCustomerRow.objects.create(
                import_batch=batch,
                customer=customer,
                sap_id=sap_id,
                customer_name=customer_name or (customer.full_name if customer else ""),
                phone=phone or (customer.phone if customer else ""),
                store_name=val("store_name") or (customer.store_name if customer else ""),
                store_code=val("store_code") or (customer.store_code if customer else ""),
                region=val("region") or (customer.region if customer else ""),
                sales_2025=_to_decimal(val("sales_2025")),
                sales_2026=_to_decimal(val("sales_2026")),
                note=val("note"),
                created_by=batch.uploaded_by,
            )
            created += 1

    batch.total_rows = len(data_rows)
    batch.imported_rows = created
    batch.invalid_rows = invalid
    batch.status = batch.STATUS_IMPORTED
    batch.result_log = {
        "header_row": header_row_index + 1,
        "mapping": mapping,
        "errors": errors[:100],
        "imported_at": timezone.now().isoformat(),
    }
    batch.save()

    return batch
