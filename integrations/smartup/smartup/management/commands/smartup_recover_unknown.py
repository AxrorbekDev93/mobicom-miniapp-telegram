from django.core.management.base import BaseCommand, CommandError
from smartup.client import SmartupBiruniClient
from smartup.recovery import recover_unknown


class Command(BaseCommand):
    help = "Unknown syncni aniq deal ID va remote READ tekshiruvi bilan tiklash; remote WRITE yo‘q."
    requires_system_checks = []

    def add_arguments(self, parser):
        parser.add_argument("sync_id", type=int)
        parser.add_argument("deal_id")

    def handle(self, *args, **options):
        try:
            changed = recover_unknown(options['sync_id'], options['deal_id'], SmartupBiruniClient())
        except Exception:
            raise CommandError("Remote moslik tasdiqlanmadi. Sync qayta yuborilmadi.") from None
        self.stdout.write("Tiklandi." if changed else "Holat o‘zgargan; tiklanmadi.")
