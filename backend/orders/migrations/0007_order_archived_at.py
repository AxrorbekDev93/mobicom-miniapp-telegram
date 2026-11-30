from django.db import migrations, models

class Migration(migrations.Migration):
    dependencies = [('orders', '0006_order_discount_breakdown')]
    operations = [migrations.AddField(model_name='order', name='archived_at', field=models.DateTimeField('Arxivlangan vaqt', null=True, blank=True, editable=False, db_index=True))]
