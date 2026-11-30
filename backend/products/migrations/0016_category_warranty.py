from django.db import migrations, models
import django.db.models.deletion

class Migration(migrations.Migration):
    dependencies = [("products", "0015_hero_banner_destinations")]
    operations = [migrations.CreateModel(
        name="CategoryWarranty",
        fields=[
            ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
            ("period", models.CharField("Kafolat muddati", max_length=255, blank=True, default="")),
            ("return_condition", models.TextField("Qaytarish/kafolat sharti", blank=True, default="")),
            ("note", models.TextField("Qo‘shimcha izoh", blank=True, default="")),
            ("is_active", models.BooleanField("Faol", default=True)),
            ("updated_at", models.DateTimeField("Oxirgi o‘zgarish", auto_now=True)),
            ("category", models.ForeignKey(to="products.category", on_delete=django.db.models.deletion.PROTECT, related_name="warranty_rules", verbose_name="Mahsulot guruhi")),
        ],
        options={"verbose_name":"Kafolat muddati", "verbose_name_plural":"Kafolat muddati", "ordering":["category__name", "-id"], "constraints":[models.UniqueConstraint(fields=["category"], condition=models.Q(is_active=True), name="one_active_warranty_per_category")]},
    )]
