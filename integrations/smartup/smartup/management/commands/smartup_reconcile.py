from django.core.management.base import BaseCommand, CommandError
from smartup.client import SmartupArchiveClient
from smartup.archive_worker import run_archive_once, dispatch_notifications


class Command(BaseCommand):
    help = "3 soatlik Smartup archive/detail tekshiruvi; faqat READ."
    requires_system_checks = []

    def add_arguments(self, parser):
        parser.add_argument("--limit", type=int, default=100)

    def handle(self, *args, **options):
        if options['limit'] < 1:
            raise CommandError("Chegara musbat bo‘lishi kerak.")
        from smartup.sent_contract import seed_confirmed
        seed_confirmed(options["limit"])
        client, count = SmartupArchiveClient(), 0
        from smartup.order_routing import retry_order_routes
        from smartup.deletion_watch import watch_deleted_orders
        retried = retry_order_routes(min(options['limit'], 25))
        watched = watch_deleted_orders(client, limit=min(options['limit'], 25))
        for _ in range(options['limit']):
            if not run_archive_once(client):
                break
            count += 1
        dispatch_notifications(options["limit"])
        self.stdout.write(f"Tekshirilgan sync: {count}. Tracked deletion checks: {watched}. Telegram retries: {retried}.")
