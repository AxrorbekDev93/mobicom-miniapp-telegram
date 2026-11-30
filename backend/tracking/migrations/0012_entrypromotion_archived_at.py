from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('tracking', '0011_checkoutfailure')]
    operations = [migrations.AddField(
        model_name='entrypromotion', name='archived_at',
        field=models.DateTimeField('O‘chirilgan vaqt', null=True, blank=True, editable=False, db_index=True),
    )]
