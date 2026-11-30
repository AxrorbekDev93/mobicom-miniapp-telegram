from django.db import migrations, models

class Migration(migrations.Migration):
    dependencies = [("orders", "0007_order_archived_at")]
    operations = [migrations.AddField(model_name="orderitem", name="stock_store_code",
        field=models.CharField(max_length=20, blank=True, default=""))]
