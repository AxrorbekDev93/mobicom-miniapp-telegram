from django.db import migrations, models
from django.utils import timezone


class Migration(migrations.Migration):
    dependencies = [('notifications', '0006_ordertelegrammessage')]
    operations = [migrations.AddField(model_name='ordertelegrammessage', name='deletion_check_at',
                                     field=models.DateTimeField(default=timezone.now, null=True, db_index=True))]
