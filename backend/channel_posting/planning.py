"""Stable rolling seven-day selections. No image rendering or Telegram calls."""
import io
from datetime import timedelta
from pathlib import Path

from django.db import connection, transaction
from django.db.models import Q
from django.utils import timezone
from PIL import Image

from .models import PostingRule, PostingCursor, WeeklyPostPlan, PlannedProduct

DAY_FIELDS = ("run_on_monday", "run_on_tuesday", "run_on_wednesday", "run_on_thursday", "run_on_friday", "run_on_saturday", "run_on_sunday")


def planning_stock(channel, rule, date=None):
    from .day_product import stock_for, NEW_PRODUCT_SOURCE, OUTLET_SOURCE
    from core.currency import default_currency
    stock = stock_for(channel, require_image=True)
    if rule.source_type == NEW_PRODUCT_SOURCE:
        from new_arrivals.models import NewArrival
        date = date or timezone.localdate()
        arrivals = NewArrival.objects.filter(status=NewArrival.Status.ACTIVE, start_date__lte=date).filter(Q(end_date__isnull=True) | Q(end_date__gte=date))
        stock = stock.filter(
            product_id__in=arrivals.values("product_id"),
            product__category__is_active=True,
            product__currency=default_currency(),
        ).filter(Q(product__price_tashkent__gt=0) | Q(product__price_navoiy__gt=0) | Q(product__price_viloyat__gt=0))
    elif rule.source_type == OUTLET_SOURCE:
        from pricing.services import build_price_maps
        currency = default_currency()
        stock = stock.filter(product__currency=currency)
        sales = build_price_maps(stock.values("product_id"), None)["outlet"]
        stock = stock.filter(product_id__in=[pk for pk, sale in sales.items() if sale.currency == currency])
    if rule.category_id:
        stock = stock.filter(product__category_id=rule.category_id)
    return stock


def ensure_weekly_plans(today=None):
    from .day_product import ALBUM_SOURCES, album_settings, sent_in_cycle
    today = today or timezone.localdate()
    end = today + timedelta(days=6)
    created = 0
    image_checks = {}

    def usable_image(product):
        name = product.image.name
        if name not in image_checks:
            try:
                with Image.open(product.image.path) as image:
                    image.verify()
                image_checks[name] = True
            except (OSError, ValueError):
                image_checks[name] = False
        return image_checks[name]
    with transaction.atomic():
        # Concurrent cron, admin and send requests must reserve the same products.
        if connection.vendor == "postgresql":
            with connection.cursor() as cursor:
                cursor.execute("SELECT pg_advisory_xact_lock(73402819)")
        for rule in PostingRule.objects.filter(is_active=True, source_type__in=ALBUM_SOURCES).order_by("pk"):
            for channel in rule.channels.filter(allow_posting=True).select_related("store"):
                reserved = set(PlannedProduct.objects.filter(
                    plan__channel=channel, plan__date__gte=today, plan__date__lte=end,
                ).values_list("product_id", flat=True))
                cursor = PostingCursor.objects.filter(channel=channel, cursor_key="album-channel-cycle").first()
                seen = sent_in_cycle(channel, cursor)
                for offset in range(7):
                    date = today + timedelta(days=offset)
                    if rule.schedule_type == "selected_days" and not getattr(rule, DAY_FIELDS[date.weekday()]):
                        continue
                    count = album_settings(rule)[0]
                    plan, new = WeeklyPostPlan.objects.get_or_create(date=date, channel=channel, rule=rule, defaults={"target_count": count})
                    if plan.sent_at:
                        continue
                    stock = planning_stock(channel, rule, date).select_related("product")
                    current = list(plan.items.select_related("product"))
                    eligible = set(stock.filter(product_id__in=[item.product_id for item in current]).values_list("product_id", flat=True))
                    invalid = [item for item in current if item.product_id not in eligible or not usable_image(item.product)]
                    if invalid:
                        PlannedProduct.objects.filter(pk__in=[item.pk for item in invalid]).delete()
                        reserved.difference_update(item.product_id for item in invalid)
                    positions = set(plan.items.values_list("position", flat=True))
                    free_positions = [position for position in range(1, plan.target_count + 1) if position not in positions]
                    if not free_positions:
                        continue
                    candidates = list(stock.order_by("-quantity", "product__sap_id"))
                    # Prefer products not yet advertised, then start the next cycle.
                    candidates = [row for row in candidates if row.product_id not in seen] + [row for row in candidates if row.product_id in seen]
                    ids = []
                    for row in candidates:
                        if row.product_id in reserved or row.product_id in ids or not usable_image(row.product):
                            continue
                        ids.append(row.product_id)
                        if len(ids) == len(free_positions):
                            break
                    PlannedProduct.objects.bulk_create([
                        PlannedProduct(plan=plan, product_id=pk, position=position)
                        for position, pk in zip(free_positions, ids)
                    ])
                    reserved.update(ids)
                    created += bool(new or ids)
    return created


def prepare_planned_album(channel, rule):
    from .day_product import album_settings, eligible_stock, render_box
    plan = WeeklyPostPlan.objects.filter(date=timezone.localdate(), channel=channel, rule=rule).first()
    if plan is None:
        ensure_weekly_plans()
        plan = WeeklyPostPlan.objects.filter(date=timezone.localdate(), channel=channel, rule=rule).first()
    if plan is None:
        return [], {}, None
    ids = list(plan.items.order_by("position").values_list("product_id", flat=True))
    stocks = {row.product_id: row for row in eligible_stock(channel, rule).filter(product_id__in=ids).select_related("product")}
    _, _, template_name, y = album_settings(rule)
    rows, photos = [], {}
    with Image.open(Path(__file__).with_name(template_name)) as source:
        template = source.convert("RGB")
    for pk in ids:
        row = stocks.get(pk)
        if row is None:
            continue
        try:
            canvas = render_box(row, template, y)
            with io.BytesIO() as buffer:
                canvas.save(buffer, "JPEG", quality=92)
                photos[row.product.sap_id] = buffer.getvalue()
            rows.append(row)
        except (OSError, ValueError):
            continue
    return rows, photos, None
