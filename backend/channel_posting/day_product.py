import base64
import io
import json
from html import escape
from pathlib import Path

import numpy as np
import requests
from PIL import Image, ImageDraw, ImageFilter, ImageOps

from notifications.services import _get_bot_token
from stores.models import ProductStock
from django.db import transaction
from .models import PostingCursor, PostingHistory, TelegramChannel

SOURCE = "day_product"
NEW_PRODUCT_SOURCE = "new_product_album"
OUTLET_SOURCE = "outlet_album"
ALBUM_SOURCES = {SOURCE, NEW_PRODUCT_SOURCE, OUTLET_SOURCE}


def album_settings(rule):
    if rule and rule.source_type == NEW_PRODUCT_SOURCE:
        return 5, "Yangilik mahsulotlar", "new_product_template.png", 1008
    if rule and rule.source_type == OUTLET_SOURCE:
        return 6, "Outlet", "outlet_template.png", 890
    return 6, "Kun mahsuloti", "day_product_template.png", 1035

CHANNELS = {
    "-1002080677261": ("Mobicom Buxoro", "80"),
    "-1003756050444": ("Mobicom O'rikzor test", "44"),
    "-1001597239545": ("Mobicom savdo uyi", "44"),
    "-1001841190370": ("Mobicom Vodiy", "60"),
    "-1001954609482": ("Mobicom Namangan", "50"),
    "-1002079337744": ("Mobicom Qarshi", "70"),
    "-1002682440912": ("Mobicom Qo'qon Filiali", "40"),
    "-1002494599359": ("Mobicom", "44"),
    "-1002194813648": ("ᴍᴏʙɪᴄᴏᴍ ᴜʀɢᴀɴᴄʜ", "90"),
    "-1002085292785": ("Mobicom Samarqand", "31"),
    "-1002316458790": ("Mobicom Navoiy", "85"),
    "-1003788053321": ("Mobicom Nukus", "95"),
    "-1003921480913": ("Probniy", "44"),
}


def short_product_name(name):
    words = str(name).split()
    kept = []
    for word in words:
        # Model codes and technical specifications begin the optional suffix.
        if any(char.isdigit() for char in word) or word.casefold() in {"wi-fi", "wifi", "grey", "gray", "black", "blue", "white", "lux"}:
            break
        kept.append(word)
    return " ".join(kept[:4]) or " ".join(words[:2])


def remove_catalog_background(image):
    sample = image.copy()
    sample.thumbnail((720, 720), Image.Resampling.LANCZOS)
    pixels = np.asarray(sample, dtype=np.int16)
    light = pixels.min(axis=2)
    chroma = np.ptp(pixels, axis=2)
    edge = np.concatenate((light[0], light[-1], light[:, 0], light[:, -1]))
    threshold = max(175, min(225, int(np.percentile(edge, 25)) - 23))
    background = ((light >= threshold) & (chroma <= 36)).astype(np.uint8) * 255
    flood = Image.new("L", (sample.width + 2, sample.height + 2), 255)
    flood.paste(Image.fromarray(background), (1, 1))
    ImageDraw.floodfill(flood, (0, 0), 128)
    connected = np.asarray(flood)[1:-1, 1:-1] == 128
    if not connected.any():
        return image.convert("RGBA")
    mask = Image.fromarray(np.where(connected, 0, 255).astype(np.uint8))
    bounds = mask.getbbox()
    if not bounds:
        return image.convert("RGBA")
    mask = mask.filter(ImageFilter.GaussianBlur(0.65)).resize(image.size, Image.Resampling.LANCZOS)
    result = image.convert("RGBA")
    result.putalpha(mask)
    return result.crop(mask.getbbox())


def render_box(row, template, y):
    with Image.open(row.product.image.path) as source:
        image = ImageOps.exif_transpose(source).convert("RGB")
    subject = remove_catalog_background(image)
    box = ImageOps.contain(subject, (523, 578), Image.Resampling.LANCZOS)
    canvas=template.copy()
    x=(1254-box.width)//2
    shade=Image.new("RGBA",canvas.size)
    ImageDraw.Draw(shade).ellipse((x-6,y-9,x+box.width+6,y+9),fill=(50,8,12,100))
    shade=shade.filter(ImageFilter.GaussianBlur(5))
    canvas.paste(shade,(0,0),shade)
    canvas.paste(box,(x,y-box.height),box)
    return canvas



def stock_for(channel, require_image=True):
    mapping = CHANNELS.get(channel.chat_id)
    if not mapping or not channel.store_id or not channel.store.is_active or channel.store.store_code != mapping[1]:
        return ProductStock.objects.none()
    stock = ProductStock.objects.filter(
        store_id=channel.store_id,
        quantity__gte=max(1, channel.min_stock_threshold),
        product__is_active=True,
    )
    return stock.exclude(product__image="").exclude(product__image__isnull=True) if require_image else stock


def eligible_stock(channel, rule):
    stock = stock_for(channel)
    if rule and rule.source_type == NEW_PRODUCT_SOURCE:
        from core.currency import default_currency
        from new_arrivals.availability import visible_new_products

        visible = visible_new_products().filter(currency=default_currency())
        stock = stock.filter(product_id__in=visible.values("pk"))
    if rule and rule.source_type == OUTLET_SOURCE:
        from core.currency import default_currency
        from pricing.services import build_price_maps

        currency = default_currency()
        stock = stock.filter(product__is_active=True, product__currency=currency)
        outlets = build_price_maps(stock.values("product_id"), None)["outlet"]
        stock = stock.filter(product_id__in=[
            product_id for product_id, sale in outlets.items() if sale.currency == currency
        ])
    if rule and rule.category_id:
        stock = stock.filter(product__category_id=rule.category_id)
    return stock


def sent_in_cycle(channel, cursor):
    history = PostingHistory.objects.filter(channel=channel, status="sent")
    if cursor and cursor.last_position:
        history = history.filter(pk__gte=cursor.last_position)
    seen = set()
    for pk, raw in history.values_list("pk", "product_ids_text"):
        ids = raw.split(",")
        if cursor and pk == cursor.last_position:
            ids = ids[cursor.last_product_id or 0:]
        seen.update(int(value) for value in ids if value.isdigit())
    return seen


def prepare_album(channel, rule):
    from .planning import prepare_planned_album
    return prepare_planned_album(channel, rule)


def prepare(channel, rule=None):
    rows, photos, _ = prepare_album(channel, rule)
    return rows, photos


def preview_items(photos):
    return [(key, base64.b64encode(photo).decode("ascii")) for key, photo in photos.items()]


def send_day_product(rule, approved=None, scheduled_at=None):
    from .planning import ensure_weekly_plans
    ensure_weekly_plans()
    count, title, _, _ = album_settings(rule)
    results = []
    for channel_id in rule.channels.filter(allow_posting=True).values_list("pk", flat=True):
        with transaction.atomic():
            channel = TelegramChannel.objects.select_for_update().get(pk=channel_id)
            if not channel.allow_posting:
                continue
            if scheduled_at:
                _, created = PostingCursor.objects.get_or_create(
                    channel=channel, rule=rule, cursor_key=f"album-slot:{scheduled_at.isoformat()}"
                )
                if not created:
                    continue
            results.append(send_channel_album(rule, channel, count, title, approved))
    return results


def send_channel_album(rule, channel, count, title, approved):
    rows, tail = [], None
    status, error, message_ids = "failed", "", ""
    from django.utils import timezone
    from .models import WeeklyPostPlan
    plan = WeeklyPostPlan.objects.select_for_update().filter(date=timezone.localdate(), channel=channel, rule=rule).first()
    if plan and plan.sent_at:
        return {"channel": channel.name, "status": "skipped", "error": "Bugungi reja allaqachon yuborilgan."}
    try:
        rows, photos, tail = prepare_album(channel, rule)
        if approved is not None and approved.get(str(channel.pk)) != [row.product_id for row in rows]:
            return {"channel": channel.name, "status": "skipped", "error": "Tanlov o‘zgardi. Previewni qayta tekshiring."}
        if approved is None and len(photos) == count and eligible_stock(channel, rule).filter(pk__in=[row.pk for row in rows]).count() != count:
            rows, photos, tail = prepare_album(channel, rule)
        if len(photos) != count or eligible_stock(channel, rule).filter(pk__in=[row.pk for row in rows]).count() != count:
            status, error = "skipped", f"{count} ta tayyor mahsulot kerak. Topildi: {len(rows)}. Haftalik ro‘yxat, rasm va filial qoldig‘ini tekshiring."
        else:
            media = [{"type": "photo", "media": "attach://" + key} for key in photos]
            links = [
                f'<a href="https://t.me/Mobicomorder_bot/shop?startapp=product_{row.product.sap_id}">{escape(short_product_name(row.product.name))}</a>'
                for row in rows
            ]
            product_links = "\n".join(links)
            if rule.source_type == NEW_PRODUCT_SOURCE:
                caption = (
                    "<b>🆕 MOBICOMDA YANGILIKLAR!</b>\n\n"
                    "Yangi mahsulotlar bilan tanishing!\n\n"
                    f"👇 <b>Yangiliklarni ko‘rish va buyurtma berish:</b>\n{product_links}\n\n"
                    "📲 Batafsil ma’lumot, narx va mavjudlik — Mini App’da. Yoqtirganingizni tanlang va buyurtma bering!"
                )
            elif rule.source_type == SOURCE:
                caption = (
                    "<b>⚡️KUN MAHSULOTLARI!</b>\n\n"
                    "Xaridorgir mahsulotlarni siz uchun bir joyda jamladik!\n\n"
                    f"🛍 <b>Mahsulotlarni ko‘rish va buyurtma berish:</b>\n{product_links}\n\n"
                    "📲 Narx va mavjudlikni Mini App’da tekshiring — buyurtmangizni shu yerning o‘zida rasmiylashtiring!"
                )
            else:
                caption = (
                    "<b>🔥 OUTLET — FOYDALI NARXLARNI QO‘LDAN BOY BERMANG!</b>\n\n"
                    "Tanlangan mahsulotlar endi yanada qulay narxlarda!\n\n"
                    f"👇 <b>Chegirmali mahsulotlarni ko‘rish:</b>\n{product_links}\n\n"
                    "⏳ Mahsulotlar soni cheklangan. Amaldagi narx va mavjudlikni Mini App’da tekshiring!"
                )
            media[0].update(parse_mode="HTML", caption=caption)
            response = requests.post(
                "https://api.telegram.org/bot" + _get_bot_token() + "/sendMediaGroup",
                data={"chat_id": channel.chat_id, "media": json.dumps(media)},
                files={key: (key + ".jpg", photo, "image/jpeg") for key, photo in photos.items()},
                timeout=30,
            ).json()
            if response.get("ok") and len(response.get("result", [])) == count:
                status = "sent"
                message_ids = ",".join(str(item["message_id"]) for item in response["result"])
            else:
                error = f"Telegram yuborishni tasdiqlamadi ({response.get('error_code', 'noma’lum')})."
    except (requests.RequestException, ValueError, OSError):
        error = "Rasm tayyorlash yoki Telegram javobini olishda xatolik."
    history = PostingHistory.objects.create(
        channel=channel, rule=rule, status=status, error_message=error,
        product_ids_text=",".join(str(row.product_id) for row in rows),
        products_snapshot="\n".join(f"{row.product.sap_id} | {row.product.name}" for row in rows),
        telegram_message_id=message_ids,
    )
    if plan:
        plan.last_error = error
        plan.history = history
        if status == "sent":
            plan.sent_at = timezone.now()
        plan.save(update_fields=["last_error", "history", "sent_at"])
    if status == "sent" and tail is not None:
        cursor = PostingCursor.objects.filter(channel=channel, cursor_key="album-channel-cycle").first()
        if cursor is None:
            cursor = PostingCursor(channel=channel, rule=rule, cursor_key="album-channel-cycle")
        cursor.cycle_no += 1
        cursor.last_position = history.pk
        cursor.last_product_id = tail
        cursor.save()
    return {"channel": channel.name, "status": status, "error": error}
