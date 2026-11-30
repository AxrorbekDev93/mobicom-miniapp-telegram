"""Isolated worker settings; web process remains on core.settings."""
import os
from core.settings import *
INSTALLED_APPS = [*INSTALLED_APPS]
if "smartup" not in INSTALLED_APPS:
    INSTALLED_APPS.append("smartup")
# Smartup runs only in separate commands; checkout never reads these settings.
SMARTUP_INTEGRATION_ENABLED = os.getenv("SMARTUP_INTEGRATION_ENABLED", "false").strip().lower() == "true"
SMARTUP_INTEGRATION_START_AT = os.getenv("SMARTUP_INTEGRATION_START_AT", "")

# Credentials are read at runtime only; do not put actual values in source.
SMARTUP_WRITE_ENABLED = os.getenv("SMARTUP_WRITE_ENABLED", "false").strip().lower() == "true"
SMARTUP_BASE_URL = os.getenv("SMARTUP_BASE_URL", "https://aksessuar.smartup.one")
SMARTUP_PROJECT_CODE = os.getenv("SMARTUP_PROJECT_CODE", "trade0")
SMARTUP_LANG_CODE = os.getenv("SMARTUP_LANG_CODE", "ru")
SMARTUP_SESSION_COOKIE = os.getenv("SMARTUP_SESSION_COOKIE", "")
SMARTUP_HEADER_USER_ID = os.getenv("SMARTUP_HEADER_USER_ID", "")
SMARTUP_HEADER_FILIAL_ID = os.getenv("SMARTUP_HEADER_FILIAL_ID", "")
SMARTUP_PRICE_MISMATCH_POLICY = os.getenv("SMARTUP_PRICE_MISMATCH_POLICY", "block")

# Smartup auto-login credentials. Values must come from environment only.
SMARTUP_USERNAME = os.getenv("SMARTUP_USERNAME", os.getenv("SMARTUP_LOGIN", ""))
SMARTUP_PASSWORD = os.getenv("SMARTUP_PASSWORD", "")

# No default interpretation of delivered/sold/returned quantities. Set only after
# capture + business policy approval; an unset value requires manual review.
SMARTUP_CONFIRM_QUANTITY_FIELD = os.getenv("SMARTUP_CONFIRM_QUANTITY_FIELD", "")
SMARTUP_RECONCILIATION_QUANTITY_FIELD = os.getenv("SMARTUP_RECONCILIATION_QUANTITY_FIELD", "delivery_quant")

# Requires an approved cutover audit when the legacy production queue exists.
SMARTUP_LEGACY_SENDER_DISABLED = os.getenv("SMARTUP_LEGACY_SENDER_DISABLED", "false").lower() == "true"

# Explicit automation identity, independent of credential/header defaults.
SMARTUP_EXPECTED_USER_ID = os.getenv("SMARTUP_EXPECTED_USER_ID", "")
SMARTUP_EXPECTED_FILIAL_ID = os.getenv("SMARTUP_EXPECTED_FILIAL_ID", "")
SMARTUP_EXPECTED_ROOM_IDS = [x.strip() for x in os.getenv("SMARTUP_EXPECTED_ROOM_IDS", "").split(",") if x.strip()]

SMARTUP_AUTOSEND_ALLOWED_SMARTUP_IDS = os.getenv("SMARTUP_AUTOSEND_ALLOWED_SMARTUP_IDS", "")

from pathlib import Path
_pilot_boundary = Path("/opt/mobicom-smartup/pilot-start-at")
if _pilot_boundary.is_file():
    SMARTUP_INTEGRATION_START_AT = _pilot_boundary.read_text().strip()

SMARTUP_DISCOUNT_ROUNDING_TOLERANCE = os.getenv("SMARTUP_DISCOUNT_ROUNDING_TOLERANCE", "10")

# Deployment-owned adapters; never infer a loyalty schema or deleted-list route.
SMARTUP_LOYALTY_REFUND_ADAPTER = os.getenv('SMARTUP_LOYALTY_REFUND_ADAPTER', 'smartup.loyalty_refunds.refund_cashback')
SMARTUP_RECONCILIATION_NOTIFY = os.getenv('SMARTUP_RECONCILIATION_NOTIFY', '')
CASHBACK_MIN_PAYABLE = os.getenv('CASHBACK_MIN_PAYABLE', '1')
SMARTUP_MONITORING_CHAT_ID = os.getenv('SMARTUP_MONITORING_CHAT_ID', '')
SMARTUP_CONNECTOR1_TOPIC_ID = os.getenv('SMARTUP_CONNECTOR1_TOPIC_ID', '')
SMARTUP_CONNECTOR2_TOPIC_ID = os.getenv('SMARTUP_CONNECTOR2_TOPIC_ID', os.getenv('SMARTUP_MONITORING_TOPIC_ID', ''))
if SMARTUP_MONITORING_CHAT_ID and not SMARTUP_RECONCILIATION_NOTIFY:
    SMARTUP_RECONCILIATION_NOTIFY = 'smartup.monitoring.reconciliation_telegram'

SMARTUP_NEW_ORDER_CONTROL_TOPIC_ID = os.getenv('SMARTUP_NEW_ORDER_CONTROL_TOPIC_ID', '')

# The worker's TELEGRAM_BOT_TOKEN belongs to Smartup monitoring, not SaleGroup.
# Read the existing web bot credential without inheriting the worker override.
from dotenv import dotenv_values
SALE_GROUP_TELEGRAM_BOT_TOKEN = dotenv_values(Path(BASE_DIR) / ".env").get("TELEGRAM_BOT_TOKEN", "") or ""

# Discovery-only cutover; never replace existing queue/recovery history boundary.
_autosend_cutover = Path('/opt/mobicom-smartup/production-cutover-at')
SMARTUP_PRODUCTION_CUTOVER_AT = _autosend_cutover.read_text().strip() if _autosend_cutover.is_file() else ''
