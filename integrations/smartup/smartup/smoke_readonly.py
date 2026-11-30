"""Run from the Terminal holding the session: python -m smartup.smoke_readonly.

No ORM, migrations, seed, worker, save or monitoring is invoked here.
"""
import json
import os
import sys

import requests

from .client import SmartupBiruniClient
from .errors import SessionExpired, SmartupUnavailable, AuthenticationResponseError, SessionConfigurationError, ProtocolError
from .protocol import ADD_FORM, ARCHIVE_FORM, rows
from .sanitize import sanitize

BASE = 'https://aksessuar.smartup.one'
ALLOWED = frozenset({
    '/b/deal/deal_add+x&model', '/b/deal/deal_add+x&table_room',
    '/b/deal/deal_add+x&table_user', '/b/deal/deal_add+x&table_person',
    '/b/deal/deal_add+x&next_step', '/b/deal/deal_product_list+x&price_types',
    '/b/deal/deal_product_list+x&get_products', '/b/deal/deal_his_list&model',
    '/b/deal/deal_his_list&table', '/b/deal/deal_view+x&model',
})


class ReadOnlyAuditTransport:
    def __init__(self):
        self.session = requests.Session()
        self.session.trust_env = False
        self.requests = []
        self.blocked = 0

    def post(self, url, **kwargs):
        if url not in {BASE + p for p in ALLOWED} or kwargs.get('allow_redirects') is not False:
            self.blocked += 1
            raise RuntimeError('Ruxsat etilmagan HTTP so‘rovi bloklandi.')
        # Record only method/path. Never headers, request body or response body.
        self.requests.append({'method': 'POST', 'path': url[len(BASE):]})
        return self.session.post(url, **kwargs)

    def close(self):
        self.session.close()


def exact_row(result, key, identifier, expected_name):
    matches = result['rows']
    return (result['count'] == 1 and len(matches) == 1
            and str(matches[0].get(key)) == identifier
            and matches[0].get('name') == expected_name)


def run_checks(client):
    result = {}
    def record(letter, name, ok, summary=None):
        result[letter] = {'tekshiruv': name, 'natija': 'PASS' if ok else 'FAIL'}
        if summary is not None:
            result[letter]['summary'] = sanitize(summary)
    def fail(letter, name):
        record(letter, name, False, 'Response yoki mapping kutilgan shaklga mos kelmadi.')

    try:
        metadata, model = client.get_add_model()
        record('A', 'Session', True, 'Smartup ishlayapti')
    except SessionConfigurationError:
        record('A', 'Session', False, 'Lokal session env formati yoki majburiy headerlar noto‘g‘ri.')
        return result
    except AuthenticationResponseError:
        record('A', 'Session', False, 'Autentifikatsiya yoki kutilmagan HTML/redirect javobi. Sessiya eskirgani isbotlanmagan; SAFE diagnostikani tekshiring.')
        return result
    except ProtocolError:
        record('A', 'Session', False, 'HTTP javobi kutilgan model protokoliga mos emas; SAFE diagnostikani tekshiring.')
        return result
    except SessionExpired:
        record('A', 'Session', False, 'Smartup sessiyasi tugagan')
        return result
    except Exception:
        record('A', 'Session', False, 'Smartupga ulanishda xato')
        return result
    record('B', 'Add model', metadata.get('form') == ADD_FORM
           and model.get('current_state') == 'N' and bool(model.get('states')))
    try:
        endpoint = client.resolve_save_action(metadata)
        record('C', 'Save action resolution', endpoint == '/b/deal/deal_add+x$save',
               {'resolved_endpoint': endpoint, 'chaqirildi': False})
    except Exception:
        fail('C', 'Save action resolution')

    lookups = [
        ('D', 'Workplace 44', lambda: client.search_workplace('1165'), 'room_id', '1165', "44 O'rikzor"),
        ('E', 'Representative', lambda: client.search_representative('74438', '1165'), 'user_id', '74438', '44 1-Продавец. Абубакир'),
        ('F', 'Customer lookup', lambda: client.search_customer('513957', '1165'), 'person_id', '513957', 'Bunyod Hamidullayev / Toshkent shahar'),
    ]
    for letter, title, callback, key, value, name in lookups:
        try:
            found = callback()
            record(letter, title, exact_row(found, key, value, name))
        except Exception:
            fail(letter, title)

    context_ok = (result['B']['natija'] == 'PASS'
                  and all(result[k]['natija'] == 'PASS' for k in ['D','E','F'])
                  and model.get('deal_date') and model.get('delivery_date'))
    if context_ok:
        try:
            context = client.get_next_step({
                'room_id':'1165', 'user_id':'74438', 'person_id':'513957',
                'deal_date':model['deal_date'], 'delivery_date':model['delivery_date'],
                'delivery_number':model.get('delivery_number'), 'product_ids':[], 'warehouse_ids':[],
            })
            record('G', 'Next step', True)
            expeditors = rows(context.get('expeditors'), ['id','expeditor_name'])
            record('H', 'Expeditor', any(str(x['id']) == '513877' and x['expeditor_name'] == 'Заказ из программы' for x in expeditors))
            payments = rows(context.get('payment_types'), ['id','name','currency_id'])
            record('I', 'Payment', any(str(x['id']) == '1' and x['name'] == 'Наличные деньги' for x in payments))
        except Exception:
            if 'G' not in result:
                fail('G', 'Next step')
        try:
            price_types = client.get_price_types(room_id='1165',person_id='513957',warehouse_id='1787')
            matches = [p for p in price_types if str(p['id']) == '21' and p['name'] == 'Оптовая (Ташкент)']
            record('J', 'Warehouse/price type', len(matches) == 1)
            if len(matches) == 1:
                products = client.get_products(
                    deal_id=None, room_id='1165',person_id='513957',warehouse_id='1787',price_type_id='21',
                    similar_product_id=None,inn_product_type_id=None,delivery_date=model['delivery_date'],
                    split_card='N',ignore_ids=[],ignore_balance='N')
                product = client.resolve_product_by_code(products, 'NB0961')
                record('K', 'Product exact lookup', True,
                       {k:product.get(k) for k in ['code','product_id','name','quant','price']})
        except Exception:
            if 'J' not in result:
                fail('J', 'Warehouse/price type')
            else:
                fail('K', 'Product exact lookup')

    try:
        archive_meta, _ = client.get_archive_model()
        view = client.resolver.resolve(archive_meta, 'view')
        record('L', 'Archive model', archive_meta.get('form') == ARCHIVE_FORM and view == '/deal/deal_view+x')
        if result['L']['natija'] == 'PASS':
            archive = client.find_archive_order_by_id('2416632')
            record('M', 'Archive exact ID lookup', True, {'count':0 if archive is None else 1})
            if archive is not None:
                detail = client.get_order_detail('2416632')
                data = detail['deal_data']
                products = detail['products']
                summary = {'deal_id':'2416632', 'customer': data.get('person_name', 'Detail deal_data ichida mavjud emas'),
                           'product_count':len(products)}
                if products:
                    summary['first_product'] = {k:products[0].get(k) for k in ['code','name','delivery_quant','sold_quant','return_quant']}
                record('N', 'Archive detail', True, summary)
            else:
                result['N'] = {'tekshiruv':'Archive detail','natija':'SKIP','summary':'Exact ID topilmadi.'}
    except Exception:
        for key, name in [('L','Archive model'),('M','Archive exact ID lookup'),('N','Archive detail')]:
            if key not in result:
                fail(key, name)
                break
    for key, name in [('G','Next step'),('H','Expeditor'),('I','Payment'),('J','Warehouse/price type'),
                      ('K','Product exact lookup'),('M','Archive exact ID lookup'),('N','Archive detail')]:
        if key not in result:
            result[key] = {'tekshiruv':name,'natija':'SKIP','summary':'Oldingi tekshiruv muvaffaqiyatli tugamadi.'}
    return dict(sorted(result.items()))


def main():
    # Require the actual process env; do not obtain secrets from old .env captures.
    missing = [k for k in ['SMARTUP_SESSION_COOKIE','SMARTUP_HEADER_USER_ID','SMARTUP_HEADER_FILIAL_ID'] if not os.environ.get(k)]
    if os.environ.get('SMARTUP_WRITE_ENABLED','').strip().lower() != 'false':
        print('TEST TO‘XTADI: process envda SMARTUP_WRITE_ENABLED=false talab qilinadi.')
        print('Smartupga yuborilgan write requestlar: 0')
        return 2
    if missing:
        print('TEST TO‘XTADI: kerakli env nomlari: ' + ', '.join(missing))
        print('Smartupga yuborilgan write requestlar: 0')
        return 2
    os.environ['DJANGO_SETTINGS_MODULE'] = 'core.settings'
    from django.conf import settings
    if settings.SMARTUP_WRITE_ENABLED:
        print('TEST TO‘XTADI: write himoyasi tekshiruvdan o‘tmadi.')
        return 2
    audit = ReadOnlyAuditTransport()
    diagnostics = []
    def collect(path, metadata):
        diagnostics.append({'endpoint': path, **metadata})
    try:
        results = run_checks(SmartupBiruniClient(transport=audit, diagnostic_sink=collect))
    finally:
        audit.close()
    print(json.dumps(results, ensure_ascii=False, indent=2))
    print('SAFE HTTP diagnostika (qiymatlar va body yo‘q):')
    print(json.dumps(diagnostics, ensure_ascii=False, indent=2))
    print('HTTP audit (faqat method/path):')
    print(json.dumps(audit.requests, ensure_ascii=False, indent=2))
    print('Smartupga yuborilgan write requestlar: 0')
    print('Bloklangan ruxsatsiz urinishlar: ' + str(audit.blocked))
    print('Real response fixture saqlanmadi; xato tafsilotlari yoki maxfiy qiymatlar chiqarilmadi.')
    return 0 if (not audit.blocked and all(results.get(k, {}).get('natija') == 'PASS' for k in 'ABCDEFGHIJKLM')
                 and results.get('N', {}).get('natija') in ['PASS', 'SKIP']) else 1


if __name__ == '__main__':
    sys.exit(main())
