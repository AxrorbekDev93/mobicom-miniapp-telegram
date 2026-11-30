from django.core.management.base import BaseCommand, CommandError
from smartup.corrections import consume_correction_once


class Command(BaseCommand):
    help = 'Connector 1: persistent cashback correction consumer (local DB only).'

    def add_arguments(self, parser):
        parser.add_argument('--limit', type=int, default=100)

    def handle(self, *args, **options):
        if options['limit'] < 1:
            raise CommandError('Limit must be positive')
        count = 0
        for _ in range(options['limit']):
            if not consume_correction_once():
                break
            count += 1
        from smartup.archive_worker import dispatch_notifications
        from smartup.monitoring import dispatch_sender_notifications
        dispatch_notifications(options['limit'])
        dispatch_sender_notifications(options['limit'])
        self.stdout.write(f'Corrections attempted: {count}')
