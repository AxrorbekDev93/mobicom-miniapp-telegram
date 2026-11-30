from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("products", "0001_initial"),
    ]

    operations = [
        migrations.CreateModel(
            name="HomeHeroBanner",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("title", models.CharField(blank=True, default="", max_length=255, verbose_name="Sarlavha")),
                ("subtitle", models.CharField(blank=True, default="", max_length=255, verbose_name="Qisqa matn")),
                ("image", models.ImageField(upload_to="hero/", verbose_name="Desktop rasm")),
                ("mobile_image", models.ImageField(blank=True, null=True, upload_to="hero/mobile/", verbose_name="Mobile rasm")),
                ("is_active", models.BooleanField(default=True, verbose_name="Faol")),
                ("order", models.PositiveIntegerField(default=0, verbose_name="Tartib")),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
            ],
            options={
                "verbose_name": "Home Hero Banner",
                "verbose_name_plural": "Home Hero Banners",
                "ordering": ["order", "-id"],
            },
        ),
    ]
