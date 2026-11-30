from decimal import Decimal
from django.db.models import Sum

from stores.models import ProductStock
from assortment.models import (
    AssortmentGlobalSettings,
    CategoryAssortmentSettings,
    ProductAssortmentProfile,
)


def clamp(value, min_value=0, max_value=10):
    try:
        value = Decimal(str(value))
    except Exception:
        value = Decimal("0")

    if value < Decimal(str(min_value)):
        return Decimal(str(min_value))
    if value > Decimal(str(max_value)):
        return Decimal(str(max_value))
    return value.quantize(Decimal("0.01"))


def get_active_global_settings():
    obj = AssortmentGlobalSettings.objects.filter(is_active=True).order_by("-id").first()
    if obj:
        return obj
    return AssortmentGlobalSettings.objects.create(name="Default settings", is_active=True)


def get_product_category_name(product):
    category = getattr(product, "category", None)
    if category:
        return getattr(category, "name", None) or getattr(category, "title", None) or str(category)
    return str(getattr(product, "category_name", "")).strip()


def get_category_settings(product):
    name = get_product_category_name(product)
    if not name:
        return None
    return CategoryAssortmentSettings.objects.filter(category_name=name, is_active=True).first()


def setting_value(category_settings, global_settings, field_name):
    if category_settings:
        value = getattr(category_settings, field_name, None)
        if value is not None:
            return value
    return getattr(global_settings, field_name)


def get_total_stock(product):
    total = ProductStock.objects.filter(product=product).aggregate(total=Sum("quantity"))["total"]
    return int(total or 0)


def calculate_config_score(profile, category_settings=None):
    data = profile.config_data or {}

    values = []

    for value in data.values():
        try:
            value = Decimal(str(value))
            if value > 0:
                values.append(value)
        except Exception:
            pass

    if not values:
        return Decimal("0.00")

    return clamp(sum(values) / Decimal(len(values)))


def calculate_sales_score(profile):
    units = Decimal(profile.monthly_units_sold or 0)
    if units <= 0:
        return Decimal("0.00")
    if units >= 100:
        return Decimal("10.00")
    return clamp((units / Decimal("100")) * Decimal("10"))


def calculate_margin_score(profile):
    margin = Decimal(profile.margin_percent or 0)
    if margin <= 0:
        return Decimal("0.00")
    if margin >= 40:
        return Decimal("10.00")
    return clamp((margin / Decimal("40")) * Decimal("10"))


def calculate_stock_score(profile, product):
    stock = Decimal(get_total_stock(product))
    units = Decimal(profile.monthly_units_sold or 0)

    if stock <= 0:
        return Decimal("5.00")
    if units <= 0:
        return Decimal("0.00")

    coverage = stock / units

    if coverage <= Decimal("1"):
        return Decimal("10.00")
    if coverage <= Decimal("2"):
        return Decimal("8.00")
    if coverage <= Decimal("3"):
        return Decimal("6.00")
    if coverage <= Decimal("5"):
        return Decimal("4.00")
    return Decimal("2.00")


def calculate_final_score(config_score, sales_score, margin_score, stock_score, category_settings, global_settings):
    cw = Decimal(setting_value(category_settings, global_settings, "config_weight"))
    sw = Decimal(setting_value(category_settings, global_settings, "sales_weight"))
    mw = Decimal(setting_value(category_settings, global_settings, "margin_weight"))
    stw = Decimal(setting_value(category_settings, global_settings, "stock_weight"))

    total = cw + sw + mw + stw
    if total <= 0:
        total = Decimal("100.00")

    score = ((config_score * cw) + (sales_score * sw) + (margin_score * mw) + (stock_score * stw)) / total
    return clamp(score)


def analyze_full_year(profile):
    history = profile.sales_history or {}

    if not history:
        return {"trend": "unknown", "avg": 0, "max": 0, "min": 0}

    months = sorted(history.keys())
    values = [int(history.get(m) or 0) for m in months]

    if not values:
        return {"trend": "unknown", "avg": 0, "max": 0, "min": 0}

    avg = int(sum(values) / len(values))
    max_v = max(values)
    min_v = min(values)

    first = values[0]
    last = values[-1]
    last3 = values[-3:] if len(values) >= 3 else values

    if sum(last3) == 0:
        trend = "dead"
    elif first <= 0 and last > 0:
        trend = "growing"
    elif first > 0 and last > first * 1.5:
        trend = "growing"
    elif first > 0 and last < first * 0.5:
        trend = "falling"
    else:
        trend = "stable"

    return {
        "trend": trend,
        "avg": avg,
        "max": max_v,
        "min": min_v,
    }


def calculate_status(profile, product, category_settings, global_settings):
    if profile.manually_locked_status:
        return profile.status

    data = analyze_full_year(profile)
    trend = data["trend"]
    avg = data["avg"]

    if trend == "dead":
        return ProductAssortmentProfile.STATUS_KILL

    if trend == "falling":
        return ProductAssortmentProfile.STATUS_RISK

    if trend == "growing":
        return ProductAssortmentProfile.STATUS_SCALE

    if trend == "stable":
        if avg >= 50:
            return ProductAssortmentProfile.STATUS_SCALE
        if avg >= 20:
            return ProductAssortmentProfile.STATUS_OPTIMIZE
        return ProductAssortmentProfile.STATUS_RISK

    if profile.monthly_units_sold > 0 and profile.final_score >= Decimal("8.00"):
        return ProductAssortmentProfile.STATUS_SCALE

    if profile.monthly_units_sold > 0:
        return ProductAssortmentProfile.STATUS_OPTIMIZE

    return ProductAssortmentProfile.STATUS_NEW


def build_ai_recommendation(profile, product):
    data = analyze_full_year(profile)
    trend = data["trend"]
    avg = data["avg"]
    max_v = data["max"]

    stock = get_total_stock(product)
    units = int(profile.monthly_units_sold or 0)
    coverage = round(stock / units, 1) if units > 0 else None

    if units <= 0 and stock > 0:
        return f"Sotuv yo‘q, lekin qoldiqda {stock} dona bor. Chegirma, bundle yoki assortimentdan chiqarish ko‘rib chiqilsin."

    if coverage is not None and coverage <= 1:
        return f"Sotuv yaxshi, lekin qoldiq faqat {coverage} oyga yetadi. Zaxirani tezroq to‘ldirish tavsiya etiladi."

    if coverage is not None and coverage >= 6:
        return f"Qoldiq yuqori: {stock} dona, taxminan {coverage} oyga yetadi. Sotuvni tezlashtirish yoki stockni kamaytirish kerak."

    if trend == "dead":
        return "Mahsulot uzoq muddat davomida sotilmagan. Assortimentdan chiqarish yoki chegirma bilan sotish tavsiya etiladi."

    if trend == "falling":
        return f"Sotuvlar pasayish trendida. O‘rtacha oylik sotuv: {avg} dona. Narxni pasaytirish yoki marketingni kuchaytirish kerak."

    if trend == "growing":
        stock_text = f" Qoldiq taxminan {coverage} oyga yetadi." if coverage is not None else ""
        return f"Sotuvlar o‘smoqda. Eng yuqori oylik sotuv: {max_v} dona.{stock_text} Zaxirani oshirish va mahsulotni ustuvor chiqarish tavsiya etiladi."

    if trend == "stable":
        stock_text = f" Qoldiq taxminan {coverage} oyga yetadi." if coverage is not None else ""
        return f"Sotuvlar barqaror. O‘rtacha oylik sotuv: {avg} dona.{stock_text} Mahsulotni narx, joylashuv yoki kontent orqali optimallashtirish mumkin."

    return "Ma’lumot yetarli emas. Kuzatish davom ettiriladi."


def recalculate_profile(profile):
    product = profile.product
    global_settings = get_active_global_settings()
    category_settings = get_category_settings(product)

    config_score = calculate_config_score(profile, category_settings)
    sales_score = calculate_sales_score(profile)
    margin_score = calculate_margin_score(profile)
    stock_score = calculate_stock_score(profile, product)

    final_score = calculate_final_score(
        config_score,
        sales_score,
        margin_score,
        stock_score,
        category_settings,
        global_settings,
    )

    profile.config_score = config_score
    profile.sales_score = sales_score
    profile.margin_score = margin_score
    profile.stock_score = stock_score
    profile.final_score = final_score

    profile.status = calculate_status(profile, product, category_settings, global_settings)
    profile.ai_recommendation = build_ai_recommendation(profile, product)
    profile.save()

    return profile
