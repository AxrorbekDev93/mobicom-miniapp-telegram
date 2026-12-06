from django.core.management.base import BaseCommand
from imports.services.price_excel_importer import import_prices_from_excel


class Command(BaseCommand):
    help = "Import product prices from Excel file"

    def add_arguments(self, parser):
        parser.add_argument("file_path", type=str)

    def handle(self, *args, **options):
        file_path = options["file_path"]
        result = import_prices_from_excel(file_path)
        self.stdout.write(self.style.SUCCESS(str(result)))
