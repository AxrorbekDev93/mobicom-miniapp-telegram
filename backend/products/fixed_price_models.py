"""Explicit Excel price authority; independent of Smartup's recurring imports."""
from django.db import models
from django.utils import timezone


class FixedProductPrice(models.Model):
    product = models.OneToOneField('products.Product', on_delete=models.CASCADE, related_name='fixed_price')
    is_active = models.BooleanField(default=True)
    regular_usd = models.DecimalField(max_digits=18, decimal_places=6)
    sale_usd = models.DecimalField(max_digits=18, decimal_places=6)
    regular_uzs = models.DecimalField(max_digits=18, decimal_places=6)
    sale_uzs = models.DecimalField(max_digits=18, decimal_places=6)
    percent = models.DecimalField(max_digits=5, decimal_places=2)
    source_filename = models.CharField(max_length=255)
    source_sha256 = models.CharField(max_length=64)
    source_row = models.PositiveIntegerField()
    imported_at = models.DateTimeField(default=timezone.now)

    class Meta:
        db_table = 'fixed_product_prices'
        verbose_name = 'Himoyalangan Excel narxi'
        verbose_name_plural = 'Himoyalangan Excel narxlari'
        constraints = [models.CheckConstraint(condition=(
            models.Q(regular_usd__gt=0, sale_usd__gt=0, sale_usd__lte=models.F('regular_usd'))
            & models.Q(regular_uzs__gt=0, sale_uzs__gt=0, sale_uzs__lte=models.F('regular_uzs'))
            & models.Q(percent__gte=0, percent__lte=100)), name='fixed_price_valid_amounts')]

    def __str__(self):
        return f'{self.product.sap_id}: {self.sale_usd} USD'
