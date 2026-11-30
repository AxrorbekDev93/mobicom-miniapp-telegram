"""Retry Telegram only; no Smartup client or finalizer is invoked."""
from django.core.management.base import BaseCommand, CommandError
from smartup.models import SmartupOrderSync, SyncStatus
from smartup.order_routing import route_synced_order, route_customer_missing_order


class Command(BaseCommand):
    help = "Retry an existing sync's Telegram routing without any Smartup write"

    def add_arguments(self, parser):
        parser.add_argument("--sync-id", type=int, required=True)

    def handle(self, *args, **options):
        job = SmartupOrderSync.objects.get(pk=options["sync_id"])
        from orders.models import Order
        from notifications.services import delete_sale_group_order_message
        order = Order.objects.filter(order_number=job.mini_app_order_number).first()
        if order and order.status == "cancelled":
            success = delete_sale_group_order_message(order)
        else:
            route = route_synced_order if job.status == SyncStatus.SYNCED else route_customer_missing_order
            success = route(job)
        if not success:
            raise CommandError("Telegram routing incomplete; sync markers remain unchanged")
        self.stdout.write("Telegram routing PASS sync_id=%s" % job.pk)
