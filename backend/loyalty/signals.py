from django.db.models.signals import post_save
from django.dispatch import receiver
from customers.models import Customer
from .models import LoyaltyAccount
@receiver(post_save,sender=Customer,dispatch_uid='loyalty_customer_account')
def create_account(sender,instance,raw=False,**kwargs):
    if not raw:LoyaltyAccount.objects.get_or_create(customer=instance)
