import uuid
from django.conf import settings
from django.db import migrations,models
import django.db.models.deletion
class Migration(migrations.Migration):
    dependencies=[('smartup_analytics','0001_initial'),migrations.swappable_dependency(settings.AUTH_USER_MODEL)]
    operations=[migrations.CreateModel(name='ManualHandoff',fields=[
        ('id',models.UUIDField(default=uuid.uuid4,editable=False,primary_key=True,serialize=False)),
        ('order_id',models.PositiveBigIntegerField()),('order_number',models.CharField(max_length=50)),
        ('deal_id',models.CharField(max_length=255)),('customer_id',models.CharField(max_length=255)),
        ('customer_name',models.CharField(max_length=255)),('created_at',models.DateTimeField(auto_now_add=True)),
        ('linked_at',models.DateTimeField(null=True)),('expires_at',models.DateTimeField()),
        ('status',models.CharField(db_index=True,default='VERIFY_PENDING',max_length=20)),
        ('evidence',models.JSONField(default=dict)),('error',models.CharField(blank=True,max_length=100)),
        ('reconciliation_id',models.PositiveBigIntegerField(null=True)),('lease_until',models.DateTimeField(null=True)),
        ('linked_by',models.ForeignKey(on_delete=django.db.models.deletion.PROTECT,to=settings.AUTH_USER_MODEL)),
    ],options={'default_permissions':(), 'permissions':[('link_manual_smartup_order','Can link manual Smartup order')],
        'constraints':[models.UniqueConstraint(fields=('order_id',),condition=models.Q(status='LINKED'),name='manual_link_order_unique'),models.UniqueConstraint(fields=('deal_id',),condition=models.Q(status='LINKED'),name='manual_link_deal_unique')]})]
