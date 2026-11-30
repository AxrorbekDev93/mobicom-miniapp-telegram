import uuid
from django.db import migrations,models
import django.db.models.deletion
class Migration(migrations.Migration):
 dependencies=[('smartup_analytics','0002_manualhandoff')]
 operations=[migrations.CreateModel(name='BranchReview',fields=[
 ('id',models.BigAutoField(auto_created=True,primary_key=True,serialize=False,verbose_name='ID')),
 ('sync_id',models.PositiveBigIntegerField(unique=True)),('order_id',models.PositiveBigIntegerField(db_index=True)),
 ('token',models.UUIDField(default=uuid.uuid4,unique=True,editable=False)),
 ('status',models.CharField(max_length=24,default='OPEN',db_index=True)),('side',models.CharField(max_length=10,blank=True)),
 ('evidence',models.JSONField(default=dict)),('chat_id',models.CharField(max_length=50,default='-5208012449')),
 ('message_id',models.BigIntegerField(null=True)),('delivery_state',models.CharField(max_length=20,default='PENDING')),
 ('error',models.CharField(max_length=100,blank=True)),('request_count',models.PositiveIntegerField(default=0)),
 ('actor_id',models.BigIntegerField(null=True)),('lease_until',models.DateTimeField(null=True)),
 ('created_at',models.DateTimeField(auto_now_add=True)),('updated_at',models.DateTimeField(auto_now=True))]),
 migrations.CreateModel(name='BranchReviewEvent',fields=[
 ('id',models.BigAutoField(auto_created=True,primary_key=True,serialize=False,verbose_name='ID')),
 ('event',models.CharField(max_length=40)),('actor_id',models.BigIntegerField(null=True)),('data',models.JSONField(default=dict)),
 ('created_at',models.DateTimeField(auto_now_add=True)),
 ('review',models.ForeignKey(to='smartup_analytics.branchreview',on_delete=django.db.models.deletion.PROTECT,related_name='events'))])]
