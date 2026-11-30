from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from stores.models import Store
from stores.stock_sources import STOCK_SOURCES

DISTRIBUTION_SOURCES = {code: STOCK_SOURCES[code] for code in ("10", "23", "24")}

class Command(BaseCommand):
    help = 'Validate distribution stock aliases; create missing selling stores only with --apply.'
    def add_arguments(self, parser):
        parser.add_argument('--apply', action='store_true')
    @transaction.atomic
    def handle(self, *args, **options):
        targets = {s.store_code: s for s in Store.objects.filter(store_code__in=set(DISTRIBUTION_SOURCES.values()), is_active=True)}
        if set(targets) != set(DISTRIBUTION_SOURCES.values()):
            raise CommandError('Active stock source stores 44 and 55 must exist.')
        for code, target in DISTRIBUTION_SOURCES.items():
            existing = Store.objects.filter(store_code=code).first()
            if existing and (existing.store_name != 'Distribyutsa' or not existing.is_active):
                raise CommandError(f'Store {code} already exists with different metadata; reconcile manually. No overwrite.')
        for code, target in DISTRIBUTION_SOURCES.items():
            if options['apply']:
                Store.objects.get_or_create(store_code=code, defaults={'store_name':'Distribyutsa', 'region':targets[target].region, 'is_active':True})
            self.stdout.write(f'{code} Distribyutsa -> stock {target}; ' + ('ready' if options['apply'] else 'DRY RUN'))
        self.stdout.write('Customer region/price settings unchanged. Configure each selling store Telegram group in admin.')
