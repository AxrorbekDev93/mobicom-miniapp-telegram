from .currency_validation import clean_price, validate_currency,lock_import_currency
from .dual_price import import_dual_prices
from decimal import Decimal, InvalidOperation
from pathlib import Path

from openpyxl import load_workbook
from django.db import transaction

from imports.models import ExcelImportLog
from products.models import Product


REQUIRED_HEADERS = [
    "sap_id",
    "price_tashkent",
    "price_navoiy",
    "price_viloyat",
]


def clean_str(value):
    if value is None:
        return ""
    return str(value).strip()


def clean_decimal(value):
    return clean_price(value)


@transaction.atomic
def import_prices_from_excel(file_path: str):
    lock_import_currency()
    file_path = str(file_path)
    filename = Path(file_path).name

    log = ExcelImportLog.objects.create(
        import_type=ExcelImportLog.TYPE_PRICES,
        filename=filename,
        status=ExcelImportLog.STATUS_PENDING,
    )

    updated_count = 0
    skipped_count = 0
    error_count = 0
    error_messages = []

    try:
        wb = load_workbook(file_path)
        ws = wb.active

        headers = [clean_str(cell.value) for cell in ws[1]]
        dual=import_dual_prices(ws,headers)
        if dual is not None:
            log.total_rows=dual['total_rows'];log.updated_count=dual['updated_count']
            log.skipped_count=dual.get('skipped_count',0)
            log.message=f"Excel narxi himoyalangan: {dual.get('skipped_count',0)} ta mahsulot o‘tkazib yuborildi."
            log.status=ExcelImportLog.STATUS_SUCCESS;log.save()
            return {'ok':True,'log_id':log.pk,'created_count':0,'error_count':0,'errors':[],**dual}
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
                sap_id = clean_str(row[header_index["sap_id"]])
                if not sap_id:
                    raise ValueError("sap_id is empty")

                product = Product.objects.select_for_update().filter(sap_id=sap_id).first()
                if not product:
                    raise ValueError(f"Product with sap_id={sap_id} not found")

                from products.fixed_price_models import FixedProductPrice
                if FixedProductPrice.objects.filter(product=product, is_active=True).exists():
                    skipped_count += 1
                    continue

                if product.currency != import_currency:
                    # Superseded embedded outlet values must not inherit the new
                    # base price unit. Original prices are retained in migration audit.
                    product.outlet_old_price=0;product.outlet_new_price=0;product.outlet_percent=0
                product.currency = import_currency
                # A USD-only refresh cannot leave a former paired UZS quote
                # looking current. It will reappear on the next dual import.
                product.price_tashkent_uzs=None;product.price_navoiy_uzs=None;product.price_viloyat_uzs=None
                product.dual_prices_updated_at=None
                product.price_tashkent = clean_decimal(row[header_index["price_tashkent"]])
                product.price_navoiy = clean_decimal(row[header_index["price_navoiy"]])
                product.price_viloyat = clean_decimal(row[header_index["price_viloyat"]])
                product.save(update_fields=[
                    "currency",
                    "price_tashkent_uzs", "price_navoiy_uzs", "price_viloyat_uzs", "dual_prices_updated_at",
                    "outlet_old_price", "outlet_new_price", "outlet_percent",
                    "price_tashkent",
                    "price_navoiy",
                    "price_viloyat",
                    "updated_at",
                ])

                updated_count += 1

            except Exception as row_error:
                error_count += 1
                error_messages.append(f"Row {row_num}: {str(row_error)}")

        log.total_rows = total_rows
        log.created_count = 0
        log.updated_count = updated_count
        log.skipped_count = skipped_count
        log.error_count = error_count
        log.status = ExcelImportLog.STATUS_SUCCESS if error_count == 0 else ExcelImportLog.STATUS_FAILED
        log.message = "\n".join(error_messages[:100] + ([f"Excel narxi himoyalangan: {skipped_count} ta mahsulot o‘tkazib yuborildi."] if skipped_count else []))
        log.save()

        return {
            "ok": error_count == 0,
            "log_id": log.id,
            "total_rows": total_rows,
            "created_count": 0,
            "updated_count": updated_count,
            "skipped_count": skipped_count,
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
