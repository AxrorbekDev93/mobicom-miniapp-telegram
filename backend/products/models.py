from core.currency import default_currency
from django.core.validators import RegexValidator
from django.core.exceptions import ValidationError
from django.db import models


class Category(models.Model):
    product_grid_columns = models.PositiveSmallIntegerField(
        'Mahsulotlar joylashuvi', choices=[(2, '2 ustun'), (3, '3 ustun')], default=3,
        help_text='Mini App’da shu kategoriya ichidagi mahsulotlar bir qatorda nechta ko‘rsatilishi.',
    )
    parent = models.ForeignKey("self", null=True, blank=True, on_delete=models.SET_NULL, related_name="children")

    def clean(self):
        super().clean()
        seen = {self.pk} if self.pk else set()
        parent = self.parent
        depth = 0
        while parent:
            if parent.pk in seen or depth >= 20:
                raise ValidationError({"parent": "Kategoriya ierarxiyasida sikl yoki ortiqcha chuqurlik."})
            seen.add(parent.pk)
            parent = parent.parent
            depth += 1

    name = models.CharField(max_length=255, unique=True)
    slug = models.SlugField(max_length=255, unique=True)
    image = models.ImageField(upload_to='categories/', blank=True, null=True, verbose_name='Rasm')
    sort_order = models.PositiveIntegerField(default=0)
    home_sort_order = models.PositiveIntegerField(default=0, verbose_name="Bosh sahifa tartibi")
    category_sort_order = models.PositiveIntegerField(default=0, verbose_name="Kategoriya ichidagi tartib")
    is_active = models.BooleanField(default=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "categories"
        ordering = ["sort_order", "name"]
        verbose_name = "Category"
        verbose_name_plural = "Categories"
        constraints = [models.CheckConstraint(condition=models.Q(product_grid_columns__in=[2, 3]), name='category_product_grid_columns_valid')]

    def __str__(self):
        return self.name


class Product(models.Model):
    currency = models.CharField(max_length=3, choices=[('UZS', 'So‘m'), ('USD', 'USD')], default=default_currency, editable=False)

    variant_display_mode = models.CharField("Variant ko‘rinishi", max_length=20,
        choices=[("inline", "Inline variant"), ("model_matrix", "Model matrix")], default="inline")
    variant_label = models.CharField("Variant nomi / label", max_length=50, default="Model")
    variant_presentation = models.CharField("Ko‘rsatish turi", max_length=10,
        choices=[("text", "Matn"), ("color", "Rang")], default="text")

    def clean(self):
        super().clean()
        if not self.variant_label.strip():
            raise ValidationError({"variant_label": "Variant nomini kiriting."})
        if self.variant_display_mode == "model_matrix" and self.variant_presentation != "text":
            raise ValidationError({"variant_presentation": "Model matrix uchun Matn turini tanlang."})

    @property
    def variant_config(self):
        return {"display_mode": self.variant_display_mode, "label": self.variant_label,
                "presentation": self.variant_presentation}

    @property
    def has_base_price(self):
        candidates = [
            getattr(self, "price_tashkent", None),
            getattr(self, "price_navoiy", None),
            getattr(self, "price_viloyat", None),
            getattr(self, "base_price", None),
            getattr(self, "price", None),
        ]
        for value in candidates:
            try:
                if value is not None and float(value) > 0:
                    return True
            except Exception:
                pass
        return False

    @property
    def has_stock(self):
        # Real stock source: stores.ProductStock -> related_name="store_stocks"
        try:
            if self.store_stocks.filter(quantity__gt=0).exists():
                return True
        except Exception:
            pass

        # fallback fields
        for field_name in ["stock_local", "stock_tashkent", "local_stock", "tashkent_stock"]:
            value = getattr(self, field_name, None)
            try:
                if value is not None and float(value) > 0:
                    return True
            except Exception:
                pass

        return False

    @property
    def has_image(self):
        img = getattr(self, "image", None)
        if img:
            return True

        image_url = getattr(self, "image_url", None)
        if isinstance(image_url, str) and image_url.strip():
            return True

        return False

    @property
    def is_catalog_ready(self):
        return self.currency == default_currency() and self.has_base_price and self.has_stock and self.has_image

    category = models.ForeignKey(
        Category,
        on_delete=models.PROTECT,
        related_name="products",
    )

    sap_id = models.CharField(max_length=100, unique=True, db_index=True)
    name = models.CharField(max_length=255)
    description = models.TextField(blank=True, default="")
    image_url = models.URLField(blank=True, default="")
    image = models.ImageField(upload_to="products/", blank=True, null=True)

    price_tashkent = models.DecimalField(max_digits=18, decimal_places=6, default=0)
    price_navoiy = models.DecimalField(max_digits=18, decimal_places=6, default=0)
    price_viloyat = models.DecimalField(max_digits=18, decimal_places=6, default=0)
    price_tashkent_uzs = models.DecimalField(max_digits=18, decimal_places=6, null=True, blank=True, editable=False)
    price_navoiy_uzs = models.DecimalField(max_digits=18, decimal_places=6, null=True, blank=True, editable=False)
    price_viloyat_uzs = models.DecimalField(max_digits=18, decimal_places=6, null=True, blank=True, editable=False)
    dual_prices_updated_at = models.DateTimeField(null=True, blank=True, editable=False)

    outlet_old_price = models.DecimalField(max_digits=18, decimal_places=6, default=0)
    outlet_new_price = models.DecimalField(max_digits=18, decimal_places=6, default=0)
    outlet_percent = models.DecimalField(max_digits=5, decimal_places=2, default=0)

    stock_local = models.IntegerField(default=0)
    stock_tashkent = models.IntegerField(default=0)

    is_active = models.BooleanField(default=True)
    sort_order = models.PositiveIntegerField(default=0)
    home_sort_order = models.PositiveIntegerField(default=0, verbose_name="Bosh sahifa tartibi")
    category_sort_order = models.PositiveIntegerField(default=0, verbose_name="Kategoriya ichidagi tartib")

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "products"
        ordering = ["sort_order", "name"]
        verbose_name = "Product"
        verbose_name_plural = "Products"

    def __str__(self):
        return f"{self.name} ({self.sap_id})"


class ProductImageProxy(Product):
    class Meta:
        proxy = True
        verbose_name = "Product Image"
        verbose_name_plural = "Product Images"


class ProductTopSortProxy(Product):
    class Meta:
        proxy = True
        verbose_name = "TOP mahsulot tartibi"
        verbose_name_plural = "TOP mahsulotlar tartibi"


class HomeHeroBanner(models.Model):
    class Placement(models.TextChoices):
        TOP_LEFT = "top_left", "Chap yuqori"
        BOTTOM_LEFT = "bottom_left", "Chap past"
        RIGHT_LARGE = "right_large", "O‘ng katta"
        BOTTOM_WIDE = "bottom_wide", "Pastki uzun banner"

    placement = models.CharField(
        max_length=20, choices=Placement.choices, blank=True, default="",
        verbose_name="Joylashuv",
        help_text="Bo‘sh: eski banner. O‘ng katta slot barcha faol bannerlarni Tartib, so‘ng ID kamayish tartibida ko‘rsatadi. Qolgan slotlarda shu tartibdagi birinchi banner tanlanadi.",
    )
    title = models.CharField(max_length=255, blank=True, default="", verbose_name="Sarlavha")
    subtitle = models.CharField(max_length=255, blank=True, default="", verbose_name="Qisqa matn")
    image = models.ImageField(upload_to="hero/", verbose_name="Desktop rasm")
    mobile_image = models.ImageField(upload_to="hero/mobile/", blank=True, null=True, verbose_name="Mobile rasm")
    is_active = models.BooleanField(default=True, verbose_name="Faol")
    order = models.PositiveIntegerField(default=0, verbose_name="Tartib")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    destination_type = models.CharField("Bosilganda", max_length=8, default="none", choices=[("none", "Hech qayerga"), ("product", "Mahsulotga"), ("category", "Kategoriyaga"), ("frequent", "Ko‘p xarid qilganlarim")])
    destination_product = models.ForeignKey("products.Product", verbose_name="Mahsulot", null=True, blank=True, on_delete=models.PROTECT, related_name="hero_destinations")
    destination_category = models.ForeignKey("products.Category", verbose_name="Bosilganda qaysi kategoriyaga o‘tsin", null=True, blank=True, on_delete=models.PROTECT, related_name="hero_destinations")

    def clean(self):
        super().clean()
        errors = {}
        if self.destination_type == "product" and not self.destination_product_id:
            errors["destination_product"] = "Mahsulot tanlang."
        if self.destination_type == "category" and not self.destination_category_id:
            errors["destination_category"] = "Kategoriya tanlang."
        if self.destination_product_id and self.destination_type != "product":
            errors["destination_product"] = "Mahsulot tanlangan: Bosilganda → Mahsulotga tanlang yoki targetni tozalang."
        if self.destination_category_id and self.destination_type != "category":
            errors["destination_category"] = "Kategoriya tanlangan: Bosilganda → Kategoriyaga tanlang yoki targetni tozalang."
        for field in ("destination_product", "destination_category"):
            target = getattr(self, field, None)
            if target and not target.is_active:
                errors[field] = "Faol mahsulot/kategoriya tanlang."
        if errors:
            raise ValidationError(errors)

    class Meta:
        constraints = [models.CheckConstraint(condition=models.Q(destination_type__in=["none", "frequent"], destination_product__isnull=True, destination_category__isnull=True) | models.Q(destination_type="product", destination_product__isnull=False, destination_category__isnull=True) | models.Q(destination_type="category", destination_product__isnull=True, destination_category__isnull=False), name="hero_destination_valid")]
        ordering = ["order", "-id"]
        verbose_name = "Home Hero Banner"
        verbose_name_plural = "Home Hero Banners"

    def __str__(self):
        return self.title or f"Hero Banner #{self.pk}"


from django.db.models.signals import post_save
from django.dispatch import receiver




class ProductVariant(models.Model):
    parent = models.ForeignKey(
        Product,
        on_delete=models.CASCADE,
        related_name="color_variants",
        verbose_name="Asosiy mahsulot",
    )
    variant = models.ForeignKey(
        Product,
        on_delete=models.CASCADE,
        related_name="variant_of_products",
        verbose_name="Biriktirilgan mahsulot",
    )
    color_name = models.CharField("Variant nomi", max_length=50)
    color_hex = models.CharField("Rang (HEX)", max_length=7, blank=True, default="",
        validators=[RegexValidator(r"^#[0-9A-Fa-f]{6}$", "Rangni #RRGGBB shaklida kiriting.")])
    sort_order = models.PositiveIntegerField("Tartib", default=0)
    is_active = models.BooleanField("Faol", default=True)

    class Meta:
        verbose_name = "Mahsulot varianti"
        verbose_name_plural = "Mahsulot variantlari"
        ordering = ("sort_order", "id")
        unique_together = ("parent", "variant")

    def __str__(self):
        return f"{self.parent} → {self.color_name}"


class HomeShortcut(models.Model):
    title = models.CharField("Nomi", max_length=80)
    image = models.ImageField("Rasm/Icon", upload_to="home_shortcuts/", blank=True)
    category = models.ForeignKey(
        "products.Category",
        verbose_name="Kategoriya",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="home_shortcuts",
    )
    custom_url = models.CharField("Custom URL", max_length=255, blank=True, default="")
    sort_order = models.PositiveIntegerField("Tartib", default=0)
    is_active = models.BooleanField("Faol", default=True)

    is_home_category = models.BooleanField(default=False, editable=False)
    background_color = models.CharField(max_length=7, default="#3B82F6", validators=[RegexValidator(r"^#[0-9a-fA-F]{6}$", "HEX rang kiriting: #RRGGBB")])
    text_color = models.CharField(max_length=7, default="#FFFFFF", validators=[RegexValidator(r"^#[0-9a-fA-F]{6}$", "HEX rang kiriting: #RRGGBB")])

    def clean(self):
        super().clean()
        if self.is_home_category and not self.category_id:
            raise ValidationError({"category": "Kategoriya tanlang."})

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["category"], condition=models.Q(is_home_category=True), name="unique_home_category"),
        ]
        verbose_name = "Bosh sahifa shortcut"
        verbose_name_plural = "Bosh sahifa shortcutlari"
        ordering = ["sort_order", "id"]

    def __str__(self):
        return self.title


class HomeCategorySettings(models.Model):
    """Single switch for the curated homepage category block."""
    id = models.PositiveSmallIntegerField(primary_key=True, default=1, editable=False)
    enabled = models.BooleanField("Bosh sahifada kategoriyalarni ko‘rsatish", default=True)

    class Meta:
        constraints = [models.CheckConstraint(condition=models.Q(id=1), name="home_category_settings_singleton")]

    @classmethod
    def is_enabled(cls):
        value = cls.objects.filter(pk=1).values_list("enabled", flat=True).first()
        return True if value is None else value


class HomeCategory(HomeShortcut):
    class Meta:
        proxy = True
        verbose_name = "Bosh sahifa kategoriyasi"
        verbose_name_plural = "Bosh sahifa kategoriyalari"


from .visibility import AudienceVisibility


class CategorySection(AudienceVisibility):
    LAYOUT_CHOICES = [
        ("layout_1", "1 ta — uzun"),
        ("layout_2", "2 ta — uzun + kalta"),
        ("layout_3", "3 ta — katta + 2 kichik"),
        ("layout_4", "4 ta — 2 × 2"),
        ("layout_5", "5 ta — 2 + 3"),
        ("layout_6", "6 ta — 3 × 2"),
    ]

    title = models.CharField(max_length=120)
    layout_preset = models.CharField(
        max_length=20,
        choices=LAYOUT_CHOICES,
        default="layout_4",
    )
    sort_order = models.PositiveIntegerField(default=0)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ("sort_order", "id")

    def __str__(self):
        return self.title


class CategorySectionItem(models.Model):
    section = models.ForeignKey(
        CategorySection,
        on_delete=models.CASCADE,
        related_name="items",
    )
    category = models.ForeignKey(
        Category,
        on_delete=models.CASCADE,
        related_name="layout_items",
    )
    position = models.PositiveSmallIntegerField(default=1)

    class Meta:
        ordering = ("position", "id")
        constraints = [
            models.UniqueConstraint(
                fields=("section", "category"),
                name="unique_category_per_section",
            ),
            models.UniqueConstraint(
                fields=("section", "position"),
                name="unique_position_per_section",
            ),
        ]

    def __str__(self):
        return f"{self.section} — {self.category}"

from .feed_models import ProductFeedBanner, BannerCollectionItem


class CategoryWarranty(models.Model):
    category = models.ForeignKey(Category, on_delete=models.PROTECT, related_name="warranty_rules", verbose_name="Mahsulot guruhi")
    period = models.CharField("Kafolat muddati", max_length=255, blank=True, default="")
    return_condition = models.TextField("Qaytarish/kafolat sharti", blank=True, default="")
    note = models.TextField("Qo‘shimcha izoh", blank=True, default="")
    is_active = models.BooleanField("Faol", default=True)
    updated_at = models.DateTimeField("Oxirgi o‘zgarish", auto_now=True)

    class Meta:
        verbose_name = "Kafolat muddati"
        verbose_name_plural = "Kafolat muddati"
        ordering = ["category__name", "-id"]
        constraints = [models.UniqueConstraint(fields=["category"], condition=models.Q(is_active=True), name="one_active_warranty_per_category")]

    def __str__(self):
        return str(self.category)

from .home_promotion_models import HomePromotion, HomePromotionSettings

from .campaign_models import CampaignCategory, CampaignProduct, CampaignVisualGroup, CampaignGroupProduct

from .fixed_price_models import FixedProductPrice
