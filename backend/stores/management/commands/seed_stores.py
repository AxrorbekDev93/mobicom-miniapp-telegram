from django.core.management.base import BaseCommand
from stores.models import Store


STORES = [
    {"store_code": "11", "store_name": "Toshkent ombor", "region": "tashkent"},
    {"store_code": "31", "store_name": "Samarqand", "region": "viloyat"},
    {"store_code": "40", "store_name": "Qo'qon", "region": "viloyat"},
    {"store_code": "44", "store_name": "O'rikzor", "region": "tashkent"},
    {"store_code": "50", "store_name": "Namangan", "region": "viloyat"},
    {"store_code": "51", "store_name": "O'rikzor", "region": "tashkent"},
    {"store_code": "55", "store_name": "Izza", "region": "tashkent"},
    {"store_code": "60", "store_name": "Andijon", "region": "viloyat"},
    {"store_code": "61", "store_name": "O'rikzor", "region": "tashkent"},
    {"store_code": "70", "store_name": "Qarshi", "region": "viloyat"},
    {"store_code": "77", "store_name": "Termiz", "region": "viloyat"},
    {"store_code": "80", "store_name": "Buxoro", "region": "viloyat"},
    {"store_code": "85", "store_name": "Navoiy", "region": "navoiy"},
    {"store_code": "90", "store_name": "Urganch", "region": "viloyat"},
]


class Command(BaseCommand):
    help = "Seed real stores"

    def handle(self, *args, **options):
        created = 0
        updated = 0

        for item in STORES:
            obj, was_created = Store.objects.update_or_create(
                store_code=item["store_code"],
                defaults={
                    "store_name": item["store_name"],
                    "region": item["region"],
                    "is_active": True,
                }
            )
            if was_created:
                created += 1
            else:
                updated += 1

        self.stdout.write(self.style.SUCCESS(
            f"✅ Stores seeded. Created={created}, Updated={updated}"
        ))
