from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("notifications", "0004_directmessage"),
    ]

    operations = [
        migrations.AddField(
            model_name="broadcastmessage",
            name="image",
            field=models.ImageField(blank=True, null=True, upload_to="broadcast_images/"),
        ),
        migrations.AddField(
            model_name="directmessage",
            name="image",
            field=models.ImageField(blank=True, null=True, upload_to="broadcast_images/"),
        ),
    ]
