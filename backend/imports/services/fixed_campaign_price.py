"""Validate the supplied 11.11 workbook without changing it or guessing columns."""
from decimal import Decimal, ROUND_HALF_UP, InvalidOperation
from hashlib import sha256
from pathlib import Path
import json

from openpyxl import load_workbook

HEADERS = (None, 'id', 'Nomi', 'Aksiya Narx 11,11', 'aksiyasiz narx (08.11.23)',
           "So'mdagi chegirma %", 'Aksiya narx $', 'Aksiyasiz narx $', 'Chegirma % $')


def read_fixed_campaign_prices(path):
    path = Path(path)
    workbook = load_workbook(path, read_only=True, data_only=False)
    try:
        if workbook.sheetnames != ['ASOSIY']:
            raise ValueError('ASOSIY varag‘i kutilgan.')
        sheet = workbook['ASOSIY']
        if tuple(cell.value for cell in next(sheet.iter_rows())) != HEADERS:
            raise ValueError('Narx fayli ustunlari mos emas.')
        result = []
        seen = set()
        for number, cells in enumerate(sheet.iter_rows(min_row=2), 2):
            row = [cell.value for cell in cells]
            if all(value is None for value in row):
                continue
            if any(cell.data_type in ('f', 'e') for cell in cells):
                raise ValueError(f'{number}-qator: formula yoki Excel xatosi mavjud.')
            code = str(row[1] or '').strip()
            if not code or code in seen or not isinstance(row[2], str) or not row[2].strip():
                raise ValueError(f'{number}-qator: kod/nom bo‘sh yoki kod takrorlangan.')
            seen.add(code)
            values = {}
            for field, index in [('sale_uzs', 3), ('regular_uzs', 4), ('sale_usd', 6), ('regular_usd', 7)]:
                raw = row[index]
                if isinstance(raw, bool) or not isinstance(raw, (int, float, Decimal)):
                    raise ValueError(f'{number}-qator: {field} son bo‘lishi kerak.')
                try:
                    value = Decimal(str(raw)).quantize(Decimal('0.000001'), rounding=ROUND_HALF_UP)
                except InvalidOperation:
                    raise ValueError(f'{number}-qator: {field} noto‘g‘ri.') from None
                if not value.is_finite() or not 0 < value < Decimal('1000000000000'):
                    raise ValueError(f'{number}-qator: {field} diapazoni noto‘g‘ri.')
                values[field] = value
            for unit, index in [('uzs', 5), ('usd', 8)]:
                old, new = values['regular_'+unit], values['sale_'+unit]
                if new > old:
                    raise ValueError(f'{number}-qator: aksiya narxi eski narxdan katta.')
                actual = (1 - new / old) * 100
                supplied = Decimal(str(row[index])) * 100
                if not supplied.is_finite() or abs(actual - supplied) > Decimal('0.02'):
                    raise ValueError(f'{number}-qator: {unit} chegirmasi narxga mos emas.')
            values['percent'] = (Decimal(str(row[8])) * 100).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
            result.append({'sap_id': code, 'name': row[2].strip(), 'source_row': number, **values})
        if not result:
            raise ValueError('Faylda narxlar yo‘q.')
        return {'source_filename': path.name, 'source_sha256': sha256(path.read_bytes()).hexdigest(), 'rows': result}
    finally:
        workbook.close()


def apply_fixed_campaign_prices(path, *, backup_directory=None, expected_count=None):
    """Upsert price authority and base quotes atomically, with a pre-change backup."""
    from django.core.serializers.json import DjangoJSONEncoder
    from django.db import transaction
    from django.utils import timezone
    from products.models import Product
    from products.fixed_price_models import FixedProductPrice
    from imports.models import ExcelImportLog
    from .currency_validation import lock_import_currency

    data = read_fixed_campaign_prices(path)
    rows = {row['sap_id']: row for row in data['rows']}
    if expected_count is not None and len(rows) != expected_count:
        raise ValueError('Mahsulotlar soni kutilganiga mos emas.')
    with transaction.atomic():
        if lock_import_currency() != 'USD':
            raise ValueError('Asosiy valyuta USD bo‘lishi kerak.')
        products = list(Product.objects.select_for_update().filter(sap_id__in=rows).order_by('pk'))
        unknown = set(rows) - {product.sap_id for product in products}
        if unknown:
            raise ValueError('Bazadan topilmadi: '+', '.join(sorted(unknown)))
        for product in products:
            if product.name.strip() != rows[product.sap_id]['name']:
                raise ValueError('Mahsulot nomi bazaga mos emas: '+product.sap_id)
        existing = {row.product_id: row for row in FixedProductPrice.objects.select_for_update().filter(
            product_id__in=[product.pk for product in products])}
        if backup_directory is not None:
            directory = Path(backup_directory)
            directory.mkdir(parents=True, exist_ok=True, mode=0o700)
            import os
            os.chmod(directory, 0o700)
            backup = {'source_sha256': data['source_sha256'],
                'products': list(Product.objects.filter(pk__in=[p.pk for p in products]).order_by('pk').values()),
                'fixed_prices': list(FixedProductPrice.objects.filter(product_id__in=existing).values())}
            with (directory/'prices-before.json').open('x', encoding='utf-8') as handle:
                os.chmod(handle.name, 0o600)
                json.dump(backup, handle, cls=DjangoJSONEncoder, ensure_ascii=False, indent=2)
            source = directory/data['source_filename']
            if not source.exists():
                source.write_bytes(Path(path).read_bytes())
                os.chmod(source, 0o600)
            elif sha256(source.read_bytes()).hexdigest() != data['source_sha256']:
                raise ValueError('Backup fayli asl manbaga mos emas.')
        now = timezone.now()
        created, changed = [], []
        fields = ['is_active', 'regular_usd', 'sale_usd', 'regular_uzs', 'sale_uzs',
                  'percent', 'source_filename', 'source_sha256', 'source_row', 'imported_at']
        for product in products:
            row = rows[product.sap_id]
            fixed = existing.get(product.pk) or FixedProductPrice(product=product)
            for field in ['regular_usd', 'sale_usd', 'regular_uzs', 'sale_uzs', 'percent', 'source_row']:
                setattr(fixed, field, row[field])
            fixed.is_active = True
            fixed.source_filename = data['source_filename']
            fixed.source_sha256 = data['source_sha256']
            fixed.imported_at = now
            (changed if fixed.pk else created).append(fixed)
            for region in ('tashkent', 'navoiy', 'viloyat'):
                setattr(product, 'price_'+region, row['regular_usd'])
                setattr(product, 'price_'+region+'_uzs', row['regular_uzs'])
            product.currency = 'USD'
            product.dual_prices_updated_at = now
            product.updated_at = now
        FixedProductPrice.objects.bulk_create(created, batch_size=500)
        if changed:
            FixedProductPrice.objects.bulk_update(changed, fields, batch_size=500)
        product_fields = ['currency', 'dual_prices_updated_at', 'updated_at']
        product_fields += ['price_'+region+suffix for region in ('tashkent', 'navoiy', 'viloyat') for suffix in ('', '_uzs')]
        Product.objects.bulk_update(products, product_fields, batch_size=500)
        log = ExcelImportLog.objects.create(import_type=ExcelImportLog.TYPE_PRICES,
            filename=data['source_filename'], status=ExcelImportLog.STATUS_SUCCESS,
            total_rows=len(products), updated_count=len(products),
            message=f'Himoyalangan Excel narxi. USD va UZS; barcha narx regionlari. SHA256: {data["source_sha256"]}')
        return {'ok': True, 'total_rows': len(products), 'protected_count': len(products),
            'created_overrides': len(created), 'updated_overrides': len(changed), 'log_id': log.pk,
            'source_sha256': data['source_sha256'], 'currency': 'USD', 'errors': []}
