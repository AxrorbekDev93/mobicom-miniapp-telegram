from django.db import migrations

TABLES = ('loyalty_loyaltyledger', 'loyalty_manualadjustment', 'loyalty_adjustmentevidence')


def install(apps, schema_editor):
    vendor = schema_editor.connection.vendor
    if vendor == 'postgresql':
        schema_editor.execute("""
            CREATE FUNCTION loyalty_reject_audit_mutation() RETURNS trigger AS $$
            BEGIN
                RAISE EXCEPTION 'Loyalty audit records are immutable; use reversal'
                    USING ERRCODE = '23000';
            END;
            $$ LANGUAGE plpgsql;
        """)
        for table in TABLES:
            schema_editor.execute(f'CREATE TRIGGER {table}_immutable BEFORE UPDATE OR DELETE ON {table} '
                                  'FOR EACH ROW EXECUTE FUNCTION loyalty_reject_audit_mutation()')
    elif vendor == 'sqlite':
        for table in TABLES:
            for action in ('UPDATE', 'DELETE'):
                schema_editor.execute(f"CREATE TRIGGER {table}_immutable_{action.lower()} BEFORE {action} ON {table} "
                                      "BEGIN SELECT RAISE(ABORT, 'Loyalty audit records are immutable; use reversal'); END")
    else:
        raise RuntimeError('Manual loyalty audit requires PostgreSQL or SQLite triggers.')


def uninstall(apps, schema_editor):
    if schema_editor.connection.vendor == 'postgresql':
        for table in TABLES:
            schema_editor.execute(f'DROP TRIGGER {table}_immutable ON {table}')
        schema_editor.execute('DROP FUNCTION loyalty_reject_audit_mutation()')
    elif schema_editor.connection.vendor == 'sqlite':
        for table in TABLES:
            for action in ('update', 'delete'):
                schema_editor.execute(f'DROP TRIGGER {table}_immutable_{action}')


class Migration(migrations.Migration):
    dependencies = [('loyalty', '0003_manualadjustment_adjustmentevidence')]
    operations = [migrations.RunPython(install, uninstall)]
