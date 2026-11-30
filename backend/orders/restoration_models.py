from django.conf import settings
from django.db import models


class OrderCancellationReceipt(models.Model):
    """Proof that canonical cancellation returned inventory for this revision."""
    order = models.ForeignKey('orders.Order', on_delete=models.PROTECT)
    cancelled_version = models.DateTimeField()
    fingerprint = models.CharField(max_length=64)
    stocks = models.JSONField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['order', 'cancelled_version'], name='order_cancel_receipt_revision')]


class OrderRestoration(models.Model):
    request_id = models.UUIDField(primary_key=True, editable=False)
    order = models.ForeignKey('orders.Order', on_delete=models.PROTECT, related_name='restorations')
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    reason = models.TextField()
    cancelled_version = models.DateTimeField()
    sync_evidence = models.JSONField(default=dict)
    financial_evidence = models.JSONField(default=dict)
    inventory_evidence = models.JSONField(default=dict)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['order', 'cancelled_version'], name='order_restore_once_per_revision')]


class StockImportEvidence(models.Model):
    """Absolute stock baseline written atomically by the real stock importer."""
    stock = models.OneToOneField('stores.ProductStock', on_delete=models.CASCADE, related_name='import_evidence')
    import_log = models.ForeignKey('imports.ExcelImportLog', on_delete=models.PROTECT)
    imported_quantity = models.IntegerField()
    stock_updated_at = models.DateTimeField()
    file_sha256 = models.CharField(max_length=64)
    recorded_at = models.DateTimeField(auto_now=True)


class RestoredStockReservation(models.Model):
    """Overlay restored orders on later absolute imports without remote writes."""
    order = models.ForeignKey('orders.Order', on_delete=models.PROTECT)
    stock = models.ForeignKey('stores.ProductStock', on_delete=models.CASCADE)
    quantity = models.PositiveIntegerField()

    class Meta:
        constraints = [models.UniqueConstraint(fields=['order', 'stock'], name='restored_order_stock_once')]
