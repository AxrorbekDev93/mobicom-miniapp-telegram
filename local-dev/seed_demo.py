"""Seed a LOCAL dev database with demo categories/products.

Run from backend/:
  set DJANGO_SETTINGS_MODULE=core.settings_local
  ..\\.venv\\Scripts\\python manage.py shell -c "exec(open('../local-dev/seed_demo.py', encoding='utf-8').read())"
"""
import shutil
from pathlib import Path

from django.conf import settings
from products.models import Category, Product

ASSETS = Path(settings.BASE_DIR).parent / "frontend" / "assets"
MEDIA_PRODUCTS = Path(settings.MEDIA_ROOT) / "products"
MEDIA_PRODUCTS.mkdir(parents=True, exist_ok=True)

CATALOG = {
    ("Quvvatlagichlar", "chargers"): [
        ("DEMO-CHG-1", "Tez quvvatlagich 20W USB-C", "charger.png", 6.5),
        ("DEMO-CHG-2", "Quvvatlagich 65W GaN", "charger.png", 18.9),
    ],
    ("Powerbank", "powerbank"): [
        ("DEMO-PB-1", "Powerbank 10000 mAh", "powerbank.png", 12.5),
        ("DEMO-PB-2", "Powerbank 20000 mAh PD", "powerbank.png", 22.9),
    ],
    ("Quloqchinlar", "headphones"): [
        ("DEMO-HP-1", "Simsiz quloqchin TWS", "headphones.png", 16.5),
        ("DEMO-HP-2", "Bluetooth quloqchin Pro", "headphones.png", 29.0),
    ],
    ("Aqlli soatlar", "smart-watch"): [
        ("DEMO-W-1", "Aqlli soat Series 8", "watch.png", 35.0),
    ],
    ("Routerlar", "routers"): [
        ("DEMO-R-1", "Wi-Fi router AX1500", "router.png", 41.0),
    ],
}

# Prices are in the base currency (USD after `activate_usd`); recreate demo rows so they pick it up.
Product.objects.filter(sap_id__startswith="DEMO-").exclude(currency=__import__("core.currency", fromlist=["x"]).default_currency()).delete()
n = 0
for i, ((cat_name, slug), items) in enumerate(CATALOG.items()):
    cat, _ = Category.objects.update_or_create(
        slug=slug, defaults=dict(name=cat_name, is_active=True, sort_order=i, home_sort_order=i))
    for j, (sap_id, name, img, price) in enumerate(items):
        src = ASSETS / img
        if src.exists():
            shutil.copyfile(src, MEDIA_PRODUCTS / f"{sap_id}.png")
        Product.objects.update_or_create(sap_id=sap_id, defaults=dict(
            category=cat, name=name, description=f"{name} — demo mahsulot (local dev).",
            image=f"products/{sap_id}.png" if src.exists() else None,
            price_tashkent=price, price_navoiy=price, price_viloyat=price,
            stock_local=50, stock_tashkent=50, is_active=True, sort_order=j, home_sort_order=n))
        n += 1

# Catalog only shows products with stock in the customer's store.
from customers.models import Customer
from stores.models import ProductStock, Store

store, _ = Store.objects.update_or_create(
    store_code="DEV1", defaults=dict(store_name="Local test store", region="tashkent", is_active=True))
Customer.objects.filter(telegram_id=100000001).update(store_code=store.store_code, store_name=store.store_name)
for product in Product.objects.filter(sap_id__startswith="DEMO-"):
    ProductStock.objects.update_or_create(product=product, store=store, defaults=dict(quantity=50))

print(f"seeded {Category.objects.count()} categories, {Product.objects.count()} products, "
      f"{ProductStock.objects.filter(store=store).count()} stock rows in store {store.store_code}")
