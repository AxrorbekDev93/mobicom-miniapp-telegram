"""Opt-in, bounded, best-effort Telegram operational alerts. No request bodies."""
import logging
import queue
import re
import threading
import time
import uuid
from collections import OrderedDict
from datetime import datetime, timezone
from django.conf import settings
from django.db import close_old_connections

logger = logging.getLogger(__name__)
CODES = {
    'SOURCE_UNAVAILABLE': 'Mahsulot yoki filial mavjud emas',
    'PRODUCT_UNAVAILABLE': 'Mahsulot mavjud emas',
    'INSUFFICIENT_STOCK': 'Qoldiq yetishmaydi',
    'CART_PRICE_CHANGED': 'Narx yoki savat shartlari o‘zgargan',
    'PRICE_CONFIRMATION_REQUIRED': 'Narx tasdig‘i yaroqsiz yoki eskirgan',
    'INVALID_PRICE': 'Narx yaroqsiz',
    'CREATE_ORDER_ERROR': 'Buyurtma yaratishda server xatosi',
    'IDEMPOTENCY_CONFLICT': 'Takroriy tasdiqlash ma’lumoti farq qiladi',
    'ORDER_LIMIT_EXCEEDED': 'Buyurtma chegarasi oshgan',
}
PATHS = {'/api/orders/create/': 'Checkout', '/api/mobile/v1/checkout/': 'Mobile checkout',
         '/api/cart/': 'Cart', '/api/cart/add/': 'Cart add', '/api/cart/add-batch/': 'Cart batch',
         '/api/cart/update/': 'Cart update', '/api/cart/remove/': 'Cart remove'}


def enabled():
    return bool(getattr(settings, 'ERROR_ALERTS_ENABLED', False) and
                re.fullmatch(r'-[0-9]{5,20}', str(getattr(settings, 'ERROR_ALERTS_CHAT_ID', ''))))


def event_for(request, response):
    path = request.path_info.rstrip('/') + '/'
    status = response.status_code
    if not path.startswith('/api/') or status < 400:
        return None
    data = getattr(response, 'data', None)
    code = (data.get('error') or data.get('code') or data.get('detail')) if isinstance(data, dict) else None
    if status >= 500:
        code = 'SERVER_ERROR'
    elif path not in PATHS or not isinstance(code, str) or code not in CODES:
        return None
    # Fixed labels, never URLs/query/body/headers/error text/tracebacks.
    return {'id': uuid.uuid4().hex[:12], 'time': datetime.now(timezone.utc).isoformat(),
            'area': PATHS.get(path, 'API'), 'status': status, 'code': code,
            'telegram_id': getattr(request, 'telegram_id', None)}


class Dispatcher:
    def __init__(self, send=None, clock=time.monotonic):
        self.queue = queue.Queue(maxsize=100)
        self.lock = threading.Lock()
        self.thread = None
        self.seen = OrderedDict()
        self.last_send = float('-inf')
        self.send = send or deliver
        self.clock = clock

    def enqueue(self, event):
        with self.lock:
            if self.thread is None or not self.thread.is_alive():
                self.thread = threading.Thread(target=self.run, daemon=True, name='mobicom-error-alerts')
                self.thread.start()
        try:
            self.queue.put_nowait(event)
        except queue.Full:
            logger.warning('Error alert queue full; notification dropped')

    def dispatch(self, event):
        if not enabled():
            return
        now = self.clock()
        key = (event.get('telegram_id'), event['area'], event['code'])
        previous = self.seen.get(key)
        if previous and now - previous[0] < 300:
            self.seen[key] = (previous[0], previous[1] + 1)
            return
        if now - self.last_send < 10:
            return  # Bound group traffic during an incident.
        repeats = previous[1] if previous else 0
        self.seen[key] = (now, 0)
        self.seen.move_to_end(key)
        while len(self.seen) > 1000:
            self.seen.popitem(last=False)
        self.last_send = now
        self.send(event, repeats)

    def run(self):
        while True:
            event = self.queue.get()
            try:
                close_old_connections()
                self.dispatch(event)
            except Exception:
                # Exception text may contain a Telegram token/URL; never log it.
                logger.warning('Error alert delivery failed')
            finally:
                close_old_connections()
                self.queue.task_done()


def deliver(event, repeats):
    if not enabled():
        return
    from customers.models import Customer
    import requests
    token = getattr(settings, 'TELEGRAM_BOT_TOKEN', '')
    if not token:
        return
    customer_id = Customer.objects.filter(telegram_id=event.get('telegram_id')).values_list('pk', flat=True).first() if event.get('telegram_id') else None
    logger.warning('Mini App incident id=%s customer=%s area=%s code=%s status=%s',
                   event['id'], customer_id, event['area'], event['code'], event['status'])
    # Customer PK is enough to investigate; no names, phones or Telegram IDs sent.
    text = '\n'.join(['🔴 Mobicom — ' + event['area'],
        'Mijoz: #' + str(customer_id) if customer_id else 'Mijoz: aniqlanmagan',
        'Sabab: ' + CODES.get(event['code'], 'Server xatosi'),
        'Kod: ' + event['code'], 'HTTP: ' + str(event['status']),
        'Vaqt (UTC): ' + event['time'], 'Tekshiruv: ' + event['id'],
        'Oldingi oynada takrorlar: ' + str(repeats)])
    response = requests.post(f'https://api.telegram.org/bot{token}/sendMessage',
        json={'chat_id': str(settings.ERROR_ALERTS_CHAT_ID), 'text': text}, timeout=(2, 4), allow_redirects=False)
    if response.status_code != 200 or response.json().get('ok') is not True:
        logger.warning('Telegram error alert was not accepted')


dispatcher = Dispatcher()


class ErrorAlertMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        try:
            if enabled():
                event = event_for(request, response)
                if event:
                    dispatcher.enqueue(event)
        except Exception:
            logger.warning('Error alert capture failed')
        return response
