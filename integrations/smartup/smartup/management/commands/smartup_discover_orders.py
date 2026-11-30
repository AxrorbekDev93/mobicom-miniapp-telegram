from django.core.management.base import BaseCommand, CommandError
from django.db import DatabaseError
from smartup.config import ConfigurationError
from smartup.discovery import discover_orders


class Command(BaseCommand):
    help = "Yangi buyurtmalarni mustaqil Smartup navbatiga qo‘shish."
    # Existing unrelated admin checks must not prevent a background command.
    requires_system_checks = []

    def add_arguments(self, parser):
        parser.add_argument("--limit", type=int, default=100, help="Bir ishga tushishda buyurtmalar chegarasi.")

    def handle(self, *args, **options):
        try:
            count = discover_orders(limit=options["limit"])
        except (ConfigurationError, ValueError) as exc:
            raise CommandError(str(exc)) from None
        except DatabaseError:
            raise CommandError("Bazadan o‘qish yoki navbatni saqlash amalga oshmadi. Keyinroq qayta ishga tushiring.") from None
        self.stdout.write(f"Yangi sinxronlash yozuvlari: {count}.")
