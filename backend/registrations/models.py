from django.db import models


class PendingRegistration(models.Model):
    STATUS_CHOICES = [
        ("pending", "Pending"),
        ("approved", "Approved"),
        ("rejected", "Rejected"),
    ]

    STEP_CHOICES = [
        ("full_name", "Full name"),
        ("phone", "Phone"),
        ("shop_address", "Shop address"),
        ("done", "Done"),
    ]

    PRICE_TYPE_CHOICES = [
        ("regular", "Regular"),
        ("global", "Global"),
        ("personal", "Personal"),
    ]

    REGION_CHOICES = [
        ("toshkent", "Toshkent"),
        ("viloyat", "Viloyat"),
        ("navoiy", "Navoiy"),
    ]

    telegram_id = models.BigIntegerField(db_index=True, unique=True)
    chat_id = models.BigIntegerField(null=True, blank=True)

    full_name = models.CharField(max_length=255, blank=True, default="")
    phone = models.CharField(max_length=50, blank=True, default="")
    shop_address = models.CharField(max_length=500, blank=True, default="")

    current_step = models.CharField(max_length=50, choices=STEP_CHOICES, default="full_name")
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default="pending")
    admin_note = models.TextField(blank=True, default="")

    assigned_store = models.ForeignKey(
        "stores.Store",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="pending_registrations",
    )
    assigned_region = models.CharField(
        max_length=255,
        choices=REGION_CHOICES,
        blank=True,
        default="",
    )
    assigned_price_type = models.CharField(
        max_length=20,
        choices=PRICE_TYPE_CHOICES,
        blank=True,
        default="",
    )
    sap_id = models.CharField(max_length=100, blank=True, default="")

    approved_at = models.DateTimeField(null=True, blank=True)
    rejected_at = models.DateTimeField(null=True, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "Pending Registration"
        verbose_name_plural = "Pending Registrations"

    def __str__(self):
        return f"{self.telegram_id} - {self.full_name or 'No name'} ({self.status})"
