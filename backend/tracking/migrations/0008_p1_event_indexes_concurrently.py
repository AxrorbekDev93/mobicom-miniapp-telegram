from django.contrib.postgres.operations import AddIndexConcurrently
from django.db import migrations, models

class Migration(migrations.Migration):
    atomic = False
    dependencies = [('tracking','0007_analytics2_p1')]
    operations = [
        AddIndexConcurrently(model_name='miniappevent', index=models.Index(fields=['schema_version','occurred_at'], name='analytics_v3_time')),
        AddIndexConcurrently(model_name='miniappevent', index=models.Index(fields=['customer','schema_version','occurred_at'], name='analytics_customer_history')),
        AddIndexConcurrently(model_name='miniappevent', index=models.Index(fields=['branch_code','occurred_at'], name='analytics_branch_time')),
        AddIndexConcurrently(model_name='miniappevent', index=models.Index(fields=['miniapp_session','occurred_at','id'], name='analytics_session_seq')),
    ]
