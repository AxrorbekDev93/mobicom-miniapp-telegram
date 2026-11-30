from django.db import migrations, models
from django.utils import timezone


class Migration(migrations.Migration):
    dependencies = [('customers', '0006_first_purchase_progress')]
    operations = [
        migrations.AlterModelOptions(name='firstpurchaseprogress', options={'verbose_name':'Mijoz progressi','verbose_name_plural':'Mijozlar progressi'}),
        migrations.AlterModelOptions(name='firstpurchaseusage', options={'verbose_name':'Chegirma qo‘llangan buyurtma','verbose_name_plural':'Chegirma qo‘llangan buyurtmalar'}),
        migrations.AddField(model_name='firstpurchaseprogress', name='updated_at', field=models.DateTimeField(auto_now=True, default=timezone.now), preserve_default=False),
        migrations.AddField(model_name='firstpurchaseusage', name='purchase_number', field=models.PositiveSmallIntegerField(null=True, editable=False)),
    ]
