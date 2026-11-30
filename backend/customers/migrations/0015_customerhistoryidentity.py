from django.db import migrations,models
import django.db.models.deletion

class Migration(migrations.Migration):
    dependencies=[('customers','0014_offlinepurchase_currency_and_more')]
    operations=[migrations.CreateModel(name='CustomerHistoryIdentity',fields=[
        ('id',models.BigAutoField(auto_created=True,primary_key=True,serialize=False,verbose_name='ID')),
        ('smartup_id',models.CharField(db_index=True,max_length=100)),
        ('profile_fingerprint',models.CharField(max_length=64)),
        ('evidence',models.JSONField(default=dict)),
        ('is_active',models.BooleanField(default=True)),
        ('verified_at',models.DateTimeField(auto_now_add=True)),
        ('customer',models.OneToOneField(on_delete=django.db.models.deletion.CASCADE,related_name='verified_history_identity',to='customers.customer')),
    ],options={'verbose_name':'Tasdiqlangan xarid tarixi bog‘lanishi','verbose_name_plural':'Tasdiqlangan xarid tarixi bog‘lanishlari'})]
