"""Narrow, non-blocking adapter; all order actions remain in existing handlers."""
from functools import lru_cache
import importlib.util
import logging


@lru_cache(maxsize=1)
def inbox_module():
    spec=importlib.util.spec_from_file_location('mobicom_sales_inbox','/opt/mobicom-sales-daily-report/inbox.py')
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    return module


def handle(request,data):
    try:
        return inbox_module().enqueue(data,secret=request.headers.get('X-Telegram-Bot-Api-Secret-Token'))
    except Exception:
        logging.getLogger(__name__).exception('Sales group inbox unavailable')
        # Let Telegram retry, rather than acknowledging a message that was not saved.
        message=data.get('message') or {}
        if (message.get('reply_to_message') or {}).get('from',{}).get('id')==8576817568:
            raise
        return False
