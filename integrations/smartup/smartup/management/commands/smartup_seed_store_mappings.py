import json
from django.core.management.base import BaseCommand,CommandError
from django.db import transaction
from smartup.store_coverage import load_manifest,verify_mapping,FIELDS

class Command(BaseCommand):
    help='READ-verify every mapping, then idempotently upsert the explicit manifest with --apply.'
    def add_arguments(self,p):
        p.add_argument('--manifest',required=True)
        p.add_argument('--verify-person',help='Optional override; otherwise each row uses its READ-discovered customer')
        p.add_argument('--apply',action='store_true')
    def handle(self,*args,**options):
        from smartup.client import SmartupBiruniClient
        from smartup.models import SmartupStoreMapping
        from stores.models import Store
        from smartup.errors import ValidationIssue
        manifest=load_manifest(options['manifest'])
        client=SmartupBiruniClient();client.login();client.validate_automation_identity()
        _,model=client.get_add_model()
        selected=[];report={'created':0,'updated':0,'unchanged':0,'skipped':[],'unresolved':[],'applied':options['apply']}
        try:
            for row in manifest['stores']:
                code=row['store_code']
                if row['eligibility']!='ELIGIBLE' or row.get('verification')!='VERIFIED':
                    report['unresolved' if row['eligibility']=='UNRESOLVED' or row['eligibility']=='ELIGIBLE' else 'skipped'].append(code);continue
                if not Store.objects.filter(store_code=code,is_active=True).exists():raise CommandError('Inactive/missing store '+code)
                verify_mapping(row,client,model,options['verify_person'] or row['verification_person_id'])
                selected.append(row)
        except ValidationIssue as exc:
            raise CommandError('READ verification failed; no mapping writes: '+exc.code) from None
        with transaction.atomic():
            for row in selected:
                code=row['store_code'];defaults={**row['mapping'],'is_active':True}
                current=SmartupStoreMapping.objects.select_for_update().filter(store_id=code).first()
                state='created' if current is None else ('unchanged' if all(getattr(current,k)==v for k,v in defaults.items()) else 'updated')
                report[state]+=1
                if options['apply'] and state!='unchanged':
                    SmartupStoreMapping.objects.update_or_create(store_id=code,defaults=defaults)
        self.stdout.write(json.dumps(report))
