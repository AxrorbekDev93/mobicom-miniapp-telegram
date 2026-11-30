"""Navigation metadata only. No customer/order DB writes or schema migrations.

Durable across gunicorn workers and admin approval. A separate, private directory
must be writable by the existing application user; never put it in media/static.
Only verified Telegram identities may be used as owners by callers.
"""
import hashlib
import hmac
import json
import os
import re
import tempfile
import time
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
from django.conf import settings

TTL_SECONDS = 30 * 24 * 60 * 60


def normalize_target(value):
    if not isinstance(value, str) or len(value) > 512:
        return ""
    if re.fullmatch(r"product_[A-Za-z0-9_-]+", value):
        return value
    if re.fullmatch(r"category_[1-9][0-9]*", value) and int(value[9:]) <= 9007199254740991:
        return value
    if re.fullmatch(r"collection_[1-9][0-9]*", value) and int(value[11:]) <= 9007199254740991:
        return value
    return ""


def target_route(value):
    value = normalize_target(value)
    if value.startswith("product_"):
        return "/product/sap/" + value[8:]
    if value.startswith("category_"):
        return "/catalog?category_id=" + value[9:]
    if value.startswith("collection_"):
        return "/catalog?collection_id=" + value[11:]
    return ""


def _state_path(telegram_id, namespace="telegram"):
    if namespace not in ("telegram", "otp"):
        raise ValueError("Invalid navigation namespace")
    owner = str(telegram_id)
    if not re.fullmatch(r"[1-9][0-9]{0,19}", owner):
        raise ValueError("Invalid Telegram identity")
    configured = getattr(settings, "DEEP_LINK_STATE_DIR", None)
    directory = Path(configured) if configured else Path(settings.BASE_DIR) / ".deep-link-state"
    # Do not put Telegram identifiers or session credentials in filenames/content.
    digest = hmac.new(settings.SECRET_KEY.encode(), ("deep-link:" + namespace + ":" + owner).encode(), hashlib.sha256).hexdigest()
    return directory / (digest + ".json")


def _remember(telegram_id, value, namespace="telegram", ttl=TTL_SECONDS):
    value = normalize_target(value)
    if not value:
        return False  # An ordinary /start must not erase a pending destination.
    path = _state_path(telegram_id, namespace)
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    body = {"target": value, "expires_at": int(time.time()) + ttl}
    fd, temporary = tempfile.mkstemp(prefix=".pending-", dir=path.parent)
    try:
        with os.fdopen(fd, "w") as stream:
            json.dump(body, stream)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)
    return True


def _pending(telegram_id, namespace="telegram"):
    path = _state_path(telegram_id, namespace)
    try:
        with path.open() as stream:
            body = json.loads(stream.read(2048))
        expiry = body.get("expires_at")
        if not isinstance(expiry, int) or expiry <= time.time():
            return ""
        return normalize_target(body.get("target"))
    except (OSError, ValueError, TypeError, AttributeError):
        return ""


def remember_target(telegram_id, value):
    return _remember(telegram_id, value)


def pending_target(telegram_id):
    return _pending(telegram_id)


def remember_otp_target(otp_id, value):
    return _remember(otp_id, value, namespace="otp", ttl=300)


def otp_target(otp_id):
    return _pending(otp_id, namespace="otp")


def clear_otp_target(otp_id):
    try:
        _state_path(otp_id, "otp").unlink(missing_ok=True)
    except OSError:
        pass  # Already expiring metadata; must not undo successful login.


def continuation_url(telegram_id):
    """Use the configured WebApp URL and a canonical route, never user redirects.

    The route is also understood by the current production hash router. Keeping
    startapp in the button query lets new clients restore even if the WebView
    starts with Telegram metadata in place of the hash.
    """
    base = getattr(settings, "WEBAPP_URL", "https://mobicomloyalty.uz")
    target = pending_target(telegram_id)
    if not target:
        return base
    url = urlsplit(base)
    query = [(k, v) for k, v in parse_qsl(url.query, keep_blank_values=True)
             if k not in ("startapp", "tgWebAppStartParam")]
    query.append(("startapp", target))
    return urlunsplit((url.scheme, url.netloc, url.path, urlencode(query), target_route(target)))
