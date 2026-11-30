from django.db import migrations,models
class Migration(migrations.Migration):
    dependencies=[('notifications','0010_directmessage_webapp_category_and_more')]
    operations=[
        migrations.AddField(model_name='broadcastmessage',name='cart_filter',field=models.CharField(max_length=12,default='all',choices=[('all','Savat bo‘yicha cheklov yo‘q'),('nonempty','Faqat savatida mahsulot borlar'),('empty','Savatida mahsulot borlarni chiqarish')])),
        migrations.AlterField(model_name='broadcastmessage',name='status',field=models.CharField(max_length=20,default='draft',choices=[('queued','Queued'),('draft','Draft'),('sending','Sending'),('sent','Sent'),('failed','Failed')])),
    ]
