from django.db import models
from django.conf import settings


class OrderChanges(models.Model):
    """Menu/permission anchor only; never queried or saved, no database table."""
    class Meta:
        managed = False
        default_permissions = ('view',)
        verbose_name = 'Buyurtma o‘zgarishlari'
        verbose_name_plural = 'Buyurtma o‘zgarishlari'


class ManualHandoff(models.Model):
    """Web-owned request/audit metadata. Connector tables remain worker-owned."""
    import uuid
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    order_id = models.PositiveBigIntegerField()
    order_number = models.CharField(max_length=50)
    deal_id = models.CharField(max_length=255)
    customer_id = models.CharField(max_length=255)
    customer_name = models.CharField(max_length=255)
    linked_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)
    linked_at = models.DateTimeField(null=True)
    expires_at = models.DateTimeField()
    status = models.CharField(max_length=20, default='VERIFY_PENDING', db_index=True)
    evidence = models.JSONField(default=dict)
    error = models.CharField(max_length=100, blank=True)
    reconciliation_id = models.PositiveBigIntegerField(null=True)
    lease_until = models.DateTimeField(null=True)

    class Meta:
        default_permissions = ()
        permissions = [('link_manual_smartup_order', 'Can link manual Smartup order')]
        constraints = [
            models.UniqueConstraint(fields=['order_id'], condition=models.Q(status='LINKED'), name='manual_link_order_unique'),
            models.UniqueConstraint(fields=['deal_id'], condition=models.Q(status='LINKED'), name='manual_link_deal_unique'),
        ]

class BranchReview(models.Model):
    """Durable quarantine and Telegram callback inbox; no remote identity mutation."""
    import uuid
    sync_id = models.PositiveBigIntegerField(unique=True)
    order_id = models.PositiveBigIntegerField(db_index=True)
    token = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    status = models.CharField(max_length=24, default='OPEN', db_index=True)
    side = models.CharField(max_length=10, blank=True)
    evidence = models.JSONField(default=dict)
    chat_id = models.CharField(max_length=50, default='-5208012449')
    message_id = models.BigIntegerField(null=True)
    delivery_state = models.CharField(max_length=20, default='PENDING')
    error = models.CharField(max_length=100, blank=True)
    request_count = models.PositiveIntegerField(default=0)
    actor_id = models.BigIntegerField(null=True)
    lease_until = models.DateTimeField(null=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

class BranchReviewEvent(models.Model):
    review = models.ForeignKey(BranchReview, on_delete=models.PROTECT, related_name='events')
    event = models.CharField(max_length=40)
    actor_id = models.BigIntegerField(null=True)
    data = models.JSONField(default=dict)
    created_at = models.DateTimeField(auto_now_add=True)
