from core.currency import default_currency
from decimal import Decimal
from datetime import datetime
from collections import defaultdict

from products.models import Product
from stores.models import ProductStock
from assortment.services.scoring import get_total_stock


def get_category_name(product):
    cat = getattr(product, "category", None)
    if cat:
        return getattr(cat, "name", None) or getattr(cat, "title", None) or str(cat)
    return getattr(product, "category_name", "")


def get_price(product):
    # PRIORITY: real working narxlar
    fields = [
        "price_tashkent",
        "price_viloyat",
        "base_price",
        "price",
    ]

    for field in fields:
        v = getattr(product, field, None)
        try:
            if v is not None and float(v) > 0:
                return Decimal(str(v))
        except Exception:
            continue

    return Decimal("0")


def get_image_url(product):
    img = getattr(product, "image", None)
    try:
        if img and img.url:
            return img.url
    except Exception:
        pass
    return ""



def get_store_stock_text(product):
    rows = []
    qs = ProductStock.objects.filter(product=product, quantity__gt=0).select_related("store")

    for stock in qs:
        store = getattr(stock, "store", None)
        store_name = ""

        if store:
            store_name = (
                getattr(store, "name", None)
                or getattr(store, "title", None)
                or getattr(store, "store_name", None)
                or getattr(store, "store_code", None)
                or str(store)
            )

        if not store_name:
            store_name = "Noma’lum filial"

        rows.append(f"{store_name}: {stock.quantity} dona")

    return "||".join(rows)


def get_sales_history_text(profile):
    history = profile.sales_history or {}
    if not history:
        return ""

    def month_sort_key(value):
        try:
            return datetime.strptime(value, "%m/%Y")
        except Exception:
            return datetime.min

    rows = []
    for month in sorted(history.keys(), key=month_sort_key):
        rows.append(f"{month}: {history[month]} dona")

    return "||".join(rows)


def get_product_config_rows(product):
    try:
        from assortment.models import ProductConfig
        qs = ProductConfig.objects.filter(product=product).select_related("field").order_by("field__name")
    except Exception:
        return []

    rows = []
    for cfg in qs:
        field = getattr(cfg, "field", None)
        name = getattr(field, "name", "") if field else ""
        value = getattr(cfg, "value", "")

        if value is None:
            value = ""

        rows.append({
            "name": str(name),
            "value": str(value),
            "score": float(cfg.score or 0),
        })

    return rows


def find_segment(segments, price):
    for seg in segments:
        if seg.max_price:
            if price >= seg.min_price and price <= seg.max_price:
                return seg
        else:
            if price >= seg.min_price:
                return seg
    return None


def build_category_segment_stats(category_settings, group=None, subgroup=None, status=None, min_score=None, sort="score_desc"):
    segments = list(category_settings.price_segments.all())

    rows = {
        segment.id: {
            "segment": segment,
            "sku_count": 0,
            "units": 0,
            "amount": Decimal("0"),
            "items": [],
        }
        for segment in segments
    }

    products = Product.objects.filter(currency=default_currency()).select_related("category")

    for product in products:
        if str(get_category_name(product)).strip() != str(category_settings.category_name).strip():
            continue

        profile = getattr(product, "assortment_profile", None)

        if group:
            if not profile or str(profile.product_group).strip() != str(group).strip():
                continue

        if subgroup:
            if not profile or str(profile.product_subgroup).strip() != str(subgroup).strip():
                continue

        if status:
            if not profile or profile.status != status:
                continue

        if min_score:
            try:
                if not profile or Decimal(profile.final_score or 0) < Decimal(str(min_score)):
                    continue
            except Exception:
                pass

        price = get_price(product)
        segment = find_segment(segments, price)

        if not segment:
            continue

        final_score = float(profile.final_score if profile else 0)
        stock = get_total_stock(product)
        units = int(profile.monthly_units_sold or 0) if profile else 0
        coverage_months = round(stock / units, 1) if units > 0 else 0

        item = {
            "name": str(product),
            "price": float(price),
            "score": final_score,
            "status": profile.status if profile else "",
            "subgroup": profile.product_subgroup if profile else "",
            "units": units,
            "stock": stock,
            "coverage_months": coverage_months,
            "stock_detail": get_store_stock_text(product),
            "sales_detail": get_sales_history_text(profile) if profile else "",
            "margin": float(profile.margin_percent or 0) if profile else 0,
            "amount": float(profile.monthly_sales_amount or 0) if profile else 0,
            "recommendation": profile.ai_recommendation if profile else "",
            "config_data": profile.config_data if profile else {},
            "config_rows": get_product_config_rows(product),
            "config_score": float(profile.config_score or 0) if profile else 0,
            "image_url": get_image_url(product),
        }

        rows[segment.id]["sku_count"] += 1
        rows[segment.id]["units"] += item["units"]
        rows[segment.id]["amount"] += Decimal(item["price"]) * Decimal(item["units"])
        rows[segment.id]["items"].append(item)

    total_units = sum(v["units"] for v in rows.values()) or 1

    result = []
    for segment in segments:
        row = rows[segment.id]
        share = (Decimal(row["units"]) / Decimal(total_units)) * Decimal("100")

        if sort == "price_asc":
            row["items"].sort(key=lambda x: x["price"])
        elif sort == "price_desc":
            row["items"].sort(key=lambda x: x["price"], reverse=True)
        elif sort == "sales_desc":
            row["items"].sort(key=lambda x: x["units"], reverse=True)
        else:
            row["items"].sort(key=lambda x: x["score"], reverse=True)

        row["share_percent"] = share.quantize(Decimal("0.1"))
        result.append(row)

    return result
