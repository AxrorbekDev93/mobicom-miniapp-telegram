import time,signal,threading
from concurrent.futures import ThreadPoolExecutor
from django.core.management.base import BaseCommand
from django.db import close_old_connections
from django.db.models import Q
from django.utils import timezone
from notifications.models import OrderNotificationJob
from notifications.direct_orders import pending_orders, route_order, process_notification_job


def run_task(kind, pk):
    close_old_connections()
    try: return process_notification_job(pk) if kind=='job' else route_order(pk)
    finally: close_old_connections()

class Command(BaseCommand):
    help = "Drain durable checkout notification jobs; retry legacy group deliveries."
    def add_arguments(self, parser):
        parser.add_argument("--once", action="store_true")
        parser.add_argument("--poll", type=float, default=1.0)
        parser.add_argument("--workers", type=int, default=4)
    def handle(self, *args, **options):
        stop=threading.Event()
        signal.signal(signal.SIGTERM,lambda *_:stop.set())
        legacy_at=0;running={};workers=max(1,min(options['workers'],8))
        with ThreadPoolExecutor(max_workers=workers) as pool:
            while not stop.is_set():
                close_old_connections()
                for key,future in list(running.items()):
                    if future.done():
                        try:future.result()
                        except Exception as exc:self.stderr.write('notification_job_error '+type(exc).__name__)
                        del running[key]
                capacity=max(0,workers*2-len(running))
                if capacity:
                    current=[pk for kind,pk in running if kind=='job']
                    ids=list(OrderNotificationJob.objects.filter(done=False,next_attempt_at__lte=timezone.now()).exclude(pk__in=current).order_by('created_at','pk').values_list('pk',flat=True)[:capacity])
                    for pk in ids:running[('job',pk)]=pool.submit(run_task,'job',pk)
                if time.monotonic()>=legacy_at:
                    # Preserve group-only historical repair, without generating
                    # private notifications for pre-outbox orders.
                    for pk in list(pending_orders().filter(Q(notification_job__isnull=True) | Q(notification_job__done=True, notification_job__group_state='sent')).values_list('pk',flat=True)[:max(0,workers*2-len(running))]):
                        if ('legacy',pk) not in running:running[('legacy',pk)]=pool.submit(run_task,'legacy',pk)
                    legacy_at=time.monotonic()+30
                if options['once']:
                    for future in running.values():future.result()
                    return
                stop.wait(max(.25,options['poll']))
