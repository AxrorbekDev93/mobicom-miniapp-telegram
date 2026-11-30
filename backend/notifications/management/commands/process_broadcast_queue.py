import time
from django.core.management.base import BaseCommand
from django.db import close_old_connections
from notifications.models import BroadcastMessage
from notifications.services import send_broadcast_message

class Command(BaseCommand):
    help='Process only explicitly queued broadcasts. Never auto-resume historical sending/draft rows.'
    def add_arguments(self,parser):parser.add_argument('--once',action='store_true')
    def handle(self,*args,**options):
        while True:
            close_old_connections()
            message=BroadcastMessage.objects.filter(status='queued').order_by('pk').first()
            if message:
                try:send_broadcast_message(message)
                except Exception:
                    BroadcastMessage.objects.filter(pk=message.pk,status__in=['queued','sending']).update(status='failed')
                    self.stderr.write('Broadcast job failed; recipient/error details stay in delivery logs.')
            if options['once']:return
            if message is None:time.sleep(3)
