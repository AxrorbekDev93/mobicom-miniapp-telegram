import csv
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from customers.models import Customer
from customers.first_purchases import initialize_progress

class Command(BaseCommand):
    help = 'Initialize progress from CSV: sap_id,used_count. Atomic; use --apply after dry-run.'
    def add_arguments(self, parser):
        parser.add_argument('csv_file')
        parser.add_argument('--apply',action='store_true')
    def handle(self, *args, **options):
        try:
            with open(options['csv_file'],encoding='utf-8-sig',newline='') as stream:
                reader=csv.DictReader(stream)
                if reader.fieldnames != ['sap_id','used_count']:
                    raise CommandError('Required CSV columns: sap_id,used_count')
                rows=list(reader)
        except (OSError,UnicodeError,csv.Error) as exc:
            raise CommandError(str(exc)) from exc
        errors,valid,seen=[],[],set()
        for index,row in enumerate(rows,2):
            sap=(row.get('sap_id') or '').strip()
            value=(row.get('used_count') or '').strip()
            if None in row or not sap or sap in seen or value not in ('0','1','2','3'):
                errors.append(f'Row {index}: invalid/duplicate sap_id or used_count');continue
            seen.add(sap)
            customer=Customer.objects.filter(sap_id=sap).first()
            if not customer:
                errors.append(f'Row {index}: unknown customer');continue
            valid.append((index,customer,int(value)))
        if errors:raise CommandError('\n'.join(errors))
        with transaction.atomic():
            for index,customer,used in sorted(valid,key=lambda row:row[1].pk):
                try:initialize_progress(customer,used)
                except ValueError as exc:raise CommandError(f'Row {index}: {exc}') from exc
            if not options['apply']:transaction.set_rollback(True)
        self.stdout.write(f'{len(valid)} customers: '+('APPLIED' if options['apply'] else 'DRY RUN, no changes'))
