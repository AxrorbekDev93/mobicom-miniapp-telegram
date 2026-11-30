from datetime import timedelta
from html import escape

from registrations.deep_links import normalize_target

from django.utils import timezone
from sales.models import GlobalSale

from stores.models import ProductStock
from .models import PostingCursor, PostingHistory

from notifications.services import _send_telegram_photo


def _product_has_image(product):
    return bool(getattr(product, "image", None) or getattr(product, "image_url", ""))


def _base_stock_queryset(channel, rule):
    if not channel.store:
        return ProductStock.objects.none()

    qs = ProductStock.objects.select_related("product", "store", "product__category").filter(
        store=channel.store,
        quantity__gte=max(channel.min_stock_threshold, 1),
    )

    if rule.source_type == "category_rotation" and rule.category:
        qs = qs.filter(product__category=rule.category)

    if rule.source_type == "brand_rotation" and rule.brand_name:
        qs = qs.filter(product__name__icontains=rule.brand_name)

    return qs


def _apply_sort(qs, rule):
    sort_mode = rule.sort_mode

    if sort_mode == "stock_high_to_low":
        return qs.order_by("-quantity", "product__sap_id")
    if sort_mode == "stock_low_to_high":
        return qs.order_by("quantity", "product__sap_id")
    if sort_mode == "newest_first":
        return qs.order_by("-product__created_at", "product__sap_id")
    if sort_mode == "oldest_first":
        return qs.order_by("product__created_at", "product__sap_id")

    return qs.order_by("product__sap_id")


def _recently_posted_product_ids(channel, hours):
    if not hours or hours <= 0:
        return set()

    since = timezone.now() - timedelta(hours=hours)
    rows = PostingHistory.objects.filter(
        channel=channel,
        posted_at__gte=since,
        status="sent",
    ).values_list("product_ids_text", flat=True)

    ids = set()
    for row in rows:
        if not row:
            continue
        for item in row.split(","):
            item = item.strip()
            if item.isdigit():
                ids.add(int(item))
    return ids


def _cursor_key(rule):
    if rule.source_type == "category_rotation" and rule.category_id:
        return f"category_rotation:{rule.category_id}"
    if rule.source_type == "brand_rotation" and rule.brand_name:
        return f"brand_rotation:{rule.brand_name.strip().lower()}"
    if rule.source_type in ("global_sale_rotation", "global_sale"):
        return "global_sale_rotation"
    return rule.source_type


def _active_global_sale_product_ids():
    now = timezone.now()
    today = timezone.localdate()

    qs = GlobalSale.objects.all()

    for active_field in ("is_active", "active", "enabled"):
        try:
            GlobalSale._meta.get_field(active_field)
            qs = qs.filter(**{active_field: True})
            break
        except Exception:
            pass

    for start_field in ("starts_at", "start_at", "start_date", "starts_on", "date_from"):
        try:
            field = GlobalSale._meta.get_field(start_field)
            if field.get_internal_type() == "DateField":
                qs = qs.filter(**{f"{start_field}__lte": today})
            else:
                qs = qs.filter(**{f"{start_field}__lte": now})
            break
        except Exception:
            pass

    for end_field in ("ends_at", "end_at", "end_date", "ends_on", "date_to"):
        try:
            field = GlobalSale._meta.get_field(end_field)
            if field.get_internal_type() == "DateField":
                qs = qs.filter(**{f"{end_field}__gte": today})
            else:
                qs = qs.filter(**{f"{end_field}__gte": now})
            break
        except Exception:
            pass

    ids = set()
    relation_names = (
        "products",
        "items",
        "sale_items",
        "product_links",
        "rows",
        "globalsaleitem_set",
    )

    for sale in qs:
        found_any = False

        if hasattr(sale, "product_id") and sale.product_id:
            ids.add(sale.product_id)
            found_any = True

        for rel_name in relation_names:
            rel = getattr(sale, rel_name, None)
            if rel is None:
                continue
            try:
                objs = rel.all()
            except Exception:
                continue

            for obj in objs:
                if hasattr(obj, "product_id") and obj.product_id:
                    ids.add(obj.product_id)
                    found_any = True
                    continue
                product = getattr(obj, "product", None)
                if product is not None and getattr(product, "id", None):
                    ids.add(product.id)
                    found_any = True
                    continue
                if obj.__class__.__name__.lower() == "product" and getattr(obj, "id", None):
                    ids.add(obj.id)
                    found_any = True

        if found_any:
            continue

    return ids


def _get_or_create_cursor(channel, rule):
    return PostingCursor.objects.get_or_create(
        channel=channel,
        rule=rule,
        cursor_key=_cursor_key(rule),
        defaults={
            "last_product_id": None,
            "last_position": 0,
            "cycle_no": 1,
        },
    )[0]


def build_candidates(channel, rule):
    qs = _base_stock_queryset(channel, rule)
    qs = _apply_sort(qs, rule)

    rows = list(qs)
    recently_posted = _recently_posted_product_ids(channel, channel.cooldown_hours)

    global_sale_ids = None
    if getattr(rule, "source_type", None) in ("global_sale_rotation", "global_sale"):
        global_sale_ids = _active_global_sale_product_ids()

    
    # 🔥 MANUAL SELECTION FILTER
    if getattr(rule, "source_type", None) == "manual_selection":
        ids_raw = rule.manual_product_ids or ""
        ids = [x.strip() for x in ids_raw.split(",") if x.strip()]
        if not ids:
            return []
        rows = [row for row in rows if str(getattr(row.product, "sap_id", "")) in ids]

    filtered = []
    for row in rows:
        product = row.product

        if global_sale_ids is not None and product.id not in global_sale_ids:
            continue

        if not _product_has_image(product):
            continue
        if product.id in recently_posted:
            continue
        filtered.append(row)

    return filtered


def _is_campaign_collage(rule):
    return getattr(getattr(rule, "category", None), "slug", "") == "aksiya"


def get_preview_for_channel_rule(channel, rule):
    candidates = build_candidates(channel, rule)

    # QATTIQ CATEGORY FILTER:
    # agar rule.category tanlangan bo'lsa, boshqa kategoriya umuman aralashmasin
    if getattr(rule, "category_id", None):
        candidates = [
            row for row in candidates
            if getattr(getattr(row, "product", None), "category_id", None) == rule.category_id
        ]

    campaign = _is_campaign_collage(rule)
    if campaign:
        # A caption must describe exactly the nine images that will be sent.
        import os
        seen = set()
        ready = []
        for row in candidates:
            image = row.product.image
            if row.product.id not in seen and image and os.path.isfile(image.path):
                ready.append(row)
                seen.add(row.product.id)
        candidates = ready

    cursor = _get_or_create_cursor(channel, rule)

    if not candidates:
        return {
            "channel": channel,
            "rule": rule,
            "items": [],
            "total_candidates": 0,
            "cursor_position": cursor.last_position,
            "cycle_no": cursor.cycle_no,
            "reason": "Mos mahsulot topilmadi",
        }

    start = cursor.last_position or 0
    post_count = 9 if campaign else max(rule.post_count, 1)

    if start >= len(candidates):
        start = 0

    selected = candidates[start:start + post_count]

    if campaign and len(selected) < post_count and rule.allow_repeat_after_cycle:
        selected += candidates[:min(start, post_count - len(selected))]
    elif len(selected) < post_count and rule.allow_repeat_after_cycle:
        remain = post_count - len(selected)
        selected += candidates[:remain]

    if campaign and len(selected) < post_count:
        return {
            "channel": channel, "rule": rule, "items": [],
            "total_candidates": len(candidates),
            "cursor_position": cursor.last_position, "cycle_no": cursor.cycle_no,
            "reason": f"Aksiya kollaji uchun 9 ta rasmli mahsulot kerak. Topildi: {len(selected)}.",
        }

    items = []
    for row in selected:
        items.append({
            "product_id": row.product.id,
            "sap_id": row.product.sap_id,
            "name": row.product.name,
            "quantity": row.quantity,
            "store_code": row.store.store_code,
            "image": bool(row.product.image),
            "image_url": row.product.image_url or "",
            "category": row.product.category.name if row.product.category else "",
            "image_path": row.product.image.path if row.product.image else "",
        })

    return {
        "channel": channel,
        "rule": rule,
        "items": items,
        "total_candidates": len(candidates),
        "cursor_position": cursor.last_position,
        "cycle_no": cursor.cycle_no,
        "reason": "",
    }



def _build_collage_caption(items, channel, rule):
    title = ""
    if _is_campaign_collage(rule):
        title = "🔥 11.11 chegirmasidagi mahsulotlarni tanishtiramiz!"
    elif getattr(rule, "source_type", None) in ("global_sale_rotation", "global_sale"):
        title = "🔥 Bahoriy chegirma"
    elif getattr(rule, "category", None):
        title = f"🔥 {rule.category.name}"
    else:
        title = "🔥 Mahsulotlar"

    lines = [escape(title), ""]
    for idx, item in enumerate(items, 1):
        price = item.get("price") or ""
        name = escape(str(item['name']))
        target = normalize_target("product_" + str(item.get("sap_id") or ""))
        if target:
            name = f'<a href="https://t.me/Mobicomorder_bot/shop?startapp={target}">{name}</a>'
        row = f"{idx}. {name}"
        if price:
            row += f" — {escape(str(price))}"
        lines.append(row)

    lines.append("")
    lines.append("Buyurtma berish uchun pastdagi tugmani bosing 👇")
    return "\n".join(lines)


def _build_collage_image(items, *, columns=2, require_all=False):
    import os
    import math
    import tempfile
    from PIL import Image, ImageOps, ImageDraw

    valid_items = [x for x in items if x.get("image_path") and os.path.exists(x["image_path"])]
    if not valid_items:
        return None
    if require_all and len(valid_items) != len(items):
        return None

    count = len(valid_items)
    cols = columns
    rows = math.ceil(count / cols)

    cell_w = 900
    cell_h = 900
    gap = 24
    pad = 30

    canvas_w = pad * 2 + cols * cell_w + (cols - 1) * gap
    canvas_h = pad * 2 + rows * cell_h + (rows - 1) * gap

    canvas = Image.new("RGB", (canvas_w, canvas_h), "white")

    for idx, item in enumerate(valid_items):
        img = Image.open(item["image_path"]).convert("RGB")
        img = ImageOps.contain(img, (cell_w, cell_h))

        cell_bg = Image.new("RGB", (cell_w, cell_h), "white")
        x0 = (cell_w - img.width) // 2
        y0 = (cell_h - img.height) // 2
        cell_bg.paste(img, (x0, y0))

        draw = ImageDraw.Draw(cell_bg)
        draw.rectangle((0, 0, cell_w - 1, cell_h - 1), outline=(230, 230, 230), width=2)

        row = idx // cols
        col = idx % cols
        px = pad + col * (cell_w + gap)
        py = pad + row * (cell_h + gap)
        canvas.paste(cell_bg, (px, py))

    fd, out_path = tempfile.mkstemp(prefix="channel_collage_", suffix=".jpg")
    os.close(fd)
    canvas.save(out_path, format="JPEG", quality=95)
    return out_path


def _build_caption(item, channel, rule):
    # Narxni hozircha simple qilib olamiz (keyin store bo‘yicha qilamiz)
    price = item.get("price") or ""

    caption = f"🔥 {item['name']}\n\n"

    if price:
        caption += f"💵 Narxi: {price}\n\n"

    caption += "Buyurtma berish uchun pastdagi tugmani bosing 👇"

    return caption


def _advance_cursor(channel, rule, preview):
    cursor = _get_or_create_cursor(channel, rule)
    total = preview["total_candidates"]
    if total <= 0:
        return cursor

    current = cursor.last_position or 0
    next_position = current + len(preview["items"])

    if next_position >= total:
        if rule.allow_repeat_after_cycle:
            next_position = 0
            cursor.cycle_no += 1
        else:
            next_position = total

    last_product_id = preview["items"][-1]["product_id"] if preview["items"] else cursor.last_product_id

    cursor.last_product_id = last_product_id
    cursor.last_position = next_position
    cursor.save(update_fields=["last_product_id", "last_position", "cycle_no", "updated_at"])
    return cursor


def send_rule_now(rule):
    from .day_product import ALBUM_SOURCES, send_day_product

    if rule.source_type in ALBUM_SOURCES:
        return send_day_product(rule)

    import os

    results = []

    for channel in [c for c in rule.channels.all() if getattr(c, "allow_posting", False)]:
        preview = get_preview_for_channel_rule(channel, rule)

        if not preview["items"]:
            PostingHistory.objects.create(
                channel=channel,
                rule=rule,
                product_ids_text="",
                products_snapshot="",
                status="skipped",
                used_fallback=False,
                error_message=preview.get("reason", "Mos mahsulot topilmadi"),
            )
            results.append({
                "channel": channel.name,
                "status": "skipped",
                "count": 0,
                "error": preview.get("reason", ""),
            })
            continue

        campaign = _is_campaign_collage(rule)
        collage_path = _build_collage_image(
            preview["items"], columns=3 if campaign else 2, require_all=campaign,
        )
        if not collage_path:
            failed_error = "Kollaj uchun mos rasm topilmadi"
            PostingHistory.objects.create(
                channel=channel,
                rule=rule,
                product_ids_text=",".join(str(x["product_id"]) for x in preview["items"]),
                products_snapshot="\n".join(f"{x['sap_id']} | {x['name']}" for x in preview["items"]),
                status="failed",
                used_fallback=False,
                error_message=failed_error,
            )
            results.append({
                "channel": channel.name,
                "status": "failed",
                "count": 0,
                "error": failed_error,
            })
            continue

        caption = _build_collage_caption(preview["items"], channel, rule)

        ok = _send_telegram_photo(
            chat_id=str(channel.chat_id),
            image_path=collage_path,
            caption=caption,
            parse_mode="HTML",
            reply_markup={
                "inline_keyboard": [[
                    {
                        "text": "🛒 Buyurtma berish",
                        "url": "https://t.me/Mobicomorder_bot"
                    }
                ]]
            }
        )

        try:
            if os.path.exists(collage_path):
                os.remove(collage_path)
        except Exception:
            pass

        if not ok:
            failed_error = "Telegramga kollaj yuborilmadi"
            PostingHistory.objects.create(
                channel=channel,
                rule=rule,
                product_ids_text=",".join(str(x["product_id"]) for x in preview["items"]),
                products_snapshot="\n".join(f"{x['sap_id']} | {x['name']}" for x in preview["items"]),
                status="failed",
                used_fallback=False,
                error_message=failed_error,
            )
            results.append({
                "channel": channel.name,
                "status": "failed",
                "count": 0,
                "error": failed_error,
            })
            continue

        PostingHistory.objects.create(
            channel=channel,
            rule=rule,
            product_ids_text=",".join(str(x["product_id"]) for x in preview["items"]),
            products_snapshot="\n".join(f"{x['sap_id']} | {x['name']}" for x in preview["items"]),
            status="sent",
            used_fallback=False,
            error_message="",
        )

        _advance_cursor(channel, rule, preview)

        results.append({
            "channel": channel.name,
            "status": "sent",
            "count": len(preview["items"]),
            "error": "",
        })

    return results
