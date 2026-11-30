from django.db import migrations


def seed(apps, schema_editor):
    settings_model = apps.get_model("products", "HomePromotionSettings")
    card_model = apps.get_model("products", "HomePromotion")
    database = schema_editor.connection.alias
    settings_model.objects.using(database).get_or_create(pk=1, defaults={"enabled": False})
    card_model.objects.using(database).get_or_create(
        settings_id=1, kind="first_purchases",
        defaults={"title": "Birinchi uchta xarid", "sort_order": 1, "is_active": True, "show_countdown": False},
    )
    card_model.objects.using(database).get_or_create(
        settings_id=1, kind="campaign", title="11.11 aksiyasi",
        defaults={"sort_order": 2, "is_active": False, "show_countdown": True},
    )


class Migration(migrations.Migration):
    dependencies = [("products", "0025_home_promotions")]
    operations = [migrations.RunPython(seed, migrations.RunPython.noop)]
