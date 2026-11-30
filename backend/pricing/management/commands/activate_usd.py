"""Explicit, transactional USD cutover; dry-run unless --apply is supplied."""
import hashlib
import json
from datetime import date
from decimal import Decimal, ROUND_HALF_UP
from django.core.management.base import BaseCommand, CommandError
from django.core.exceptions import ValidationError
from django.db.models import Sum
from django.db import transaction, connection
from django.utils import timezone
from core.currency import decimal, money


def digest(rows):
    return hashlib.sha256(json.dumps(list(rows.iterator() if hasattr(rows, 'iterator') else rows), sort_keys=True, default=str).encode()).hexdigest()


class Command(BaseCommand):
    help = 'Tasdiqlangan Smartup kursida USD ga o‘tish. --apply bo‘lmasa faqat hisoblash.'

    def add_arguments(self, parser):
        parser.add_argument('--rate', required=True, help='Eski so‘m tarixini ko‘rsatish va eski limitlar uchun tasdiqlangan tarixiy kurs; yangi USD narxiga tatbiq qilinmaydi')
        parser.add_argument('--rate-date', required=True, help='YYYY-MM-DD')
        parser.add_argument('--apply', action='store_true')
        parser.add_argument('--cashback-rates',help='Har cashback operatsiyasiga foydalanuvchi bergan tarixiy kurslar JSON fayli')
        parser.add_argument('--cashback-mode',choices=['per_entry','single_rate'],default='per_entry',help='Asosiy rejim: har operatsiyaga alohida kurs. single_rate — eski rejim, faqat alohida tanlansa.')

    @transaction.atomic
    def handle(self, *args, **options):
        from pricing.models import CurrencyConfiguration
        from products.models import Product
        from orders.models import Order
        from customers.models import Customer
        from loyalty.models import LoyaltyAccount, LoyaltyLedger, LoyaltySettings, WalletCurrencyConversion, LedgerCurrencyConversion
        from loyalty.currency_conversion import read_plan, prepare_plan
        from sales.models import PersonalSale, GlobalSale, OutletSale, PromoCode
        from assortment.models import PriceSegment, ProductAssortmentProfile
        try:
            rate = decimal(options['rate'])
            rate_date = date.fromisoformat(options['rate_date'])
        except (ValueError, TypeError, ValidationError) as error:
            raise CommandError('Smartup kursi va sanasini tekshiring.') from error
        if rate <= 0 or rate != rate.quantize(Decimal('.000001')):
            raise CommandError('Kurs musbat, ko‘pi bilan 6 kasr xonali bo‘lsin.')
        if rate_date > timezone.localdate():
            raise CommandError('Kurs sanasi kelajakda bo‘lishi mumkin emas.')
        cashback_data = cashback_hash = None
        if options.get('cashback_mode','per_entry') == 'per_entry' and not options.get('cashback_rates'):
            raise CommandError('Har operatsiyaga tarixiy cashback kurslari fayli kerak: --cashback-rates.')
        if options.get('cashback_rates'):
            try:cashback_data,cashback_hash=read_plan(options['cashback_rates'])
            except (ValueError,KeyError,TypeError,ValidationError) as error:
                raise CommandError('Cashback kurslari faylini tekshiring: '+str(error)) from error
        # Call this command during deployment with web/financial workers stopped.
        # PostgreSQL locks additionally serialize the financial transition.
        cfg = CurrencyConfiguration.objects.select_for_update().get(pk=1)
        if options['apply'] and connection.vendor == 'postgresql':
            with connection.cursor() as cursor:
                cursor.execute("SET LOCAL lock_timeout='10s'")
                tables = [Customer._meta.db_table, LoyaltyAccount._meta.db_table,
                          LoyaltyLedger._meta.db_table, Order._meta.db_table, Product._meta.db_table]
                cursor.execute('LOCK TABLE ' + ', '.join(connection.ops.quote_name(v) for v in tables) + ' IN EXCLUSIVE MODE')
        if cfg.activated_at:
            if cfg.base_currency != 'USD' or cfg.legacy_usd_uzs_rate != rate:
                raise CommandError('Oldingi konvertatsiya kursi o‘zgartirilmaydi.')
            if cfg.migration_audit.get('cashback_rates_sha256') != cashback_hash:
                raise CommandError('Oldingi cashback konvertatsiyasi qayta bajarilmaydi.')
            self.stdout.write(json.dumps({'status': 'already_usd', 'writes': False}))
            return
        if cfg.base_currency != 'UZS':
            raise CommandError('Boshlang‘ich valyuta UZS bo‘lishi kerak.')
        wallets = list(LoyaltyAccount.objects.order_by('pk').values('pk','currency','balance'))
        if any(row['currency'] != 'UZS' for row in wallets):
            raise CommandError('Aralash valyutadagi wallet mavjud: qo‘lda tekshirish kerak.')
        if LoyaltyLedger.objects.exclude(currency='UZS').exists():
            raise CommandError('Ledger boshlang‘ich valyutasi UZS bo‘lishi kerak.')
        balances = dict(LoyaltyLedger.objects.values('account_id').annotate(total=Sum('amount')).values_list('account_id','total'))
        for row in wallets:
            total = balances.get(row['pk'],Decimal(0))
            if total != row['balance']:
                raise CommandError(f"Wallet {row['pk']}: balans va ledger yig‘indisi farq qiladi.")
        cashback_plan = None
        if cashback_data:
            try:cashback_plan=prepare_plan(cashback_data,wallets)
            except (ValueError,KeyError,TypeError,ValidationError) as error:
                raise CommandError('Cashback kurslarini moslash xatosi: '+str(error)) from error
        orders = Order.objects.order_by('pk').values('pk','order_number','currency','status','total_amount','discount_breakdown')
        ledger = LoyaltyLedger.objects.order_by('pk').values('pk','account_id','currency','amount','balance_before','balance_after','reference')
        audit = {'rate_source': 'Smartup', 'rate': str(rate), 'rate_date': str(rate_date),
                 'at': timezone.now().isoformat(), 'orders_hash': digest(orders), 'ledger_hash': digest(ledger),
                 'wallets': [{**row,'after_usd':cashback_plan['totals'][row['pk']] if cashback_plan else money(row['balance']/rate)} for row in wallets],
                 'products': [], 'sales': [], 'promocodes': [], 'limits': [], 'segments': [], 'assortment_amounts': []}
        if cashback_plan:
            audit.update(cashback_method='per_entry',cashback_rates_sha256=cashback_hash,
                         cashback_rounding='each operation ROUND_HALF_UP to 0.01 USD',
                         cashback_rates=cashback_data,cashback_excluded=cashback_plan['excluded'])
        def price(value):
            return (decimal(value)/rate).quantize(Decimal('.000001'),rounding=ROUND_HALF_UP)

        for product in Product.objects.filter(currency='UZS').order_by('pk'):
            fields = ['price_tashkent','price_navoiy','price_viloyat','outlet_old_price','outlet_new_price','outlet_percent']
            audit['products'].append({'pk':product.pk,'sap_id':product.sap_id,
                                      'action':'await_verified_usd_import',
                                      'original':{f:str(getattr(product,f)) for f in fields}})
            # Billing prices must come from the USD source, not an approximate
            # conversion of the former price list. Catalog filtering hides UZS
            # prices until a validated USD import replaces them.
        for model in [PersonalSale,GlobalSale,OutletSale]:
            for sale in model.objects.filter(currency='UZS').order_by('pk'):
                audit['sales'].append({'model':model._meta.label,'pk':sale.pk,'old_price':str(sale.old_price),'new_price':str(sale.new_price)})
                # Product-specific sale prices likewise require an explicit USD
                # import. Canonical pricing excludes mismatched sale currencies.
        for promo in PromoCode.objects.filter(currency='UZS').order_by('pk'):
            audit['promocodes'].append({'pk':promo.pk,'type':promo.discount_type,'value':str(promo.value),
                                       'minimum':str(promo.minimum_order_amount),'cap':str(promo.maximum_discount_amount)})
            if options['apply']:
                if promo.discount_type == 'fixed':promo.value=money(promo.value/rate)
                if promo.minimum_order_amount is not None:promo.minimum_order_amount=money(promo.minimum_order_amount/rate)
                if promo.maximum_discount_amount is not None:promo.maximum_discount_amount=money(promo.maximum_discount_amount/rate)
                promo.currency='USD';promo.save(update_fields=['value','minimum_order_amount','maximum_discount_amount','currency'])
        for limits in LoyaltySettings.objects.all():
            audit['limits'].append({'pk':limits.pk,'redemption_limit_uzs':str(limits.redemption_limit)})
            if options['apply']:
                limits.redemption_limit=money(limits.redemption_limit/rate)
                limits.save(update_fields=['redemption_limit'])
        for segment in PriceSegment.objects.all():
            audit['segments'].append({'pk':segment.pk,'min_price':str(segment.min_price),'max_price':str(segment.max_price)})
            if options['apply']:
                segment.min_price=price(segment.min_price)
                if segment.max_price is not None:segment.max_price=price(segment.max_price)
                segment.save(update_fields=['min_price','max_price'])
        for profile in ProductAssortmentProfile.objects.all():
            audit['assortment_amounts'].append({'pk':profile.pk,'monthly_sales_amount':str(profile.monthly_sales_amount)})
            if options['apply']:
                profile.monthly_sales_amount=money(profile.monthly_sales_amount/rate)
                profile.save(update_fields=['monthly_sales_amount'])
        if options['apply']:
            for row in audit['wallets']:
                WalletCurrencyConversion.objects.create(account_id=row['pk'],before_uzs=row['balance'],after_usd=row['after_usd'],
                    usd_uzs_rate=None if cashback_plan else rate,method='per_entry' if cashback_plan else 'single_rate')
                LoyaltyAccount.objects.filter(pk=row['pk']).update(balance=row['after_usd'],currency='USD')
            if cashback_plan:
                LedgerCurrencyConversion.objects.bulk_create([LedgerCurrencyConversion(**row) for row in cashback_plan['projections']])
            # The immutable ledger and original order values must remain byte-equivalent.
            if digest(orders) != audit['orders_hash'] or digest(ledger) != audit['ledger_hash']:
                raise CommandError('Tarix o‘zgardi: tranzaksiya bekor qilindi.')
            cfg.base_currency='USD';cfg.legacy_usd_uzs_rate=rate;cfg.display_usd_uzs_rate=rate
            cfg.rate_date=rate_date;cfg.activated_at=timezone.now()
            cfg.migration_audit=json.loads(json.dumps(audit,default=str))
            cfg.save()
        self.stdout.write(json.dumps({'status':'applied' if options['apply'] else 'dry_run','writes':options['apply'],
                                      'wallets':len(wallets),'positive_wallets':sum(row['balance']>0 for row in wallets),
                                      'before_uzs':str(sum((row['balance'] for row in wallets),Decimal(0))),
                                      'after_usd':str(sum((row['after_usd'] for row in audit['wallets']),Decimal(0))),
                                      'cashback_method':'per_entry' if cashback_plan else 'single_rate',
                                      'cashback_rated_entries':len(cashback_plan['projections']) if cashback_plan else 0,
                                      'rate':str(rate),'orders_preserved':Order.objects.count()},ensure_ascii=False))
