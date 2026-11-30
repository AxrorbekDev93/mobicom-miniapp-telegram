from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('orders', '0005_smartupordersync')]
    operations = [migrations.AddField(
        model_name='order', name='discount_breakdown',
        field=models.JSONField(default=dict, blank=True, editable=False),
    )]
