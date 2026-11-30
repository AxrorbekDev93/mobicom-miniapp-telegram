from django.db import models
from customers.models import Customer
from products.models import Product
from stores.models import Store


class Cart(models.Model):
    customer = models.OneToOneField(
        Customer,
        on_delete=models.CASCADE,
        related_name="cart",
    )
    promo_code = models.CharField(max_length=64, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "carts"
        verbose_name = "Cart"
        verbose_name_plural = "Carts"

    def __str__(self):
        return f"Cart - {self.customer.store_name}"


class CartItem(models.Model):
    SOURCE_LOCAL = "local"
    SOURCE_TASHKENT = "tashkent"

    SOURCE_CHOICES = [
        (SOURCE_LOCAL, "Local"),
        (SOURCE_TASHKENT, "Tashkent"),
    ]

    cart = models.ForeignKey(
        Cart,
        on_delete=models.CASCADE,
        related_name="items",
    )
    product = models.ForeignKey(
        Product,
        on_delete=models.CASCADE,
        related_name="cart_items",
    )
    source_type = models.CharField(
        max_length=20,
        choices=SOURCE_CHOICES,
        default=SOURCE_LOCAL,
    )

    store = models.ForeignKey(
        Store,
        on_delete=models.PROTECT,
        related_name="cart_items",
        null=True,
        blank=True,
    )

    quantity = models.PositiveIntegerField(default=1)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "cart_items"
        verbose_name = "Cart Item"
        verbose_name_plural = "Cart Items"
        unique_together = ("cart", "product", "source_type")
        ordering = ["-created_at"]

    def __str__(self):
        store_part = self.store.store_code if self.store else "-"
        return f"{self.product.name} x {self.quantity} ({self.source_type}/{store_part})"
