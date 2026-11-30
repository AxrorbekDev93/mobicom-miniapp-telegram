from django.core.management.base import BaseCommand

from debts.services.reminders import send_pending_debt_reminders


class Command(BaseCommand):
    help = "Send 5-hour debt confirmation reminders"

    def add_arguments(self, parser):
        parser.add_argument(
            "--hours",
            type=int,
            default=5,
            help="Reminder threshold in hours",
        )

    def handle(self, *args, **options):
        hours = options["hours"]
        result = send_pending_debt_reminders(hours=hours)
        self.stdout.write(
            self.style.SUCCESS(
                f"Reminder done. sent={result['sent']} failed={result['failed']} skipped={result['skipped']}"
            )
        )
