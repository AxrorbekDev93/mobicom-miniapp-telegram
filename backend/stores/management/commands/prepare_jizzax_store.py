from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from stores.models import Store

class Command(BaseCommand):
    help = 'Validate 26 Jizzax / 61 Orikzor stock source; create Jizzax only with --apply.'
    def add_arguments(self, parser):
        parser.add_argument('--apply', action='store_true')
    @transaction.atomic
    def handle(self, *args, **options):
        for code in ('44', '61'):
            if not Store.objects.filter(store_code=code, is_active=True).exists():
                raise CommandError(f'Active store {code} must exist.')
        existing = Store.objects.filter(store_code='26').first()
        if existing and (existing.store_name != 'Jizzax' or not existing.is_active):
            raise CommandError('Store 26 has different metadata. No overwrite.')
        if options['apply']:
            Store.objects.get_or_create(store_code='26', defaults={
                'store_name': 'Jizzax', 'region': Store.REGION_VILOYAT, 'is_active': True})
        self.stdout.write('26 Jizzax / 61 Orikzor -> stock 44. ' + ('Ready.' if options['apply'] else 'DRY RUN.'))
        self.stdout.write('Customer price regions unchanged. Configure store 26 Telegram group in admin.')
