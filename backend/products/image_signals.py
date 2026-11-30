import logging
from django.conf import settings
from django.db import transaction
from django.db.models.signals import post_save
from django.dispatch import receiver
from products.image_variants import optimize

log = logging.getLogger(__name__)


@receiver(post_save, dispatch_uid='products.webp_on_save')
def optimize_uploaded_image(sender, instance, raw=False, **kwargs):
    if raw or not getattr(settings, 'PRODUCT_IMAGE_AUTO_OPTIMIZE', True):
        return
    # Covers Product admin proxy models as well as the concrete Product class.
    if sender._meta.concrete_model._meta.label_lower != 'products.product':
        return
    field = instance.image
    if not field:
        return
    def run():
        try:
            optimize(field)
        except Exception:
            # Original upload stays usable; command retries failures later.
            log.exception('product_image_upload_failed product_id=%s source=%s', instance.pk, field.name)
    transaction.on_commit(run, using=kwargs.get('using'))
