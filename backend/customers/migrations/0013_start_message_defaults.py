from django.db import migrations

def seed(apps, schema_editor):
    Rule=apps.get_model('customers','TelegramStartMessageRule')
    alias=schema_editor.connection.alias
    Rule.objects.using(alias).create(name='3% chegirma qolgan',priority=10,condition_type='first_purchase_remaining',message_template='[Ism] aka, sizda [ChegirmaFoizi]% lik chegirmadan yana [Qoldi] marotaba foydalanish imkoniyati mavjud.',is_active=True)
    Rule.objects.using(alias).create(name='Qaytgan mijoz',priority=20,condition_type='default',message_template='Sizni yana ko‘rganimizdan xursandmiz, [Ism] aka!',is_active=True)

class Migration(migrations.Migration):
    dependencies=[('customers','0012_telegram_start_messages')]
    operations=[migrations.RunPython(seed,migrations.RunPython.noop)]
