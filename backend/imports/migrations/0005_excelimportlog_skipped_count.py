from django.db import migrations, models
import re


def backfill(apps, schema_editor):
    Log = apps.get_model('imports', 'ExcelImportLog')
    for log in Log.objects.filter(import_type='prices',status='success',error_count=0,
            message__startswith='Excel narxi himoyalangan: ').iterator():
        match = re.fullmatch(r'Excel narxi himoyalangan: ([0-9]+) ta mahsulot o‘tkazib yuborildi\.',log.message)
        if match:
            skipped = int(match.group(1))
            if log.created_count + log.updated_count + skipped == log.total_rows:
                Log.objects.filter(pk=log.pk).update(skipped_count=skipped)


class Migration(migrations.Migration):
    dependencies = [('imports', '0004_alter_excelimportlog_import_type')]
    operations = [
        migrations.AddField(model_name='excelimportlog',name='skipped_count',field=models.PositiveIntegerField(default=0)),
        migrations.RunPython(backfill,migrations.RunPython.noop),
    ]
