from django.db import migrations

def seed(apps, schema_editor):
    Customer = apps.get_model('customers', 'Customer')
    Settings = apps.get_model('customers', 'MiniAppOrderingSettings')
    Allowed = apps.get_model('customers', 'OrderingAllowedCustomer')
    using = schema_editor.connection.alias
    ids = []
    for sap, expected_id in [('Superadmin', 1), ('Media administrator', 328)]:
        found = list(Customer.objects.using(using).filter(sap_id=sap).values_list('pk', flat=True))
        if found != [expected_id]:
            raise RuntimeError('Ordering allowlist seed: verified customer identity mismatch: '+sap)
        ids.extend(found)
    Settings.objects.using(using).get_or_create(pk=1, defaults={'ordering_enabled':False})
    for customer_id in ids:
        Allowed.objects.using(using).get_or_create(customer_id=customer_id)

class Migration(migrations.Migration):
    dependencies = [('customers', '0010_ordering_settings')]
    operations = [migrations.RunPython(seed, migrations.RunPython.noop)]
