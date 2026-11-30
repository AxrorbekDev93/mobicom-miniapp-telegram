from django.db import models
from core.currency import default_currency
from customers.models import Customer


class Order(models.Model):
    currency = models.CharField(max_length=3, choices=[('UZS', 'So‘m'), ('USD', 'USD')], default=default_currency, editable=False)
    STATUS_NEW = "new"
    STATUS_CONFIRMED = "confirmed"
    STATUS_PROCESSING = "processing"
    STATUS_SHIPPED = "shipped"
    STATUS_COMPLETED = "completed"
    STATUS_CANCELLED = "cancelled"

    STATUS_CHOICES = [
        (STATUS_NEW, "Yangi"),
        (STATUS_CONFIRMED, "Tasdiqlangan"),
        (STATUS_PROCESSING, "Jarayonda"),
        (STATUS_SHIPPED, "Yuborilgan"),
        (STATUS_COMPLETED, "Yakunlangan"),
        (STATUS_CANCELLED, "Bekor qilingan"),
    ]

    customer = models.ForeignKey(
        Customer,
        on_delete=models.PROTECT,
        related_name="orders",
    )
    order_number = models.CharField(max_length=50, unique=True, db_index=True)
    status = models.CharField(
        max_length=20,
        choices=STATUS_CHOICES,
        default=STATUS_NEW,
    )
    smartup_restore_hold = models.BooleanField(default=False, editable=False, db_index=True)
    archived_at = models.DateTimeField('Arxivlangan vaqt', null=True, blank=True, editable=False, db_index=True)
    discount_breakdown = models.JSONField(default=dict, blank=True, editable=False)
    total_qty = models.PositiveIntegerField(default=0)
    total_amount = models.DecimalField(max_digits=14, decimal_places=2, default=0)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "orders"
        ordering = ["-created_at"]
        verbose_name = "Order"
        verbose_name_plural = "Orders"

    def clean(self):
        super().clean()
        if self.pk:
            from customers.models import FirstPurchaseUsage
            from django.core.exceptions import ValidationError
            from loyalty.models import OrderCashback
            if self.status != self.STATUS_CANCELLED and Order.objects.filter(pk=self.pk,status=self.STATUS_CANCELLED).exists() :
                raise ValidationError({'status':'Bekor qilingan buyurtmani faqat maxsus tiklash amali orqali ochish mumkin.'})
            if self.status == self.STATUS_CANCELLED:
                from loyalty.services import validate_cancellation
                try:
                    validate_cancellation(self)
                except ValueError as exc:
                    raise ValidationError({'status': str(exc)}) from exc
            if FirstPurchaseUsage.objects.filter(order_id=self.pk, state='released').exists() and self.status != self.STATUS_CANCELLED:
                raise ValidationError({'status': 'Bekor qilingan promo buyurtmani qayta ochib bo‘lmaydi. Yangi buyurtma yarating.'})

    def save(self, *args, **kwargs):
        if not self.pk:
            return super().save(*args, **kwargs)
        from django.db import transaction
        from customers.first_purchases import settle_order
        with transaction.atomic():
            # Same lock order as checkout; covers admin saves as well as API services.
            Customer.objects.select_for_update().get(pk=self.customer_id)
            previous = Order.objects.select_for_update().get(pk=self.pk)
            from loyalty.models import OrderCashback
            if previous.status == self.STATUS_CANCELLED and self.status != self.STATUS_CANCELLED :
                raise ValueError("Bekor qilingan buyurtmani faqat maxsus tiklash amali orqali ochish mumkin.")
            result = super().save(*args, **kwargs)
            if kwargs.get('update_fields') is None or 'status' in kwargs['update_fields']:
                settle_order(self)
                from loyalty.services import settle_order as settle_cashback
                settle_cashback(self)
                from sales.promo import release as release_promo
                release_promo(self)
            return result

    def __str__(self):
        return f"{self.order_number} - {self.customer.store_name}"


class OrderItem(models.Model):
    SOURCE_LOCAL = "local"
    SOURCE_TASHKENT = "tashkent"

    SOURCE_CHOICES = [
        (SOURCE_LOCAL, "Local"),
        (SOURCE_TASHKENT, "Tashkent"),
    ]

    order = models.ForeignKey(
        Order,
        on_delete=models.CASCADE,
        related_name="items",
    )

    product_sap_id = models.CharField(max_length=100, db_index=True)
    product_name = models.CharField(max_length=255)

    source_type = models.CharField(
        max_length=20,
        choices=SOURCE_CHOICES,
    )

    store_code = models.CharField(max_length=20, blank=True, default="", db_index=True)
    store_name = models.CharField(max_length=255, blank=True, default="")
    # Immutable physical inventory origin; legacy blank rows restore to store_code.
    stock_store_code = models.CharField(max_length=20, blank=True, default="")

    quantity = models.PositiveIntegerField(default=1)

    price_type = models.CharField(max_length=20, default="regular")
    base_price = models.DecimalField(max_digits=18, decimal_places=6, default=0)
    final_price = models.DecimalField(max_digits=18, decimal_places=6, default=0)
    discount_percent = models.DecimalField(max_digits=5, decimal_places=2, default=0)

    line_total = models.DecimalField(max_digits=14, decimal_places=2, default=0)

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "order_items"
        verbose_name = "Order Item"
        verbose_name_plural = "Order Items"

    def __str__(self):
        return f"{self.product_name} x {self.quantity}"


class OrderKanban(Order):
    class Meta:
        proxy = True
        verbose_name = "Kanban"
        verbose_name_plural = "Kanban"


class SmartupOrderSync(models.Model):
    STATUS_PENDING = "pending"
    STATUS_PROCESSING = "processing"
    STATUS_SUCCESS = "success"
    STATUS_FAILED = "failed"

    STATUS_CHOICES = [
        (STATUS_PENDING, "Pending"),
        (STATUS_PROCESSING, "Processing"),
        (STATUS_SUCCESS, "Success"),
        (STATUS_FAILED, "Failed"),
    ]

    order = models.OneToOneField(
        Order,
        on_delete=models.CASCADE,
        related_name="smartup_sync",
    )

    status = models.CharField(
        max_length=20,
        choices=STATUS_CHOICES,
        default=STATUS_PENDING,
        db_index=True,
    )

    attempts = models.PositiveIntegerField(default=0)

    smartup_deal_id = models.CharField(
        max_length=100,
        blank=True,
        default="",
        db_index=True,
    )

    last_error = models.TextField(blank=True, default="")
    last_attempt_at = models.DateTimeField(null=True, blank=True)
    synced_at = models.DateTimeField(null=True, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "smartup_order_sync"
        ordering = ["-created_at"]
        verbose_name = "Smartup Order Sync"
        verbose_name_plural = "Smartup Order Sync"

    def __str__(self):
        return f"{self.order.order_number} — {self.status}"


class OrderManagerAccess(models.Model):
    customer = models.OneToOneField('customers.Customer', on_delete=models.CASCADE)
    is_active = models.BooleanField(default=True)
    class Meta:
        verbose_name = 'Mini App buyurtma boshqaruvchisi'
        verbose_name_plural = 'Mini App buyurtma boshqaruvchilari'


class OrderTransfer(models.Model):
    original = models.OneToOneField(Order, on_delete=models.PROTECT, related_name='transfer_out')
    replacement = models.OneToOneField(Order, on_delete=models.PROTECT, related_name='transfer_in')
    actor = models.ForeignKey('customers.Customer', on_delete=models.PROTECT)
    from_customer_id_snapshot = models.PositiveBigIntegerField()
    to_customer_id_snapshot = models.PositiveBigIntegerField()
    destination_store_code = models.CharField(max_length=20)
    note = models.CharField(max_length=500)
    created_at = models.DateTimeField(auto_now_add=True)
    message_cleaned = models.BooleanField(default=False)
    class Meta:
        verbose_name = 'Buyurtma o‘tkazish tarixi'
        verbose_name_plural = 'Buyurtma o‘tkazish tarixi'

from .restoration_models import OrderCancellationReceipt, OrderRestoration, StockImportEvidence, RestoredStockReservation  # noqa: E402,F401



class OrderReassignment(models.Model):
    order = models.ForeignKey(Order, on_delete=models.PROTECT, related_name='reassignments')
    actor = models.ForeignKey('customers.Customer', on_delete=models.PROTECT)
    request_key = models.UUIDField(unique=True)
    from_customer_id_snapshot = models.PositiveBigIntegerField()
    to_customer_id_snapshot = models.PositiveBigIntegerField()
    destination_store_code = models.CharField(max_length=20)
    note = models.CharField(max_length=500)
    before = models.JSONField(default=dict)
    after = models.JSONField(default=dict)
    message_cleaned = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    class Meta:
        verbose_name = 'Buyurtmani o‘zgartirmay o‘tkazish'
        verbose_name_plural = 'Buyurtmani o‘zgartirmay o‘tkazish tarixi'
