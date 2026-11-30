import hashlib
import hmac
import json
import logging
import time
from urllib.parse import parse_qsl

from django.conf import settings

logger = logging.getLogger(__name__)


def parse_init_data(init_data: str):
    if not init_data:
        logger.warning("TG PARSE FAIL: empty init_data")
        return None

    try:
        data = dict(parse_qsl(init_data, keep_blank_values=True))
    except Exception as e:
        logger.warning("TG PARSE FAIL: parse_qsl error=%s", e)
        return None

    received_hash = data.pop("hash", None)
    if not received_hash:
        logger.warning("TG PARSE FAIL: no hash keys=%s", list(data.keys()))
        return None

    bot_token = getattr(settings, "TELEGRAM_BOT_TOKEN", "") or ""
    if not bot_token:
        logger.warning("TG PARSE FAIL: no TELEGRAM_BOT_TOKEN")
        return None

    data_check_string = "\n".join(f"{k}={v}" for k, v in sorted(data.items()))

    secret_key = hmac.new(
        b"WebAppData",
        bot_token.encode("utf-8"),
        hashlib.sha256,
    ).digest()

    calculated_hash = hmac.new(
        secret_key,
        data_check_string.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()

    if not hmac.compare_digest(calculated_hash, received_hash):
        logger.warning(
            "TG PARSE FAIL: hash mismatch calc=%s recv=%s keys=%s",
            calculated_hash[:12],
            received_hash[:12],
            list(data.keys()),
        )
        return None

    try:
        auth_date = int(data.get("auth_date", "0"))
        if auth_date and abs(int(time.time()) - auth_date) > 86400:
            logger.warning("TG PARSE FAIL: auth_date expired auth_date=%s", auth_date)
            return None
    except Exception as e:
        logger.warning("TG PARSE FAIL: auth_date parse error=%s", e)
        return None

    user_raw = data.get("user")
    if user_raw:
        try:
            user_obj = json.loads(user_raw)
            if isinstance(user_obj, dict) and "id" in user_obj:
                data["telegram_user_id"] = str(user_obj["id"])
        except Exception as e:
            logger.warning("TG PARSE WARN: user parse error=%s", e)

    logger.warning(
        "TG PARSE OK: telegram_user_id=%s keys=%s",
        data.get("telegram_user_id"),
        list(data.keys()),
    )
    return data
