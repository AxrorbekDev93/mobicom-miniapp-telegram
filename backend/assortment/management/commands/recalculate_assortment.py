from django.core.management.base import BaseCommand

from products.models import Product
from assortment.models import ProductAssortmentProfile
from assortment.services.scoring import recalculate_profile


class Command(BaseCommand):
    help = "Create/recalculate assortment profiles for products"

    def add_arguments(self, parser):
        parser.add_argument("--limit", type=int, default=0)

    def handle(self, *args, **options):
        limit = options.get("limit") or 0

        qs = Product.objects.all().order_by("id")
        if limit:
            qs = qs[:limit]

        created_count = 0
        updated_count = 0

        for product in qs:
            profile, created = ProductAssortmentProfile.objects.get_or_create(product=product)
            recalculate_profile(profile)

            if created:
                created_count += 1
            else:
                updated_count += 1

        self.stdout.write(self.style.SUCCESS(
            f"Done. Created: {created_count}, Updated: {updated_count}"
        ))
