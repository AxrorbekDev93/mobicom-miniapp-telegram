"""Local development settings. Production settings.py is left untouched."""
from .settings import *  # noqa

DEBUG = True
ALLOWED_HOSTS = ["*"]
ERROR_ALERTS_ENABLED = False
WEBAPP_URL = "http://127.0.0.1:8000"

# Mini app opened inside real Telegram through a temporary public HTTPS tunnel (cloudflared):
# trust the tunnel's X-Forwarded-Proto so Django builds https:// URLs, and accept its origin for POSTs.
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
CSRF_TRUSTED_ORIGINS = [*globals().get("CSRF_TRUSTED_ORIGINS", []), "https://*.trycloudflare.com"]
