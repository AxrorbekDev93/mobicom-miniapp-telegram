from core.currency import default_currency
from django.db import models
from customers.models import Customer
from products.models import Product
from stores.models import Store


class PersonalSale(models.Model):
    currency = models.CharField(max_length=3, choices=[('UZS', 'So‘m'), ('USD', 'USD')], default=default_currency, editable=False)
    customer = models.ForeignKey(
        Customer,
        on_delete=models.CASCADE,
        related_name="personal_sales",
    )
    product = models.ForeignKey(
        Product,
        on_delete=models.CASCADE,
        related_name="personal_sales",
    )

    old_price = models.DecimalField(max_digits=18, decimal_places=6, default=0)
    new_price = models.DecimalField(max_digits=18, decimal_places=6, default=0)
    percent = models.DecimalField(max_digits=5, decimal_places=2, default=0)

    starts_at = models.DateTimeField()
    ends_at = models.DateTimeField()

    is_active = models.BooleanField(default=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "personal_sales"
        verbose_name = "Personal Sale"
        verbose_name_plural = "Personal Sales"
        unique_together = ("customer", "product", "starts_at", "ends_at")
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.customer.sap_id} | {self.product.sap_id} | {self.new_price}"


class GlobalSale(models.Model):
    currency = models.CharField(max_length=3, choices=[('UZS', 'So‘m'), ('USD', 'USD')], default=default_currency, editable=False)
    product = models.ForeignKey(
        Product,
        on_delete=models.CASCADE,
        related_name="global_sales",
    )
    store = models.ForeignKey(
        Store,
        on_delete=models.CASCADE,
        related_name="global_sales",
        null=True,
        blank=True,
    )

    old_price = models.DecimalField(max_digits=18, decimal_places=6, default=0)
    new_price = models.DecimalField(max_digits=18, decimal_places=6, default=0)
    percent = models.DecimalField(max_digits=5, decimal_places=2, default=0)

    starts_at = models.DateTimeField()
    ends_at = models.DateTimeField()

    is_active = models.BooleanField(default=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "global_sales"
        verbose_name = "Global Sale"
        verbose_name_plural = "Global Sales"
        unique_together = ("product", "store", "starts_at", "ends_at")
        ordering = ["-created_at"]

    def __str__(self):
        store_part = self.store.store_code if self.store else "ALL"
        return f"{self.product.sap_id} | {store_part} | {self.new_price}"


class OutletSale(models.Model):
    currency = models.CharField(max_length=3, choices=[('UZS', 'So‘m'), ('USD', 'USD')], default=default_currency, editable=False)
    product = models.ForeignKey("products.Product", on_delete=models.CASCADE)
    old_price = models.DecimalField(max_digits=18, decimal_places=6)
    new_price = models.DecimalField(max_digits=18, decimal_places=6)
    percent = models.DecimalField(max_digits=5, decimal_places=2)

    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"Outlet {self.product} - {self.percent}%"

from .promo_models import PromoCode, PromoUsage
