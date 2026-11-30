from django.db import migrations,models
import django.db.models.deletion
from django.utils import timezone

def activation(apps,schema_editor):
    apps.get_model('tracking','AnalyticsCoverage').objects.using(schema_editor.connection.alias).get_or_create(metric='checkout_failures',defaults={'available_from':timezone.now(),'rule_version':'1.0'})

class Migration(migrations.Migration):
    dependencies=[('tracking','0010_alter_miniappevent_event_type')]
    operations=[
        migrations.CreateModel(name='CheckoutFailure',fields=[
            ('id',models.BigAutoField(auto_created=True,primary_key=True,serialize=False,verbose_name='ID')),
            ('branch_code',models.CharField(blank=True,default='',max_length=20)),
            ('path',models.CharField(max_length=64)),('code',models.CharField(max_length=64)),
            ('http_status',models.PositiveSmallIntegerField()),('created_at',models.DateTimeField(auto_now_add=True)),
            ('customer',models.ForeignKey(blank=True,null=True,on_delete=django.db.models.deletion.SET_NULL,to='customers.customer'))],
            options={'ordering':['-created_at','-pk'],'indexes':[models.Index(fields=['branch_code','created_at'],name='tracking_failure_branch_time'),models.Index(fields=['code','created_at'],name='tracking_failure_code_time')]}),
        migrations.RunPython(activation,migrations.RunPython.noop),
    ]
