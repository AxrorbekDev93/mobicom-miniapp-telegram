

import openpyxl
from django.db import transaction
from products.models import Product, Category


def import_products_excel(file_path: str):
    wb = openpyxl.load_workbook(file_path)
    ws = wb.active

    headers = [str(c.value).strip().lower() if c.value is not None else "" for c in ws[1]]
    required = ["sap_id", "name", "category"]

    for col in required:
        if col not in headers:
            raise ValueError(f"Required column not found: {col}")

    idx = {name: headers.index(name) for name in required}

    total_rows = 0
    created_count = 0
    updated_count = 0
    errors = []

    with transaction.atomic():
        for row_num, row in enumerate(ws.iter_rows(min_row=2, values_only=True), start=2):
            sap_id = str(row[idx["sap_id"]]).strip() if row[idx["sap_id"]] is not None else ""
            name = str(row[idx["name"]]).strip() if row[idx["name"]] is not None else ""
            category_name = str(row[idx["category"]]).strip() if row[idx["category"]] is not None else ""

            if not sap_id and not name and not category_name:
                continue

            total_rows += 1

            if not sap_id:
                errors.append(f"Row {row_num}: sap_id is empty")
                continue

            if not name:
                errors.append(f"Row {row_num}: name is empty")
                continue

            category = None
            if category_name:
                category, _ = Category.objects.get_or_create(name=category_name)

            obj = Product.objects.filter(sap_id=sap_id).first()
            if obj:
                obj.name = name
                obj.category = category
                obj.save()
                updated_count += 1
            else:
                Product.objects.create(
                    sap_id=sap_id,
                    name=name,
                    category=category,
                )
                created_count += 1

    return {
        "total_rows": total_rows,
        "created_count": created_count,
        "updated_count": updated_count,
        "error_count": len(errors),
        "message": "\n".join(errors[:200]) if errors else "Products import completed successfully",
        "status": "failed" if errors else "success",
    }
