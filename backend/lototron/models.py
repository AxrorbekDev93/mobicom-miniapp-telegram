from .currency import coupon_value
from core.currency import default_currency
from django.conf import settings
from django.db import models
from django.core.validators import MinValueValidator




class LototronCustomer(models.Model):
    full_name = models.CharField(
        max_length=255,
        db_index=True,
    )

    phone = models.CharField(
        max_length=50,
        blank=True,
        default="",
        db_index=True,
    )

    workplace = models.CharField(
        max_length=255,
        blank=True,
        default="",
        db_index=True,
    )

    store_name = models.CharField(
        max_length=255,
        blank=True,
        default="",
        db_index=True,
    )

    external_id = models.CharField(
        max_length=100,
        blank=True,
        default="",
        db_index=True,
    )

    is_active = models.BooleanField(
        default=True,
        db_index=True,
    )

    created_at = models.DateTimeField(
        auto_now_add=True,
    )

    updated_at = models.DateTimeField(
        auto_now=True,
    )

    class Meta:
        db_table = "lototron_customers"
        ordering = ["full_name"]

    def __str__(self):
        if self.store_name:
            return f"{self.full_name} — {self.store_name}"
        return self.full_name


class CouponTransaction(models.Model):
    currency = models.CharField(max_length=3,default=default_currency,editable=False)
    COUPON_VALUE = 2_000_000

    lototron_customer = models.ForeignKey(
        LototronCustomer,
        on_delete=models.PROTECT,
        related_name="coupon_transactions",
    )

    coupon_count = models.PositiveIntegerField(
        validators=[MinValueValidator(1)],
    )

    # Operatsiya paytidagi qiymatni saqlaymiz.
    # Keyinchalik 1 kupon qiymati o'zgarsa, eski statistika buzilmaydi.
    coupon_value = models.DecimalField(max_digits=18,decimal_places=2,
        default=coupon_value,
    )

    total_amount = models.DecimalField(max_digits=18,decimal_places=2,
        editable=False,
    )

    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="lototron_transactions",
    )

    note = models.CharField(
        max_length=255,
        blank=True,
        default="",
    )

    created_at = models.DateTimeField(
        auto_now_add=True,
        db_index=True,
    )

    def save(self, *args, **kwargs):
        self.total_amount = self.coupon_count * self.coupon_value
        super().save(*args, **kwargs)

    class Meta:
        db_table = "lototron_coupon_transactions"
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["lototron_customer", "created_at"]),
        ]

    def __str__(self):
        return (
            f"{self.lototron_customer.full_name} | "
            f"{self.coupon_count} kupon | "
            f"{self.total_amount:,}"
        )
