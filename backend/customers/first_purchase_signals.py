from django.conf import settings
from django.db.models.signals import post_save
from django.dispatch import receiver
from .models import Customer
from .first_purchases import initialize_progress

@receiver(post_save, sender=Customer, dispatch_uid='first_purchases_new_customer')
def enroll_new_customer(sender, instance, created, raw=False, **kwargs):
    if created and not raw and getattr(settings,'FIRST_PURCHASE_AUTO_ENROLL_NEW_CUSTOMERS',True):
        initialize_progress(instance,0)
