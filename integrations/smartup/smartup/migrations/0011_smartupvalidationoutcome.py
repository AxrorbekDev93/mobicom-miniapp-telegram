from django.db import migrations,models
import django.db.models.deletion
class Migration(migrations.Migration):
    dependencies=[('smartup','0010_smartupordersync_telegram_next_attempt_at')]
    operations=[migrations.CreateModel(name='SmartupValidationOutcome',fields=[
        ('id',models.BigAutoField(auto_created=True,primary_key=True,serialize=False,verbose_name='ID')),
        ('error_code',models.CharField(max_length=64)),('evidence',models.JSONField(default=dict)),
        ('message',models.TextField()),('created_at',models.DateTimeField(auto_now_add=True)),
        ('notification_state',models.CharField(db_index=True,default='PENDING',max_length=16)),
        ('attempted_at',models.DateTimeField(null=True)),('sent_at',models.DateTimeField(null=True)),
        ('cleanup_done',models.BooleanField(default=False)),('cleanup_after',models.DateTimeField(null=True)),
        ('order',models.OneToOneField(on_delete=django.db.models.deletion.PROTECT,to='orders.order')),
        ('sync',models.ForeignKey(on_delete=django.db.models.deletion.PROTECT,to='smartup.smartupordersync'))])]
