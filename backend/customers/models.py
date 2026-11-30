from django.db import models


class Customer(models.Model):
    STATUS_PENDING = "pending"
    STATUS_APPROVED = "approved"
    STATUS_REJECTED = "rejected"
    STATUS_BLOCKED = "blocked"

    STATUS_CHOICES = [
        (STATUS_PENDING, "Pending"),
        (STATUS_APPROVED, "Approved"),
        (STATUS_REJECTED, "Rejected"),
        (STATUS_BLOCKED, "Blocked"),
    ]

    REGION_TASHKENT = "tashkent"
    REGION_NAVOIY = "navoiy"
    REGION_VILOYAT = "viloyat"

    REGION_CHOICES = [
        (REGION_TASHKENT, "Tashkent"),
        (REGION_NAVOIY, "Navoiy"),
        (REGION_VILOYAT, "Viloyat"),
    ]

    telegram_id = models.BigIntegerField(unique=True, db_index=True)
    sap_id = models.CharField(max_length=100, unique=True, db_index=True)
    sap_name = models.CharField(max_length=255, blank=True, default="")
    smartup_id = models.CharField(max_length=100, blank=True, default="", db_index=True)
    smartup_name = models.CharField(max_length=255, blank=True, default="")

    full_name = models.CharField(max_length=255)
    phone = models.CharField(max_length=50, blank=True, default="")
    store_name = models.CharField(max_length=255)
    store_code = models.CharField(max_length=20, blank=True, default="", db_index=True)

    region = models.CharField(
        max_length=20,
        choices=REGION_CHOICES,
        default=REGION_VILOYAT,
    )

    personal_discount_percent = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        default=0,
    )

    status = models.CharField(
        max_length=20,
        choices=STATUS_CHOICES,
        default=STATUS_PENDING,
    )

    is_active = models.BooleanField(default=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    PRICE_TYPE_CHOICES = [
        ("regular", "Regular"),
        ("global", "Global"),
        ("personal", "Personal"),
    ]

    price_type = models.CharField(
        max_length=20,
        choices=PRICE_TYPE_CHOICES,
        blank=True,
        default="regular",
    )


    class Meta:
        db_table = "customers"
        ordering = ["-created_at"]
        verbose_name = "Customer"
        verbose_name_plural = "Customers"

    def __str__(self):
        return f"{self.store_name} ({self.sap_id})"


class CustomerLog(models.Model):
    ACTION_CHOICES = [
        ("created", "Created"),
        ("approved", "Approved"),
        ("store_changed", "Store changed"),
        ("region_changed", "Region changed"),
        ("price_type_changed", "Price type changed"),
        ("status_changed", "Status changed"),
        ("updated", "Updated"),
    ]

    customer = models.ForeignKey(
        "customers.Customer",
        on_delete=models.CASCADE,
        related_name="logs",
    )
    action_type = models.CharField(max_length=40, choices=ACTION_CHOICES, default="updated")
    field_name = models.CharField(max_length=100, blank=True, default="")
    old_value = models.TextField(blank=True, default="")
    new_value = models.TextField(blank=True, default="")
    note = models.TextField(blank=True, default="")
    changed_by = models.ForeignKey(
        "auth.User",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="customer_logs",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "Customer log"
        verbose_name_plural = "Customer logs"

    def __str__(self):
        return f"{self.customer_id} | {self.action_type} | {self.created_at:%Y-%m-%d %H:%M}"


class FirstPurchaseProgress(models.Model):
    """Explicit enrollment: absent rows never grant unverified legacy customers a promotion."""
    customer = models.OneToOneField(Customer, on_delete=models.PROTECT, related_name='first_purchase_progress')
    cycle_after_order_id = models.PositiveBigIntegerField(default=0, editable=False)
    initial_used_count = models.PositiveSmallIntegerField(default=0)
    used_count = models.PositiveSmallIntegerField(default=0)
    reserved_count = models.PositiveSmallIntegerField(default=0)
    initialized_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f'{self.customer.full_name} · {self.customer.sap_id}'

    class Meta:
        verbose_name = 'Mijoz progressi'
        verbose_name_plural = 'Mijozlar progressi'
        constraints = [models.CheckConstraint(condition=models.Q(used_count__gte=models.F('initial_used_count'), used_count__lte=3, reserved_count__lte=3) & models.Q(used_count__lte=3-models.F('reserved_count')), name='first_purchase_limit')]


class FirstPurchaseUsage(models.Model):
    progress = models.ForeignKey(FirstPurchaseProgress, on_delete=models.PROTECT, related_name='usages')
    order = models.OneToOneField('orders.Order', on_delete=models.PROTECT, related_name='first_purchase_usage')
    state = models.CharField(max_length=10, choices=[('reserved','Band'),('consumed','Ishlatilgan'),('released','Bekor qilingan')], default='reserved')
    purchase_number = models.PositiveSmallIntegerField(null=True, editable=False)
    discount_amount = models.DecimalField(max_digits=14, decimal_places=2)
    created_at = models.DateTimeField(auto_now_add=True)
    consumed_at = models.DateTimeField(null=True, blank=True)
    released_at = models.DateTimeField(null=True, blank=True)

    def __str__(self):
        return self.order.order_number

    class Meta:
        verbose_name = 'Chegirma qo‘llangan buyurtma'
        verbose_name_plural = 'Chegirma qo‘llangan buyurtmalar'
        constraints = [models.CheckConstraint(condition=models.Q(state__in=['reserved','consumed','released']), name='first_purchase_usage_state')]

# Separate provenance: offline history never invokes Order/loyalty lifecycle hooks.
from .offline_models import OfflinePurchase, OfflinePurchaseItem

from .ordering_models import MiniAppOrderingSettings, OrderingAllowedCustomer, TelegramStartMessageRule
from .history_identity_models import CustomerHistoryIdentity
