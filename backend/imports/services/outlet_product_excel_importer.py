from .currency_validation import clean_price, validate_currency
from pathlib import Path
from openpyxl import load_workbook
from django.db import transaction

from imports.models import ExcelImportLog
from products.models import Product, Category
from sales.models import OutletSale


def _normalize(value):
    if value is None:
        return ""
    return str(value).strip()


def _to_number(value):
    return None if value is None or value == '' else clean_price(value)


def import_outlet_products_from_excel(file_path: str):
    log = ExcelImportLog.objects.create(
        import_type="outlet_products",
        filename=Path(file_path).name,
        status="processing",
        total_rows=0,
        created_count=0,
        updated_count=0,
        error_count=0,
        message="",
    )

    created_count = 0
    updated_count = 0
    error_count = 0
    total_rows = 0
    errors = []

    try:
        outlet_category, _ = Category.objects.get_or_create(
            slug="outlet",
            defaults={
                "name": "Outlet",
                "is_active": True,
                "sort_order": 0,
            },
        )

        wb = load_workbook(file_path)
        ws = wb.active

        header_row = next(ws.iter_rows(min_row=1, max_row=1, values_only=True), None)
        if not header_row:
            raise ValueError("Excel header topilmadi")

        headers = [_normalize(h).lower() for h in header_row]
        header_map = {h: i for i, h in enumerate(headers)}
        import_currency = validate_currency(ws, header_map)

        required = ["sap_id", "product_name", "old_price", "new_price", "percent"]
        for field in required:
            if field not in header_map:
                raise ValueError(f"Majburiy ustun topilmadi: {field}")

        with transaction.atomic():
            for row_index, row in enumerate(ws.iter_rows(min_row=2, values_only=True), start=2):
                sap_id = _normalize(row[header_map["sap_id"]])
                product_name = _normalize(row[header_map["product_name"]])
                old_price = _to_number(row[header_map["old_price"]])
                new_price = _to_number(row[header_map["new_price"]])
                percent = _to_number(row[header_map["percent"]])

                if not sap_id:
                    continue

                total_rows += 1

                try:
                    product = Product.objects.filter(sap_id=sap_id).first()

                    if not product:
                        errors.append(f"Row {row_index}: Mahsulot topilmadi sap_id={sap_id}")
                        error_count += 1
                        continue

                    if product.currency != import_currency:
                        raise ValueError("Mahsulot narxi valyutasi mos emas.")
                    changed = False

                    if product.category_id != outlet_category.id:
                        product.category = outlet_category
                        changed = True

                    if product_name and product.name != product_name:
                        product.name = product_name
                        changed = True

                    if not product.is_active:
                        product.is_active = True
                        changed = True

                    if old_price is not None and float(product.outlet_old_price or 0) != float(old_price):
                        product.outlet_old_price = old_price
                        changed = True

                    if new_price is not None and float(product.outlet_new_price or 0) != float(new_price):
                        product.outlet_new_price = new_price
                        changed = True

                    if percent is not None and float(product.outlet_percent or 0) != float(percent):
                        product.outlet_percent = percent
                        changed = True

                    if changed:
                        product.save()
                        updated_count += 1

                    if float(product.outlet_new_price or 0) > 0:
                        OutletSale.objects.update_or_create(
                            product=product,
                            defaults={
                                "currency": import_currency,
                                "old_price": product.outlet_old_price or product.outlet_new_price,
                                "new_price": product.outlet_new_price,
                                "percent": product.outlet_percent or 0,
                                "is_active": True,
                            },
                        )

                except Exception as e:
                    error_count += 1
                    errors.append(f"Row {row_index}: {e}")

        log.status = "success" if error_count == 0 else "completed_with_errors"
        log.total_rows = total_rows
        log.created_count = created_count
        log.updated_count = updated_count
        log.error_count = error_count
        log.message = "\n".join(errors[:50])
        log.save(update_fields=["status", "total_rows", "created_count", "updated_count", "error_count", "message"])

        return {
            "ok": error_count == 0,
            "created_count": created_count,
            "updated_count": updated_count,
            "error_count": error_count,
            "log_id": log.id,
        }

    except Exception as e:
        log.status = "failed"
        log.total_rows = total_rows
        log.created_count = created_count
        log.updated_count = updated_count
        log.error_count = error_count + 1
        log.message = str(e)
        log.save(update_fields=["status", "total_rows", "created_count", "updated_count", "error_count", "message"])

        return {
            "ok": False,
            "created_count": created_count,
            "updated_count": updated_count,
            "error_count": error_count + 1,
            "error": str(e),
            "log_id": log.id,
        }
