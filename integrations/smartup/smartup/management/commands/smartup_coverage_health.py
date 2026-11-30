import json
from django.core.management.base import BaseCommand,CommandError
from smartup.store_coverage import health,load_manifest
class Command(BaseCommand):
    help='Read-only customer/store/Smartup/Telegram coverage check; warns on new stores.'
    def add_arguments(self,p):
        p.add_argument('--manifest')
    def handle(self,*args,**options):
        result=health(load_manifest(options['manifest']))
        self.stdout.write(json.dumps(result,ensure_ascii=False))
        if result['status']!='PASS':raise CommandError('Coverage unresolved: '+','.join(result['unresolved']))
