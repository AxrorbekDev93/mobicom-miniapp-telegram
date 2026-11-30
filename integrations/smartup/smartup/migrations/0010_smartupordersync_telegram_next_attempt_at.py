from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('smartup', '0009_smartupmonitoringmessage')]
    operations = [migrations.AddField(model_name='smartupordersync', name='telegram_next_attempt_at',
                                     field=models.DateTimeField(null=True, blank=True, db_index=True))]
