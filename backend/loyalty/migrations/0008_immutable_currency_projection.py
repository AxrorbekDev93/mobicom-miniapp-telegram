from django.db import migrations


def install(apps,schema_editor):
    table='loyalty_ledgercurrencyconversion'
    if schema_editor.connection.vendor=='postgresql':
        schema_editor.execute(f'CREATE TRIGGER {table}_immutable BEFORE UPDATE OR DELETE ON {table} FOR EACH ROW EXECUTE FUNCTION loyalty_reject_audit_mutation()')
    elif schema_editor.connection.vendor=='sqlite':
        for action in ('UPDATE','DELETE'):
            schema_editor.execute(f"CREATE TRIGGER {table}_immutable_{action.lower()} BEFORE {action} ON {table} BEGIN SELECT RAISE(ABORT,'Currency conversion audit is immutable'); END")
    else:
        raise RuntimeError('Currency audit requires PostgreSQL or SQLite triggers.')


def uninstall(apps,schema_editor):
    table='loyalty_ledgercurrencyconversion'
    if schema_editor.connection.vendor=='postgresql':
        schema_editor.execute(f'DROP TRIGGER {table}_immutable ON {table}')
    elif schema_editor.connection.vendor=='sqlite':
        for action in ('update','delete'):
            schema_editor.execute(f'DROP TRIGGER {table}_immutable_{action}')


class Migration(migrations.Migration):
    dependencies=[('loyalty','0007_historical_cashback_conversion')]
    operations=[migrations.RunPython(install,uninstall)]
