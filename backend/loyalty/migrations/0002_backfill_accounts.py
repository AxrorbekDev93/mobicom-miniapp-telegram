from django.db import migrations


def backfill(apps, schema_editor):
    Customer = apps.get_model('customers', 'Customer')
    Account = apps.get_model('loyalty', 'LoyaltyAccount')
    Settings = apps.get_model('loyalty', 'LoyaltySettings')
    alias = schema_editor.connection.alias
    ids = Customer.objects.using(alias).exclude(pk__in=Account.objects.using(alias).values('customer_id')).values_list('pk', flat=True)
    batch = []
    for pk in ids.iterator(chunk_size=500):
        batch.append(Account(customer_id=pk))
        if len(batch) == 500:
            Account.objects.using(alias).bulk_create(batch, ignore_conflicts=True)
            batch = []
    if batch:
        Account.objects.using(alias).bulk_create(batch, ignore_conflicts=True)
    Settings.objects.using(alias).get_or_create(pk=1)


class Migration(migrations.Migration):
    dependencies = [('loyalty', '0001_initial')]
    operations = [migrations.RunPython(backfill, migrations.RunPython.noop)]
