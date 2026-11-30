import os
import django

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "core.settings")
django.setup()

from customers.models import Customer
from orders.models import Order
from django.db.models import Sum, Count, Max
from openpyxl import Workbook

wb = Workbook()
ws = wb.active
ws.title = "Customers"

ws.append([
    "ID",
    "SAP ID",
    "Telegram ID",
    "F.I.Sh",
    "Telefon",
    "Do'kon",
    "Store Code",
    "Hudud",
    "Status",
    "Buyurtmalar soni",
    "Jami savdo",
    "Oxirgi buyurtma"
])

orders = (
    Order.objects
    .values("customer_id")
    .annotate(
        order_count=Count("id"),
        total_sales=Sum("total_amount"),
        last_order=Max("created_at"),
    )
)

order_map = {o["customer_id"]: o for o in orders}

for c in Customer.objects.order_by("id"):
    s = order_map.get(c.id, {})

    last = s.get("last_order")
    if last:
        last = last.replace(tzinfo=None)

    ws.append([
        c.id,
        c.sap_id,
        c.telegram_id,
        c.full_name,
        c.phone,
        c.store_name,
        c.store_code,
        c.region,
        c.status,
        s.get("order_count", 0),
        float(s.get("total_sales") or 0),
        last,
    ])

out = "/var/www/mobicom/customers_export.xlsx"
wb.save(out)

print("=" * 60)
print("TAYYOR")
print("Fayl:", out)
print("Customers:", Customer.objects.count())
print("Orders:", Order.objects.count())
print("=" * 60)
