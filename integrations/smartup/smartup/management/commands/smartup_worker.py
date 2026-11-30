from django.core.management.base import BaseCommand, CommandError
from django.db import DatabaseError
from smartup.config import ConfigurationError
from smartup.worker import run_once


class Command(BaseCommand):
    help = "Smartup navbatini tekshirish. Real yozish so‘rovi yuborilmaydi."
    requires_system_checks = []

    def add_arguments(self, parser):
        parser.add_argument("--limit", type=int, default=100, help="Bir ishga tushishda urinishlar chegarasi.")
        parser.add_argument("--lease-seconds", type=int, default=180, help="Bandlik muddati, soniyada.")

    def handle(self, *args, **options):
        if options["limit"] < 1 or options["lease_seconds"] < 1:
            raise CommandError("Chegara va bandlik muddati musbat bo‘lishi kerak.")
        count = 0
        try:
            for _ in range(options["limit"]):
                if not run_once(lease_seconds=options["lease_seconds"]):
                    break
                count += 1
        except ConfigurationError as exc:
            raise CommandError(str(exc)) from None
        except DatabaseError:
            raise CommandError("Navbat bazasi vaqtincha mavjud emas yoki band. Keyinroq qayta ishga tushiring.") from None
        self.stdout.write(f"Bajarilgan urinishlar: {count}. Real Smartup yozish so‘rovi yuborilmadi.")
