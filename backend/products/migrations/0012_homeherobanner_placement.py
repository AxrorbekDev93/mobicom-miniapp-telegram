from django.db import migrations, models

class Migration(migrations.Migration):
    dependencies = [('products', '0011_categorysection_categorysectionitem')]
    operations = [migrations.AddField(
        model_name='homeherobanner', name='placement',
        field=models.CharField(blank=True, default='', max_length=20,
            choices=[('top_left', 'Chap yuqori'), ('bottom_left', 'Chap past'), ('right_large', 'O‘ng katta'), ('bottom_wide', 'Pastki uzun banner')],
            verbose_name='Joylashuv',
            help_text='Bo‘sh: eski banner. Bir slotda bir nechta faol banner bo‘lsa, eng kichik Tartib, teng bo‘lsa eng katta ID tanlanadi.'),
    )]
