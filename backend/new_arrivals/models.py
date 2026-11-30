from django.conf import settings
from django.db import models

from products.models import Product


class NewArrival(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending", "Kutilmoqda"
        ACTIVE = "active", "Aktiv"
        EXPIRED = "expired", "Tugagan"

    product = models.ForeignKey(
        Product,
        on_delete=models.CASCADE,
        related_name="new_arrivals",
        verbose_name="Mahsulot",
        null=True,
        blank=True,
    )
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.PENDING)
    start_date = models.DateField()
    end_date = models.DateField(null=True, blank=True)
    note = models.CharField(max_length=255, blank=True)

    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="created_new_arrivals",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("-created_at",)
        verbose_name = "Yangilik"
        verbose_name_plural = "Yangiliklar"

    def __str__(self):
        return f"{self.product.sap_id} - {self.product.name}"


class NewArrivalHomeSettings(models.Model):
    id = models.PositiveSmallIntegerField(primary_key=True, default=1, editable=False)
    enabled = models.BooleanField("Bosh ekranda ko‘k «Yangi mahsulotlar» bo‘limini ko‘rsatish", default=True)

    class Meta:
        verbose_name = "Yangi mahsulotlar — bosh ekran sozlamasi"
        constraints = [models.CheckConstraint(condition=models.Q(id=1), name="new_arrival_home_singleton")]

    @classmethod
    def is_enabled(cls):
        value = cls.objects.filter(pk=1).values_list("enabled", flat=True).first()
        return True if value is None else value
