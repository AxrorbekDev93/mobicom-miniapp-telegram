from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [("tracking", "0008_p1_event_indexes_concurrently")]
    operations = [migrations.AlterField(
        model_name="miniappevent", name="feed_banner",
        field=models.ForeignKey(blank=True, null=True,
            on_delete=django.db.models.deletion.SET_NULL,
            related_name="events", to="products.productfeedbanner"),
    )]
