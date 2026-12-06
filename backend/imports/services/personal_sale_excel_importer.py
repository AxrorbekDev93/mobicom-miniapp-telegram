from .currency_validation import clean_price, validate_currency
from decimal import Decimal, InvalidOperation
from pathlib import Path
from datetime import datetime

from openpyxl import load_workbook
from django.db import transaction
from django.utils import timezone

from imports.models import ExcelImportLog
from customers.models import Customer
from products.models import Product
from sales.models import PersonalSale


REQUIRED_HEADERS = [
    "customer_sap_id",
    "sap_id",
    "old_price",
    "new_price",
    "percent",
    "starts_at",
    "ends_at",
]


def clean_str(value):
    if value is None:
        return ""
    return str(value).strip()


def clean_decimal(value):
    return clean_price(value)


def clean_datetime(value):
    if value is None or value == "":
        raise ValueError("datetime value is empty")
    if isinstance(value, datetime):
        dt = value
    else:
        raw = str(value).strip()
        for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d", "%d.%m.%Y %H:%M:%S", "%d.%m.%Y"):
            try:
                dt = datetime.strptime(raw, fmt)
                break
            except ValueError:
                dt = None
        if dt is None:
            raise ValueError(f"Invalid datetime format: {value}")
    if timezone.is_naive(dt):
        dt = timezone.make_aware(dt)
    return dt


@transaction.atomic
def import_personal_sales_from_excel(file_path: str):
    file_path = str(file_path)
    filename = Path(file_path).name

    log = ExcelImportLog.objects.create(
        import_type=ExcelImportLog.TYPE_PERSONAL_SALES,
        filename=filename,
        status=ExcelImportLog.STATUS_PENDING,
    )

    created_count = 0
    updated_count = 0
    error_count = 0
    error_messages = []

    try:
        wb = load_workbook(file_path)
        ws = wb.active

        headers = [clean_str(cell.value) for cell in ws[1]]
        missing = [h for h in REQUIRED_HEADERS if h not in headers]
        if missing:
            raise ValueError(f"Missing required headers: {', '.join(missing)}")

        header_index = {header: idx for idx, header in enumerate(headers)}
        import_currency = validate_currency(ws, header_index)
        total_rows = 0

        for row_num, row in enumerate(ws.iter_rows(min_row=2, values_only=True), start=2):
            if not any(row):
                continue

            total_rows += 1

            try:
                customer_sap_id = clean_str(row[header_index["customer_sap_id"]])
                sap_id = clean_str(row[header_index["sap_id"]])

                customer = Customer.objects.filter(sap_id=customer_sap_id).first()
                if not customer:
                    raise ValueError(f"Customer with sap_id={customer_sap_id} not found")

                product = Product.objects.filter(sap_id=sap_id).first()
                if not product:
                    raise ValueError(f"Product with sap_id={sap_id} not found")

                old_price = clean_decimal(row[header_index["old_price"]])
                new_price = clean_decimal(row[header_index["new_price"]])
                percent = clean_decimal(row[header_index["percent"]])
                starts_at = clean_datetime(row[header_index["starts_at"]])
                ends_at = clean_datetime(row[header_index["ends_at"]])

                obj, was_created = PersonalSale.objects.update_or_create(
                    customer=customer,
                    product=product,
                    starts_at=starts_at,
                    ends_at=ends_at,
                    defaults={
                        "currency": import_currency,
                        "old_price": old_price,
                        "new_price": new_price,
                        "percent": percent,
                        "is_active": True,
                    },
                )

                if was_created:
                    created_count += 1
                else:
                    updated_count += 1

            except Exception as row_error:
                error_count += 1
                error_messages.append(f"Row {row_num}: {str(row_error)}")

        log.total_rows = total_rows
        log.created_count = created_count
        log.updated_count = updated_count
        log.error_count = error_count
        log.status = ExcelImportLog.STATUS_SUCCESS if error_count == 0 else ExcelImportLog.STATUS_FAILED
        log.message = "\n".join(error_messages[:100])
        log.save()

        return {
            "ok": error_count == 0,
            "log_id": log.id,
            "total_rows": total_rows,
            "created_count": created_count,
            "updated_count": updated_count,
            "error_count": error_count,
            "errors": error_messages[:20],
        }

    except Exception as e:
        log.status = ExcelImportLog.STATUS_FAILED
        log.message = str(e)
        log.save()
        return {
            "ok": False,
            "log_id": log.id,
            "error": str(e),
        }
