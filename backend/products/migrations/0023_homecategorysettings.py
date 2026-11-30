from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("products", "0022_dual_currency_reference_prices")]
    operations = [migrations.CreateModel(
        name="HomeCategorySettings",
        fields=[
            ("id", models.PositiveSmallIntegerField(default=1, editable=False, primary_key=True, serialize=False)),
            ("enabled", models.BooleanField(default=True, verbose_name="Bosh sahifada kategoriyalarni ko‘rsatish")),
        ],
        options={"constraints": [models.CheckConstraint(condition=models.Q(id=1), name="home_category_settings_singleton")]},
    )]
