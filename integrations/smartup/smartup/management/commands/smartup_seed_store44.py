from django.core.management.base import BaseCommand, CommandError
from smartup.models import SmartupStoreMapping
from stores.models import Store


class Command(BaseCommand):
    help = "44 filialning tasdiqlangan mosligini kiritish. Boshqa filial yaratilmaydi."
    requires_system_checks = []

    def handle(self, *args, **options):
        store = Store.objects.filter(store_code="44").first()
        if store is None:
            raise CommandError("44 filial mavjud emas. Avval mahalliy filialni tekshiring.")
        _, created = SmartupStoreMapping.objects.get_or_create(store=store, defaults={
            "smartup_workplace_code": "1165", "smartup_workplace_name": "44 O‘rikzor",
            "smartup_representative_code": "74438", "smartup_representative_name": "44 1-Продавец. Абубакир",
            "smartup_warehouse_code": "1787", "smartup_warehouse_name": "44 O‘rikzor",
            "service_warehouse_id": "1860", "service_warehouse_name": "44 O‘rikzor Servis",
            "price_type_id": "21", "price_type_name": "Оптовая (Ташкент)",
            "expeditor_id": "513877", "expeditor_name": "Заказ из программы",
            "payment_type_id": "1", "payment_type_name": "Наличные деньги",
        })
        self.stdout.write("44 filial mosligi yaratildi." if created else "Mavjud moslik o‘zgartirilmadi.")
