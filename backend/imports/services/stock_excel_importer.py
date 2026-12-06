from pathlib import Path
import re
import hashlib

from openpyxl import load_workbook
from django.db import transaction

from imports.models import ExcelImportLog
from products.models import Category, Product
from new_arrivals.models import NewArrival
from stores.models import Store, ProductStock


def clean_str(value):
    if value is None:
        return ""
    return str(value).strip()


def clean_int(value):
    if value in [None, ""]:
        return 0
    try:
        return int(float(value))
    except (ValueError, TypeError):
        return 0


def stock_product(sap_id, product_name=""):
    if len(product_name) > 255:
        raise ValueError("Product name exceeds 255 characters")
    product = Product.objects.filter(sap_id=sap_id).first()
    if product is not None:
        if product_name and product.name == sap_id:
            Product.objects.filter(pk=product.pk, name=sap_id).update(name=product_name)
            product.name = product_name
        return product

    # Stock exports also contain category/subtotal rows. Only SAP item codes
    # may create drafts; existing products keep accepting their original codes.
    if not re.fullmatch(r"[A-Za-z]{2,3}[0-9]{4}[A-Za-z]?", sap_id):
        raise ValueError(f"Invalid product SAP code: {sap_id}")

    category = Category.objects.get(slug="yangilik")
    product, created = Product.objects.get_or_create(
        sap_id=sap_id,
        defaults={"name": product_name or sap_id, "category": category, "is_active": False},
    )
    if created:
        # Product post_save creates the pending arrival. Keep that workflow and
        # describe why this draft has only a code instead of inventing a name.
        NewArrival.objects.filter(product=product).update(
            note="Stock importidan avtomatik yaratildi. Nomi, rasmi va boshqa "
                 "ma'lumotlarini to'ldiring, so'ng mahsulotni aktiv qiling."
        )
    return product


@transaction.atomic
def import_stocks_from_excel(file_path: str):
    file_path = str(file_path)
    filename = Path(file_path).name

    log = ExcelImportLog.objects.create(
        import_type=ExcelImportLog.TYPE_STOCKS,
        filename=filename,
        status=ExcelImportLog.STATUS_PENDING,
    )

    evidence_rows = {}
    file_sha256 = hashlib.sha256(Path(file_path).read_bytes()).hexdigest()
    created_count = 0
    updated_count = 0
    error_count = 0
    error_messages = []

    try:
        wb = load_workbook(file_path)
        ws = wb.active

        header_row = [clean_str(cell.value) for cell in ws[1]]
        normalized = [h.lower().replace(" ", "_").replace("‘", "'").replace("’", "'") for h in header_row]
        if not normalized or normalized[0] != "sap_id":
            raise ValueError("First column header must be SAP ID or sap_id")
        name_indices = [i for i, h in enumerate(normalized) if h in {"mahsulot", "product_name", "name"}]
        if len(name_indices) > 1:
            raise ValueError("Duplicate product name columns")
        name_idx = name_indices[0] if name_indices else None
        store_idx = next((i for i,h in enumerate(normalized) if h in {"store_code", "do'kon_kodi"}), None)
        quantity_idx = next((i for i,h in enumerate(normalized) if h in {"quantity", "qoldiq"}), None)
        long_format = store_idx is not None
        if long_format and quantity_idx is None:
            raise ValueError("Quantity column is required")
        stock_columns = [(i,h) for i,h in enumerate(header_row) if i != 0 and i != name_idx]
        store_map = {}
        if not long_format:
            if not stock_columns:
                raise ValueError("No store_code columns found")
            for _, code in stock_columns:
                store = Store.objects.filter(store_code=code).first()
                if not store:
                    raise ValueError(f"Unknown store_code column: {code}")
                store_map[code] = store

        total_rows = 0

        for row_num, row in enumerate(ws.iter_rows(min_row=2, values_only=True), start=2):
            if not any(row):
                continue

            total_rows += 1

            try:
                row_evidence = []
                with transaction.atomic():
                    sap_id = clean_str(row[0])
                    if not sap_id:
                        raise ValueError("sap_id is empty")

                    product_name = clean_str(row[name_idx]) if name_idx is not None and name_idx < len(row) else ""
                    columns = stock_columns
                    if long_format:
                        code = clean_str(row[store_idx])
                        store = Store.objects.filter(store_code=code).first()
                        if not store:
                            raise ValueError(f"Unknown store_code: {code}")
                        store_map[code] = store
                        columns = [(quantity_idx, code)]
                    product = stock_product(sap_id, product_name)

                    for idx, store_code in columns:
                        quantity = clean_int(row[idx] if idx < len(row) else 0)
                        store = store_map[store_code]

                        # Lock the physical stock row before reading the restore
                        # overlay, serializing with restore/cancel reservations.
                        obj, was_created = ProductStock.objects.select_for_update().get_or_create(
                            product=product, store=store, defaults={'quantity': quantity})
                        from orders.restoration_models import RestoredStockReservation
                        from django.db.models import Sum
                        reserved = RestoredStockReservation.objects.filter(stock=obj,
                            order__smartup_restore_hold=True,
                            order__status__in=['new','confirmed','processing','shipped']).aggregate(total=Sum('quantity'))['total'] or 0
                        obj.quantity = quantity - reserved
                        obj.save(update_fields=['quantity','updated_at'])

                        row_evidence.append((obj.pk, quantity, obj.updated_at))
                        if was_created:
                            created_count += 1
                        else:
                            updated_count += 1
                for stock_id, quantity, updated_at in row_evidence:
                    evidence_rows[stock_id] = (quantity, updated_at)
            except Exception as row_error:
                error_count += 1
                error_messages.append(f"Row {row_num}: {str(row_error)}")

        from orders.restoration_models import StockImportEvidence
        StockImportEvidence.objects.bulk_create([
            StockImportEvidence(stock_id=stock_id, import_log=log,
                imported_quantity=quantity, stock_updated_at=updated_at, file_sha256=file_sha256)
            for stock_id, (quantity, updated_at) in evidence_rows.items()
        ], update_conflicts=True, unique_fields=['stock'],
           update_fields=['import_log', 'imported_quantity', 'stock_updated_at', 'file_sha256', 'recorded_at'], batch_size=1000)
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
