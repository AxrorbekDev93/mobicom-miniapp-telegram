from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator, MaxValueValidator
from django.db import models
from django.utils import timezone


def portrait_image(value):
    try:
        from PIL import Image
        value.open('rb')
        image = Image.open(value)
        image.verify()
        value.seek(0)
    except ValidationError:
        raise
    except Exception:
        raise ValidationError('Rasmni o‘qib bo‘lmadi.') from None


class EntryPromotion(models.Model):
    name = models.CharField(max_length=200)
    image = models.ImageField(upload_to='entry_promotions/', validators=[portrait_image], help_text='Tavsiya etilgan o‘lcham: 1080 × 1920 px (9:16)')
    is_active = models.BooleanField(default=False)
    archived_at = models.DateTimeField('O‘chirilgan vaqt', null=True, blank=True, editable=False, db_index=True)
    starts_at = models.DateTimeField(default=timezone.now)
    ends_at = models.DateTimeField()
    display_seconds = models.PositiveSmallIntegerField(default=5, validators=[MinValueValidator(1), MaxValueValidator(60)])
    daily_impression_limit = models.PositiveIntegerField(default=1, validators=[MinValueValidator(0)], verbose_name='Bir foydalanuvchiga kuniga ko‘rsatish', help_text='Bir foydalanuvchiga ushbu reklama bir kalendar kunida maksimal necha marta ko‘rsatilishini belgilaydi. 0 — cheklanmagan.')
    cta_text = models.CharField(max_length=80, default='Xarid qilish')
    destination_type = models.CharField(max_length=10, choices=[('product', 'Product'), ('category', 'Category')])
    product = models.ForeignKey('products.Product', null=True, blank=True, on_delete=models.PROTECT)
    category = models.ForeignKey('products.Category', null=True, blank=True, on_delete=models.PROTECT)
    priority = models.IntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'Kirish reklamasi'
        verbose_name_plural = 'Kirish reklamalari'
        ordering = ['-priority', '-id']
        indexes = [models.Index(fields=['is_active', 'starts_at', 'ends_at'], name='entry_active_schedule')]
        constraints = [
            models.CheckConstraint(condition=models.Q(ends_at__gt=models.F('starts_at')), name='entry_schedule_valid'),
            models.CheckConstraint(condition=models.Q(display_seconds__gte=1, display_seconds__lte=60), name='entry_seconds_valid'),
            models.CheckConstraint(condition=(models.Q(destination_type='product', product__isnull=False, category__isnull=True) | models.Q(destination_type='category', category__isnull=False, product__isnull=True)), name='entry_destination_valid'),
        ]

    def __str__(self):
        return self.name

    def clean(self):
        errors = {}
        if self.starts_at and self.ends_at and self.ends_at <= self.starts_at:
            errors['ends_at'] = 'Tugash vaqti boshlanishdan keyin bo‘lishi kerak.'
        if self.destination_type == 'product':
            if not self.product_id or self.category_id: errors['product'] = 'Faqat Product tanlang.'
            elif not self.product.is_active: errors['product'] = 'Product faol emas.'
        elif self.destination_type == 'category':
            if not self.category_id or self.product_id: errors['category'] = 'Faqat Category tanlang.'
            elif not self.category.is_active: errors['category'] = 'Category faol emas.'
        if self.pk:
            old = type(self).objects.get(pk=self.pk)
            if (old.destination_type, old.product_id, old.category_id) != (self.destination_type, self.product_id, self.category_id) and self.entry_events.exists():
                errors['destination_type'] = 'Tarix mavjud: boshqa target uchun yangi reklama yarating.'
        if errors: raise ValidationError(errors)


class CartPromotionAllocation(models.Model):
    cart_item = models.ForeignKey('cart.CartItem', on_delete=models.CASCADE, related_name='promotion_allocations')
    click = models.ForeignKey('tracking.MiniAppEvent', on_delete=models.PROTECT, related_name='cart_allocations')
    quantity = models.PositiveIntegerField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['cart_item', 'click'], name='entry_cart_click_unique'), models.CheckConstraint(condition=models.Q(quantity__gt=0), name='entry_cart_qty_positive')]


class OrderPromotionAllocation(models.Model):
    order_item = models.ForeignKey('orders.OrderItem', on_delete=models.PROTECT, related_name='promotion_allocations')
    click = models.ForeignKey('tracking.MiniAppEvent', on_delete=models.PROTECT, related_name='order_allocations')
    quantity = models.PositiveIntegerField()
    revenue = models.DecimalField(max_digits=14, decimal_places=2)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['order_item', 'click'], name='entry_order_click_unique'), models.CheckConstraint(condition=models.Q(quantity__gt=0), name='entry_order_qty_positive')]
