from django.db import models
from django.utils import timezone

from products.models import Product


class AssortmentGlobalSettings(models.Model):
    name = models.CharField("Nomi", max_length=100, default="Standart sozlamalar")

    new_days = models.PositiveIntegerField("Sotuv ma’lumotlari shakllanishini kutish", default=30)
    risk_no_sales_days = models.PositiveIntegerField("Mahsulot sotilmasa risk toifasiga tushishi (kunda)", default=30)
    kill_no_sales_days = models.PositiveIntegerField("Mahsulot sotilmasa kill toifasiga tushishi (kunda)", default=90)
    kill_score_below = models.DecimalField("Mahsulotning bali belgilangan miqdordan past bo‘lsa killga chiqarish", max_digits=4, decimal_places=2, default=5.00)

    config_weight = models.DecimalField("Konfiguratsiya ulushi", max_digits=5, decimal_places=2, default=30.00)
    sales_weight = models.DecimalField("Sotuv ma’lumotlari ulushi", max_digits=5, decimal_places=2, default=30.00)
    margin_weight = models.DecimalField("Marja ulushi", max_digits=5, decimal_places=2, default=20.00)
    stock_weight = models.DecimalField("Qoldiq ulushi", max_digits=5, decimal_places=2, default=20.00)

    is_active = models.BooleanField("Faol", default=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Assortiment umumiy sozlamasi"
        verbose_name_plural = "Assortiment umumiy sozlamalari"

    def __str__(self):
        return self.name


class CategoryAssortmentSettings(models.Model):
    category_name = models.CharField(max_length=255, unique=True, db_index=True)

    ideal_total_sku_count = models.PositiveIntegerField(default=0)

    new_days = models.PositiveIntegerField(null=True, blank=True)
    risk_no_sales_days = models.PositiveIntegerField(null=True, blank=True)
    kill_no_sales_days = models.PositiveIntegerField(null=True, blank=True)
    kill_score_below = models.DecimalField(max_digits=4, decimal_places=2, null=True, blank=True)

    config_weight = models.DecimalField(max_digits=5, decimal_places=2, null=True, blank=True)
    sales_weight = models.DecimalField(max_digits=5, decimal_places=2, null=True, blank=True)
    margin_weight = models.DecimalField(max_digits=5, decimal_places=2, null=True, blank=True)
    stock_weight = models.DecimalField(max_digits=5, decimal_places=2, null=True, blank=True)

    active_config_fields = models.JSONField(default=list, blank=True)

    is_active = models.BooleanField("Faol", default=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Category Assortment Setting"
        verbose_name_plural = "Category Assortment Settings"

    def __str__(self):
        return self.category_name


class PriceSegment(models.Model):
    category_settings = models.ForeignKey(
        CategoryAssortmentSettings,
        on_delete=models.CASCADE,
        related_name="price_segments",
    )

    title = models.CharField(max_length=100, blank=True, default="")
    min_price = models.DecimalField(max_digits=18, decimal_places=6, default=0)
    max_price = models.DecimalField(max_digits=18, decimal_places=6, null=True, blank=True)

    ideal_sku_count = models.PositiveIntegerField(default=0)
    order = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["order", "min_price"]
        verbose_name = "Price Segment"
        verbose_name_plural = "Price Segments"

    def __str__(self):
        if self.max_price:
            return f"{self.min_price} - {self.max_price}"
        return f"{self.min_price}+"


class ProductAssortmentProfile(models.Model):
    STATUS_NEW = "new"
    STATUS_SCALE = "scale"
    STATUS_OPTIMIZE = "optimize"
    STATUS_RISK = "risk"
    STATUS_KILL = "kill"
    STATUS_CUSTOM = "custom"

    STATUS_CHOICES = [
        (STATUS_NEW, "New"),
        (STATUS_SCALE, "Scale"),
        (STATUS_OPTIMIZE, "Optimize"),
        (STATUS_RISK, "Risk"),
        (STATUS_KILL, "Kill"),
        (STATUS_CUSTOM, "Custom"),
    ]

    product = models.OneToOneField(
        Product,
        on_delete=models.CASCADE,
        related_name="assortment_profile",
    )

    config_data = models.JSONField(default=dict, blank=True)

    product_group = models.CharField(
        max_length=100,
        blank=True,
        default="",
        db_index=True,
        help_text="Masalan: AirPods, Katta naushnik, Gaming va h.k."
    )

    product_subgroup = models.CharField(
        max_length=100,
        blank=True,
        default="",
        db_index=True,
        help_text="Masalan: AirPods Pro, AirPods 2, AirPods 3, AirPods 4, AirPods Max"
    )


    config_score = models.DecimalField(max_digits=4, decimal_places=2, default=0)
    sales_score = models.DecimalField(max_digits=4, decimal_places=2, default=0)
    margin_score = models.DecimalField(max_digits=4, decimal_places=2, default=0)
    stock_score = models.DecimalField(max_digits=4, decimal_places=2, default=0)
    final_score = models.DecimalField(max_digits=4, decimal_places=2, default=0)

    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default=STATUS_NEW)
    custom_status = models.CharField(max_length=100, blank=True, default="")

    monthly_units_sold = models.PositiveIntegerField(default=0)
    monthly_sales_amount = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    sales_history = models.JSONField(default=dict, blank=True)
    margin_percent = models.DecimalField(max_digits=5, decimal_places=2, default=0)

    last_arrival_date = models.DateField(null=True, blank=True)
    last_sale_date = models.DateField(null=True, blank=True)

    ai_recommendation = models.TextField(blank=True, default="")

    manually_locked_status = models.BooleanField(default=False)
    updated_at = models.DateTimeField(auto_now=True)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        verbose_name = "Product Assortment Profile"
        verbose_name_plural = "Product Assortment Profiles"

    def __str__(self):
        return str(self.product)


class SalesMarginImport(models.Model):
    STATUS_UPLOADED = "uploaded"
    STATUS_IMPORTED = "imported"
    STATUS_FAILED = "failed"

    STATUS_CHOICES = [
        (STATUS_UPLOADED, "Uploaded"),
        (STATUS_IMPORTED, "Imported"),
        (STATUS_FAILED, "Failed"),
    ]

    file = models.FileField(upload_to="assortment/imports/")
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default=STATUS_UPLOADED)
    total_rows = models.PositiveIntegerField(default=0)
    imported_rows = models.PositiveIntegerField(default=0)
    error_log = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "Sales & Margin Import"
        verbose_name_plural = "Sales & Margin Imports"

    def __str__(self):
        return f"Import #{self.pk} - {self.status}"




# ===== CONFIG TEMPLATE =====

class ConfigTemplate(models.Model):
    category_name = models.CharField(max_length=100, db_index=True)
    product_group = models.CharField(max_length=100, blank=True, default="", db_index=True)
    product_subgroup = models.CharField(max_length=100, blank=True, default="", db_index=True)

    name = models.CharField(max_length=255)

    is_active = models.BooleanField("Faol", default=True)

    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.category_name} / {self.product_group} / {self.product_subgroup}"


class ConfigField(models.Model):
    template = models.ForeignKey(ConfigTemplate, on_delete=models.CASCADE, related_name="fields")

    name = models.CharField(max_length=100)
    weight = models.DecimalField(max_digits=5, decimal_places=2, default=1)
    include_in_score = models.BooleanField(default=True)

    order = models.PositiveIntegerField(default=0)

    def __str__(self):
        return f"{self.name} ({self.template})"


# ===== PRODUCT CONFIG =====

class ProductConfig(models.Model):
    product = models.ForeignKey("products.Product", on_delete=models.CASCADE, related_name="configs")
    field = models.ForeignKey(ConfigField, on_delete=models.CASCADE)

    value = models.CharField(max_length=255, blank=True, default="")
    score = models.DecimalField(max_digits=4, decimal_places=2, default=0)

    def __str__(self):
        return f"{self.product} - {self.field.name}"
