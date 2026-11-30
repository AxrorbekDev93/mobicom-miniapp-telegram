from django.core.management.base import BaseCommand
from assortment.models import CategoryAssortmentSettings
from assortment.services.segments import build_category_segment_stats


class Command(BaseCommand):
    help = "Show segment insights"

    def handle(self, *args, **kwargs):
        qs = CategoryAssortmentSettings.objects.filter(is_active=True)

        for cat in qs:
            self.stdout.write(f"\nCategory: {cat.category_name}")

            stats = build_category_segment_stats(cat)

            for row in stats:
                seg = row["segment"]
                self.stdout.write(
                    f"{seg} | SKU: {row['sku_count']} | Units: {row['units']} | Share: {row['share_percent']}%"
                )
