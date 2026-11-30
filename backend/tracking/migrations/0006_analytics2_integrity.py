# Prepared locally only. Requires explicit approval before database migration.
import django.db.models.deletion
from django.db import migrations, models

class Migration(migrations.Migration):
    dependencies = [('tracking', '0005_entry_daily_frequency'),
                    ('orders', '0008_orderitem_stock_store_code'),
                    ('customers', '0013_start_message_defaults')]
    operations = [
        migrations.CreateModel(name='AnalyticsOwnerLock', fields=[
            ('id',models.BigAutoField(auto_created=True,primary_key=True,serialize=False,verbose_name='ID')),
            ('customer',models.OneToOneField(on_delete=django.db.models.deletion.CASCADE,to='customers.customer')),
        ]),
        migrations.AddField(model_name='miniappevent', name='schema_version',
                            field=models.PositiveSmallIntegerField(default=1, db_default=1, editable=False)),
        migrations.CreateModel(name='AnalyticsCoverage', fields=[
            ('id',models.BigAutoField(auto_created=True,primary_key=True,serialize=False,verbose_name='ID')),
            ('metric',models.CharField(max_length=64,unique=True)),
            ('available_from',models.DateTimeField()),
            ('rule_version',models.CharField(default='2.0',max_length=32)),
        ]),
        migrations.CreateModel(name='AnalyticsOrderLink', fields=[
            ('id',models.BigAutoField(auto_created=True,primary_key=True,serialize=False,verbose_name='ID')),
            ('created_at',models.DateTimeField(auto_now_add=True)),
            ('order',models.OneToOneField(on_delete=django.db.models.deletion.PROTECT,to='orders.order')),
            ('session',models.ForeignKey(blank=True,null=True,on_delete=django.db.models.deletion.SET_NULL,to='tracking.miniappsession')),
        ]),
        migrations.CreateModel(name='AnalyticsReceipt', fields=[
            ('id',models.BigAutoField(auto_created=True,primary_key=True,serialize=False,verbose_name='ID')),
            ('client_event_id',models.UUIDField()),
            ('payload_hash',models.CharField(max_length=64)),
            ('customer',models.ForeignKey(on_delete=django.db.models.deletion.CASCADE,to='customers.customer')),
            ('event',models.OneToOneField(on_delete=django.db.models.deletion.CASCADE,to='tracking.miniappevent')),
        ], options={'constraints':[models.UniqueConstraint(fields=('customer','client_event_id'),name='analytics_customer_event_once')]}),
    ]
