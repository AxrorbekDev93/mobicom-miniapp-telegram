from pathlib import Path

from openpyxl import load_workbook
from django.db import transaction
from django.utils.text import slugify

from imports.models import ExcelImportLog
from products.models import Category, Product


REQUIRED_HEADERS = [
    "sap_id",
    "product_name",
    "category",
]


def clean_str(value):
    if value is None:
        return ""
    return str(value).strip()


def clean_bool(value, default=True):
    if value in [None, ""]:
        return default
    value = str(value).strip().lower()
    return value in ["1", "true", "yes", "ha", "active"]


@transaction.atomic
def import_products_from_excel(file_path: str):
    file_path = str(file_path)
    filename = Path(file_path).name

    log = ExcelImportLog.objects.create(
        import_type=ExcelImportLog.TYPE_PRODUCTS,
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

        headers = []
        for cell in ws[1]:
            headers.append(clean_str(cell.value))

        missing = [h for h in REQUIRED_HEADERS if h not in headers]
        if missing:
            raise ValueError(f"Missing required headers: {', '.join(missing)}")

        header_index = {header: idx for idx, header in enumerate(headers)}

        total_rows = 0

        for row_num, row in enumerate(ws.iter_rows(min_row=2, values_only=True), start=2):
            if not any(row):
                continue

            total_rows += 1

            try:
                sap_id = clean_str(row[header_index["sap_id"]])
                product_name = clean_str(row[header_index["product_name"]])
                category_name = clean_str(row[header_index["category"]])

                if not sap_id:
                    raise ValueError("sap_id is empty")
                if not product_name:
                    raise ValueError("product_name is empty")
                if not category_name:
                    raise ValueError("category is empty")

                category, _ = Category.objects.get_or_create(
                    name=category_name,
                    defaults={
                        "slug": slugify(category_name) or category_name.lower().replace(" ", "-"),
                        "is_active": True,
                    },
                )

                defaults = {
                    "name": product_name,
                    "category": category,
                    "description": clean_str(row[header_index["description"]]) if "description" in header_index else "",
                    "image_url": clean_str(row[header_index["image_url"]]) if "image_url" in header_index else "",
                    "is_active": clean_bool(row[header_index["is_active"]], default=True) if "is_active" in header_index else True,
                }

                product = Product.objects.filter(sap_id=sap_id).first()

                if product:
                    for key, value in defaults.items():
                        setattr(product, key, value)
                    product.save()
                    updated_count += 1
                else:
                    Product.objects.create(
                        sap_id=sap_id,
                        price_tashkent=0,
                        price_navoiy=0,
                        price_viloyat=0,
                        stock_local=0,
                        stock_tashkent=0,
                        sort_order=0,
                        **defaults,
                    )
                    created_count += 1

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
