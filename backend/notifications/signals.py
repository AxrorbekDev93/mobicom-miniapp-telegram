"""Delete group messages only after an order cancellation commits."""
from django.db import transaction
from django.db.models.signals import post_save
from django.dispatch import receiver


@receiver(post_save, sender="orders.Order", dispatch_uid="notifications.cancel_order_message")
def cancel_order_message(sender, instance, raw=False, using="default", **kwargs):
    if raw or instance.status != "cancelled":
        return
    from .services import delete_sale_group_order_message
    transaction.on_commit(lambda: delete_sale_group_order_message(instance), using=using, robust=True)
