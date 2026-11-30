from django.db import models
from products.models import Product


class Store(models.Model):
    REGION_TASHKENT = "tashkent"
    REGION_NAVOIY = "navoiy"
    REGION_VILOYAT = "viloyat"

    REGION_CHOICES = [
        (REGION_TASHKENT, "Tashkent"),
        (REGION_NAVOIY, "Navoiy"),
        (REGION_VILOYAT, "Viloyat"),
    ]

    BROADCAST_REGION_CHOICES = [
        ('tashkent','Toshkent shahri'),('tashkent_region','Toshkent viloyati'),('andijon','Andijon'),
        ('buxoro','Buxoro'),('fargona','Farg‘ona'),('jizzax','Jizzax'),('namangan','Namangan'),
        ('navoiy','Navoiy'),('qashqadaryo','Qashqadaryo'),('samarqand','Samarqand'),
        ('sirdaryo','Sirdaryo'),('surxondaryo','Surxondaryo'),('xorazm','Xorazm'),('qoraqalpogiston','Qoraqalpog‘iston')]
    broadcast_region = models.CharField('Xabar yuborish hududi (viloyat)', max_length=24, blank=True, default='', choices=BROADCAST_REGION_CHOICES,
        help_text='Viloyatsiz do‘kon uchun bo‘sh qoldiring. Bu maydon narx guruhini o‘zgartirmaydi.')

    store_code = models.CharField(max_length=20, unique=True, db_index=True)
    store_name = models.CharField(max_length=255)
    phone = models.CharField("Telefon", max_length=50, blank=True, default="")
    working_hours = models.CharField("Ish vaqti", max_length=100, blank=True, default="")
    region = models.CharField(max_length=20, choices=REGION_CHOICES, default=REGION_VILOYAT)
    is_active = models.BooleanField(default=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "stores"
        ordering = ["store_code"]
        verbose_name = "Store"
        verbose_name_plural = "Stores"

    def __str__(self):
        return f"{self.store_code} - {self.store_name}"


class ProductStock(models.Model):
    product = models.ForeignKey(
        Product,
        on_delete=models.CASCADE,
        related_name="store_stocks",
    )
    store = models.ForeignKey(
        Store,
        on_delete=models.CASCADE,
        related_name="product_stocks",
    )
    quantity = models.IntegerField(default=0)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "product_stocks"
        verbose_name = "Product Stock"
        verbose_name_plural = "Product Stocks"
        unique_together = ("product", "store")
        ordering = ["store__store_code", "product__sap_id"]

    def __str__(self):
        return f"{self.product.sap_id} | {self.store.store_code} | {self.quantity}"


class StoreUserAccess(models.Model):
    user = models.ForeignKey(
        "auth.User",
        on_delete=models.CASCADE,
        related_name="store_accesses",
    )
    store = models.ForeignKey(
        Store,
        on_delete=models.CASCADE,
        related_name="user_accesses",
    )
    is_active = models.BooleanField(default=True)

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "store_user_accesses"
        verbose_name = "User Store Access"
        verbose_name_plural = "User Store Accesses"
        unique_together = ("user", "store")
        ordering = ["user__username", "store__store_code"]

    def __str__(self):
        return f"{self.user.username} -> {self.store.store_code} - {self.store.store_name}"
