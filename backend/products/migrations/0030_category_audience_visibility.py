from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('products', '0029_fixed_product_price'), ('customers', '0015_customerhistoryidentity')]
    operations = []
    for model in ('campaigncategory', 'categorysection'):
        operations += [
            migrations.AddField(model_name=model, name='visibility_mode', field=models.CharField(
                choices=[('public', 'Hammaga'), ('selected', 'Faqat tanlangan mijozlarga'), ('scheduled', 'Belgilangan vaqtdan boshlab hammaga')],
                default='public', max_length=12, verbose_name='Kimlarga ko‘rinsin?',
                help_text='Faol bo‘lim uchun amal qiladi. Vaqtli ochilishgacha faqat tanlangan mijozlar ko‘radi.')),
            migrations.AddField(model_name=model, name='public_at', field=models.DateTimeField(
                blank=True, null=True, verbose_name='Hammaga ochilish vaqti',
                help_text='Toshkent vaqti (UTC+5). Belgilangan paytda avtomatik ochiladi; qo‘shimcha yoqish talab qilinmaydi.')),
            migrations.AddField(model_name=model, name='visible_customers', field=models.ManyToManyField(
                to='customers.customer', blank=True, related_name='%(app_label)s_%(class)s_visibility',
                verbose_name='Tanlangan mijozlar',
                help_text='Ism, telefon yoki SAP ID orqali qidiring. Vaqtli ochilishda bu mijozlar oldindan ko‘ra oladi.')),
        ]
