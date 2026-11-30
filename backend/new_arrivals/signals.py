from django.db.models.signals import post_save
from django.dispatch import receiver
from django.utils import timezone

from products.models import Product
from .models import NewArrival


@receiver(post_save, sender=Product)
def create_new_arrival_for_new_product(sender, instance, created, **kwargs):
    if not created:
        return

    NewArrival.objects.get_or_create(
        product=instance,
        defaults={
            "status": NewArrival.Status.PENDING,
            "start_date": timezone.localdate(),
            "note": "Yangi mahsulot qo'lda tizimga kiritildi",
        },
    )
