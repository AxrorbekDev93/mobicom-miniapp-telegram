import calendar
from datetime import date, datetime
from decimal import Decimal

from openpyxl import load_workbook

from products.models import Product
from assortment.models import ProductAssortmentProfile
from assortment.services.scoring import recalculate_profile
from assortment.services.segments import get_price


def parse_month_header(value):
    if isinstance(value, datetime):
        return value.strftime("%m/%Y")

    text = str(value).strip()
    try:
        datetime.strptime(text, "%m/%Y")
        return text
    except Exception:
        return None


def parse_date(value):
    if not value:
        return None

    if isinstance(value, datetime):
        return value.date()

    text = str(value).strip()

    for fmt in ("%Y-%m-%d", "%d.%m.%Y", "%d/%m/%Y"):
        try:
            return datetime.strptime(text, fmt).date()
        except Exception:
            pass

    return None


def last_day_of_month(month_text):
    dt = datetime.strptime(month_text, "%m/%Y")
    last_day = calendar.monthrange(dt.year, dt.month)[1]
    return date(dt.year, dt.month, last_day)


def to_int(value):
    if value in [None, ""]:
        return 0
    try:
        return int(float(value))
    except Exception:
        return 0


def to_decimal(value):
    if value in [None, ""]:
        return Decimal("0")
    try:
        return Decimal(str(value)).quantize(Decimal("0.01"))
    except Exception:
        return Decimal("0")


def import_sales_file(import_obj):
    wb = load_workbook(import_obj.file.path, data_only=True)
    ws = wb.active

    headers = [cell.value for cell in ws[1]]

    try:
        sap_idx = headers.index("sap_id")
        margin_idx = headers.index("margin_percent")
        arrival_idx = headers.index("last_arrival_date")
    except ValueError as e:
        raise ValueError("Excel header xato. Kerak: sap_id, margin_percent, last_arrival_date") from e

    month_cols = []
    for idx, header in enumerate(headers):
        month = parse_month_header(header)
        if month:
            month_cols.append((idx, month))

    if not month_cols:
        raise ValueError("Oy ustunlari topilmadi. Format: 01/2025, 02/2025 ...")

    month_cols = sorted(
        month_cols,
        key=lambda x: datetime.strptime(x[1], "%m/%Y")
    )

    latest_month = month_cols[-1][1]

    total_rows = 0
    imported_rows = 0
    errors = []

    for row_num, row in enumerate(ws.iter_rows(min_row=2, values_only=True), start=2):
        sap_id = str(row[sap_idx]).strip() if row[sap_idx] else ""

        if not sap_id:
            continue

        total_rows += 1

        product = Product.objects.filter(sap_id=sap_id).first()
        if not product:
            errors.append(f"Row {row_num}: SAP topilmadi: {sap_id}")
            continue

        profile, _ = ProductAssortmentProfile.objects.get_or_create(product=product)

        sales_history = {}
        last_sale_date = None

        for col_idx, month in month_cols:
            units = to_int(row[col_idx])
            sales_history[month] = units

            if units > 0:
                last_sale_date = last_day_of_month(month)

        latest_units_raw = sales_history.get(latest_month, 0)
        latest_units = max(latest_units_raw, 0)
        price = get_price(product)

        profile.margin_percent = to_decimal(row[margin_idx])
        profile.last_arrival_date = parse_date(row[arrival_idx])
        profile.monthly_units_sold = latest_units
        profile.monthly_sales_amount = Decimal(latest_units) * Decimal(price)
        profile.last_sale_date = last_sale_date
        profile.sales_history = sales_history

        profile.save()
        recalculate_profile(profile)

        imported_rows += 1

    import_obj.total_rows = total_rows
    import_obj.imported_rows = imported_rows
    import_obj.error_log = "\n".join(errors)
    import_obj.status = "imported" if not errors else "failed"
    import_obj.save()

    return import_obj
