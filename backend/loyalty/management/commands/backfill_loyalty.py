from django.core.management.base import BaseCommand
from django.apps import apps
from django.db import connection, transaction
from importlib import import_module


class Command(BaseCommand):
    help = 'Create missing loyalty accounts without changing existing balances.'

    @transaction.atomic
    def handle(self, **options):
        Account = apps.get_model('loyalty', 'LoyaltyAccount')
        before = Account.objects.count()
        import_module('loyalty.migrations.0002_backfill_accounts').backfill(apps, type('Schema', (), {'connection': connection})())
        self.stdout.write(f'Accounts: {before} -> {Account.objects.count()}')
