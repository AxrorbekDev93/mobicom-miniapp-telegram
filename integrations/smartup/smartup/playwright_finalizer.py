"""Captured Smartup UI adapter. One browser per job, at most one save request."""
from collections import Counter
from decimal import Decimal
from datetime import datetime
import json
from urllib.parse import urlsplit, parse_qs
from django.conf import settings
from .errors import ValidationIssue, UnknownWriteResult
from .finalizer import GuardedUIFinalizer
from .payload import number
from .pilot import fresh_pilot_guard as _fresh_pilot_guard
from concurrent.futures import ThreadPoolExecutor
from .margin_guard import zero_margin_key
from .browser_session import SmartupLockRecovery

ORIGIN = 'https://aksessuar.smartup.one'
SAVE_PATH = '/b/deal/deal_add+x$save'
READ_PATHS = {'/b/anor/m$session'}
for form, actions in {
    '/deal/deal_add+x': ['model', 'table_room', 'table_user', 'table_person', 'next_step',
                        'products', 'services', 'find_extra_data', 'get_limit', 'get_person_balance'],
    '/deal/deal_product_list+x': ['model', 'price_types', 'get_products'],
}.items():
    READ_PATHS.update('/b' + form + '&' + a for a in actions)


def fresh_pilot_guard(job, payload):
    # Playwright owns an asyncio loop even through its synchronous API. ORM work
    # uses a separate thread/connection; DJANGO_ALLOW_ASYNC_UNSAFE is never enabled.
    def check():
        from django.db import close_old_connections, connections
        close_old_connections()
        try:
            return _fresh_pilot_guard(job, payload)
        finally:
            connections.close_all()
    with ThreadPoolExecutor(max_workers=1) as pool:
        return pool.submit(check).result()


def money(v):
    return str(number(v).quantize(Decimal('.01')))


def quantities(ids, quants):
    result = {}
    for pid, q in zip(ids, quants):
        result[str(pid)] = result.get(str(pid), Decimal(0)) + number(q)
    return {k: str(v.normalize()) for k, v in result.items()}


def expected_state(payload, report):
    result = {k: str(payload[k]) for k in ('person_id', 'room_id', 'user_id', 'state')}
    result.update(sku_count=len(set(payload['product_ids'])),
                  quantities=quantities(payload['product_ids'], payload['quants']),
                  total=money(payload['payment']['total_amount']), discount=money(report['sent_discount_total']))
    return result


def validate_wire(expected, actual):
    """Validate the actual browser request, not only the visible summary."""
    if not isinstance(actual, dict) or not str(expected.get('person_id') or '').strip():
        raise ValidationIssue('finalizer_guard_mismatch')
    for key in ('deal_id', 'room_id', 'person_id', 'user_id', 'state', 'note', 'expeditor_id',
                'deal_date', 'delivery_date', 'contract_id', 'invoice_id', 'bank_account_id', 'van_id'):
        if str(actual.get(key) or '') != str(expected.get(key) or ''):
            raise ValidationIssue('finalizer_guard_mismatch')
    arrays = ('product_ids', 'quants', 'prices', 'warehouses', 'price_types', 'currency_ids',
              'cards', 'expiry_dates', 'margin_kinds', 'margins', 'bonus_ids', 'load_ids')
    def rows(data):
        n = len(data['product_ids'])
        if not n or any(len(data[k]) != n for k in arrays):
            raise ValidationIssue('finalizer_guard_mismatch')
        return Counter((str(pid), number(q), number(p), str(w), str(pt), str(c), str(card or ''),
                        str(exp or ''), *zero_margin_key(k, m), str(b or ''), str(l or ''))
                       for pid, q, p, w, pt, c, card, exp, k, m, b, l in zip(*(data[k] for k in arrays)))
    if rows(expected) != rows(actual):
        raise ValidationIssue('finalizer_guard_mismatch')
    for key in ('payment_type_id', 'currency_id'):
        if str(expected['payment'].get(key)) != str(actual.get('payment', {}).get(key)):
            raise ValidationIssue('finalizer_guard_mismatch')
    if number(expected['payment']['total_amount']) != number(actual['payment']['total_amount']):
        raise ValidationIssue('finalizer_guard_mismatch')


def product_variant_index(rows, payload, index):
    """Pick the exact prepared variant, never autocomplete's first price type."""
    fields = {'product_id': 'product_ids', 'warehouse_id': 'warehouses',
              'price_type_id': 'price_types', 'currency_id': 'currency_ids',
              'card_id': 'cards', 'exp_date_id': 'expiry_dates'}
    matches = [i for i, row in enumerate(rows)
               if all(str(row.get(field) or '') == str(payload[array][index] or '')
                      for field, array in fields.items())
               and number(row.get('price')) == number(payload['prices'][index])]
    if len(matches) != 1:
        raise ValidationIssue('finalizer_guard_mismatch', {'guard_fields': ['product_variant']})
    return matches[0]


class PlaywrightFinalizer(GuardedUIFinalizer):
    def __init__(self):
        super().__init__(self)
        self.pw = self.browser = self.page = None
        self.save_budget = 0
        self.finish_clicked = self.confirm_clicked = False
        self.save_attempted = False
        self.save_forwarded = False
        self.result = None
        self.read_only = False

    def close(self):
        if self.browser:
            self.browser.close()
        if self.pw:
            self.pw.stop()
        self.browser = self.pw = self.page = None

    def _route(self, route):
        req = route.request
        url = urlsplit(req.url)
        if (url.scheme, url.netloc) != ('https', 'aksessuar.smartup.one'):
            return route.abort()
        if req.method == 'POST' and url.path == SAVE_PATH:
            # Consume before any checks: a failed request can never be retried.
            permit = self.save_budget == 1 and not self.save_attempted and not self.read_only
            self.save_budget = 0
            self.save_attempted = True
            try:
                if not permit:
                    raise UnknownWriteResult()
                fresh_pilot_guard(self.sync, self.prepared['payload'])
                body = req.post_data_json
                if isinstance(body, dict) and 'param' in body:
                    body = json.loads(body['param']) if isinstance(body['param'], str) else body['param']
                validate_wire(self.prepared['payload'], body)
                headers = req.all_headers()
                if str(headers.get('user_id')) != '108618' or str(headers.get('filial_id')) != '499598':
                    raise ValidationIssue('automation_identity_mismatch')
            except Exception:
                return route.abort()
            self.save_forwarded = True
            return route.continue_()
        if ((req.method in ('GET', 'HEAD') and not url.path.startswith('/b/'))
                or (req.method == 'POST' and url.path in READ_PATHS)):
            return route.continue_()
        return route.abort()

    def _scope(self, expression):
        return self.page.locator('input[ng-model="d.room_name"]').first.evaluate(
            'e=>{const s=angular.element(e).scope(),d=s.d;return (' + expression + ')}')

    def _settle(self):
        self.page.wait_for_load_state('networkidle', timeout=20000)

    def _next_step(self):
        index = int(self._scope('s.cur_index()'))
        endpoint = {0:'&next_step', 1:'&find_extra_data'}.get(index)
        if endpoint:
            with self.page.expect_response(lambda r: '/b/deal/deal_add+x'+endpoint in r.url) as response:
                self.page.locator('[ng-click="controlSteps(1)"]').click()
            response.value.body()
        else:
            self.page.locator('[ng-click="controlSteps(1)"]').click()
        self.page.wait_for_function("i=>angular.element(document.querySelector('input[ng-model=\"d.room_name\"]')).scope().cur_index()===i", arg=index+1)
        if index == 1:
            # Network-idle can still describe the previous step. Wait for the
            # asynchronous amount calculation to render the payment controls.
            self.page.locator('[ng-model="d.payment.payment_type_id"] .ui-select-toggle').wait_for(state='visible')

    def _select(self, model, name, expected_id, id_key):
        # A locked preset with the exact required identity needs no edit.
        if str(self._scope('d.' + id_key)) == str(expected_id):
            return
        field = self.page.locator('input[ng-model="' + model + '"]').first
        field.fill(name)
        self.page.get_by_text(name, exact=True).last.click()
        self._settle()
        if str(self._scope('d.' + id_key)) != str(expected_id):
            raise ValidationIssue('finalizer_guard_mismatch')

    def prepare(self, *, sync, prepared, client, read_only=False):
        from playwright.sync_api import sync_playwright
        from .models import SmartupStoreMapping
        self.read_only = read_only
        if not read_only:
            fresh_pilot_guard(sync, prepared['payload'])
        elif not str(prepared['payload'].get('person_id') or '').strip():
            raise ValidationIssue('finalizer_guard_mismatch')
        self.sync, self.prepared, self.client = sync, prepared, client
        p = prepared['payload']
        mapping = SmartupStoreMapping.objects.get(smartup_workplace_code=p['room_id'], is_active=True)
        self.pw = sync_playwright().start()
        self.browser = self.pw.chromium.launch(headless=True, args=['--disable-logging'])
        ctx = self.browser.new_context(viewport={'width':1500,'height':1000}, service_workers='block')
        ctx.route('**/*', self._route)
        ctx.add_cookies([{'name':'JSESSIONID', 'value':client.session_provider.runtime_cookie,
                         'url':ORIGIN+'/', 'secure':True, 'httpOnly':True, 'sameSite':'Lax'}])
        self.page = ctx.new_page()
        self.page.set_default_timeout(20000)
        self.page.goto(ORIGIN+'/#/499598/trade0/deal/deal_add+x', wait_until='domcontentloaded')
        self.page.locator('input[ng-model="d.room_name"]').first.wait_for(state='visible')
        self.lock_recovery = SmartupLockRecovery(self.page, lock_root=self.page.locator('body'),
            expected_page=lambda: self.page.locator('input[ng-model="d.room_name"]').first.count() == 1,
            recordings_disabled=True)
        self.lock_recovery.ensure_unlocked(client)
        ui_date = str(self._scope('d.deal_date'))
        model_date = datetime.strptime(p['deal_date'], '%d.%m.%Y %H:%M:%S')
        browser_date = datetime.strptime(ui_date, '%d.%m.%Y %H:%M:%S')
        if model_date.date() != browser_date.date() or abs((browser_date-model_date).total_seconds()) > 300:
            raise ValidationIssue('finalizer_guard_mismatch')
        # Separate model reads create separate seconds; freeze the browser's creation time
        # before reserving the write, while preserving the same business date.
        p['deal_date'] = ui_date
        self._select('d.room_name', mapping.smartup_workplace_name, p['room_id'], 'room_id')
        self._select('d.user_name', mapping.smartup_representative_name, p['user_id'], 'user_id')
        customer = client.search_customer(p['person_id'], p['room_id'])
        if customer['count'] != 1:
            raise ValidationIssue('finalizer_guard_mismatch')
        self._select('d.person_name', customer['rows'][0]['name'], p['person_id'], 'person_id')
        self._next_step()
        self.page.locator('input[ng-model="d.fast_product"]').wait_for(state='visible')
        used = set()
        for line in prepared['report']['lines']:
            for i in line['payload_indices']:
                pid = p['product_ids'][i]
                if pid in used:
                    continue  # Multiple source items can reference the same aggregated SKU.
                used.add(pid)
                quick = self.page.locator('input[ng-model="d.fast_product"]')
                with self.page.expect_response(lambda r: '/b/deal/deal_add+x&products' in r.url) as response:
                    quick.fill(line['code'])
                response.value.body()
                self._settle()
                suggestions = self.page.locator('[ng-repeat="row in _$input.table"]:visible')
                suggestions.first.wait_for(state='visible')
                variants = suggestions.evaluate_all("""es=>es.map(e=>{
                    const r=angular.element(e).scope().row;
                    return {product_id:r.product_id,warehouse_id:r.warehouse_id,
                        price_type_id:r.price_type_id,currency_id:r.currency_id,
                        card_id:r.card_id,exp_date_id:r.exp_date_id,price:r.price};
                })""")
                suggestions.nth(product_variant_index(variants, p, i)).click()
                row = self.page.locator('[ng-repeat="product in d.pageItems"]').filter(has_text=line['code']).first
                row.wait_for(state='visible')
                actual_id = row.evaluate('e=>angular.element(e).scope().product.product_id')
                if str(actual_id) != str(pid):
                    raise ValidationIssue('finalizer_guard_mismatch')
                field = row.locator('input[ng-model="product.count"]')
                field.fill(p['quants'][i]); field.press('Tab')
                if number(p['margins'][i]):
                    button = row.locator('[ng-click="changeMarginType(product)"]')
                    if not button.is_enabled():
                        raise ValidationIssue('discount_not_allowed')
                    if row.evaluate('e=>angular.element(e).scope().product.margin_kind') != 'A':
                        button.click()
                    field = row.locator('input[ng-model="product.margin_money"]')
                    if not field.is_editable():
                        raise ValidationIssue('discount_not_allowed')
                    field.fill(p['margins'][i]); field.press('Tab')
        for _ in range(7):
            self._settle()
            if self.page.locator('[ng-click="finish()"]').is_visible():
                break
            payment = self.page.locator('[ng-model="d.payment.payment_type_id"] .ui-select-toggle')
            if int(self._scope('s.cur_index()')) == 2:
                payment.wait_for(state='visible')
                payment.click()
                self.page.get_by_text(mapping.payment_type_name, exact=True).last.click()
                if str(self._scope('d.payment.payment_type_id')) != str(p['payment']['payment_type_id']):
                    raise ValidationIssue('finalizer_guard_mismatch', {'guard_fields':['payment_type_id']})
            expeditor = self.page.locator('[ng-model="d.expeditor_id"] .ui-select-toggle')
            if expeditor.is_visible():
                expeditor.click()
                self.page.get_by_text(mapping.expeditor_name, exact=True).last.click()
                self.page.locator('textarea[ng-model="d.note"]').fill(p['note'])
            self._next_step()
        self.page.locator('[ng-click="finish()"]').wait_for(state='visible')
        self._settle()
        prepared['expected_ui'] = expected_state(p, prepared['report'])
        self.preflight(prepared, client=client)

    def read_state(self):
        p = self.prepared['payload']
        ui = self._scope('''({person_id:d.person_id,room_id:d.room_id,user_id:d.user_id,state:d.current_state,
            allowed_room_ids:d.room_ids,total:d.payment.total_amount,payment_type_id:d.payment.payment_type_id,
            expeditor_id:d.expeditor_id,note:d.note,deal_id:d.deal_id||null,
            lines:d.finalData.map(p=>({product_id:p.product_id,code:p.code,quantity:p.count,price:p.price,
              margin_kind:p.margin_kind,margin:p.margin_kind==='A'?(p.margin_money||0):(p.margin||0),
              margin_enabled:p.margin_enabled,final_amount:p.payment_amount,catalog_amount:p.amount,
              warehouse_id:p.warehouse_id,price_type_id:p.price_type_id})),
            no_promotions:!d.actions.length&&!d.overloads.length&&!d.services.length})''')
        identity = self.page.evaluate('''async()=>{const r=await fetch('/b/anor/m$session',
            {method:'POST',headers:{'X-Requested-With':'XMLHttpRequest'}});
            if(!r.ok)throw new Error('identity');const x=await r.json();return {user_id:String(x.user.user_id)};}''')
        identity.update(filial_id=self.page.url.split('/trade0/')[0].split('/')[-1],
                        project_code='trade0', allowed_room_ids=ui['allowed_room_ids'])
        ui['automation_identity'] = identity
        if (ui['deal_id'] or not ui['no_promotions'] or ui['note'] != p['note'] or
            str(ui['expeditor_id']) != str(p['expeditor_id']) or
            str(ui['payment_type_id']) != str(p['payment']['payment_type_id'])):
            raise ValidationIssue('finalizer_guard_mismatch')
        actual_context = Counter((str(r['product_id']), str(r['warehouse_id']), str(r['price_type_id'])) for r in ui['lines'])
        wanted = Counter(zip(map(str,p['product_ids']),map(str,p['warehouses']),map(str,p['price_types'])))
        if actual_context != wanted:
            raise ValidationIssue('finalizer_guard_mismatch')
        ui.update({k:str(ui[k]) for k in ('person_id','room_id','user_id','state')})
        ui.update(sku_count=len(set(str(r['product_id']) for r in ui['lines'])),
                  quantities=quantities([r['product_id'] for r in ui['lines']],[r['quantity'] for r in ui['lines']]),
                  total=money(ui['total']),discount=money(sum((number(r['catalog_amount'])-number(r['final_amount']) for r in ui['lines']),Decimal(0))))
        return ui

    def finish_once(self):
        if self.read_only:
            raise ValidationIssue("pilot_write_disabled")
        fresh_pilot_guard(self.sync, self.prepared['payload'])
        if self.finish_clicked:
            raise UnknownWriteResult()
        self.finish_clicked = True
        self.page.locator('[ng-click="finish()"]').click()
        self.page.locator('#biruniConfirm').wait_for(state='visible')
        return None

    def confirmation_visible(self):
        return self.page.locator('#biruniConfirm').is_visible()

    def is_expected_confirmation(self):
        modal = self.page.locator('#biruniConfirm')
        return (modal.locator('[ng-bind-html="a.bConfirm.message"]').inner_text().strip() == 'Завершить?'
                and modal.locator('[ng-click="a.bConfirm.yes()"]').inner_text().strip() == 'Да')

    def confirm_once(self):
        if self.confirm_clicked or not self.is_expected_confirmation():
            raise UnknownWriteResult()
        self.preflight(self.prepared, client=self.client)
        fresh_pilot_guard(self.sync, self.prepared['payload'])
        self.confirm_clicked = True
        self.save_budget = 1
        with self.page.expect_response(lambda r: urlsplit(r.url).path == SAVE_PATH, timeout=45000) as response:
            self.page.locator('#biruniConfirm [ng-click="a.bConfirm.yes()"]').click()
        response = response.value
        if response.status != 200:
            raise UnknownWriteResult()
        self.result = response.json()
        return self.result


class ThreadedPlaywrightFinalizer:
    """Keep the browser loop off the worker's transactional Django thread."""
    def __init__(self):
        self.pool = ThreadPoolExecutor(max_workers=1)
        self.adapter = PlaywrightFinalizer()

    def prepare(self, **kwargs):
        return self.pool.submit(self.adapter.prepare, **kwargs).result()

    def preflight(self, *args, **kwargs):
        return self.pool.submit(self.adapter.preflight, *args, **kwargs).result()

    def finalize(self, **kwargs):
        return self.pool.submit(self.adapter.finalize, **kwargs).result()

    def close(self):
        try:
            self.pool.submit(self.adapter.close).result()
        finally:
            self.pool.shutdown(wait=True)

    @property
    def finish_clicked(self):
        return self.adapter.finish_clicked

    @property
    def confirm_clicked(self):
        return self.adapter.confirm_clicked

    @property
    def save_attempted(self):
        return self.adapter.save_attempted

    @property
    def save_forwarded(self):
        return self.adapter.save_forwarded
