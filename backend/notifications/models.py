from stores.models import Store
from django.db import models
from django.utils import timezone

# Create your models here.

def _validate_webapp_destination(self):
    from django.core.exceptions import ValidationError
    if self.webapp_destination != 'product': self.webapp_product = None
    if self.webapp_destination != 'category': self.webapp_category = None
    if self.webapp_destination != 'collection': self.webapp_collection = None
    if not self.include_webapp_button: return
    if self.webapp_destination == 'collection':
        from products.feed_api import eligible
        if not self.webapp_collection_id or not eligible().filter(pk=self.webapp_collection_id,destination_type='collection',collection_items__isnull=False).exists():
            raise ValidationError('Faol va mahsulotlari bor maxsus to‘plamni tanlang.')
    field = {'product':'webapp_product','category':'webapp_category'}.get(self.webapp_destination)
    if field:
        target = getattr(self, field, None)
        if not target or not target.is_active:
            raise ValidationError('Faol mahsulot yoki kategoriyani tanlang.')
        if field == 'webapp_product':
            from registrations.deep_links import normalize_target
            if not normalize_target('product_' + target.sap_id):
                raise ValidationError({field:'Ushbu mahsulot SAP IDsi Mini App havolasi uchun mos emas.'})





class SaleGroup(models.Model):
    store = models.OneToOneField(
        Store,
        on_delete=models.CASCADE,
        related_name="sale_group",
        verbose_name="Do'kon"
    )
    name = models.CharField(max_length=255, verbose_name="Nomi")
    group_id = models.CharField(max_length=64, verbose_name="Telegram Group ID")
    is_active = models.BooleanField(default=True, verbose_name="Aktiv")

    new_topic_id = models.CharField(max_length=64, blank=True, default="", verbose_name="NEW topic ID")
    confirmed_topic_id = models.CharField(max_length=64, blank=True, default="", verbose_name="CONFIRMED topic ID")
    processing_topic_id = models.CharField(max_length=64, blank=True, default="", verbose_name="PROCESSING topic ID")
    shipped_topic_id = models.CharField(max_length=64, blank=True, default="", verbose_name="SHIPPED topic ID")
    completed_topic_id = models.CharField(max_length=64, blank=True, default="", verbose_name="COMPLETED topic ID")
    cancelled_topic_id = models.CharField(max_length=64, blank=True, default="", verbose_name="CANCELLED topic ID")

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Sale Group"
        verbose_name_plural = "Sale Groups"
        ordering = ["store"]

    def __str__(self):
        return f"{self.name} ({self.store})"

    def get_topic_id_for_status(self, status_name: str) -> str:
        mapping = {
            "new": self.new_topic_id,
            "confirmed": self.confirmed_topic_id,
            "processing": self.processing_topic_id,
            "shipped": self.shipped_topic_id,
            "completed": self.completed_topic_id,
            "cancelled": self.cancelled_topic_id,
        }
        return mapping.get(status_name, "") or ""


class BroadcastMessage(models.Model):
    STATUS_CHOICES = [
        ('queued', 'Queued'),
        ("draft", "Draft"),
        ("sending", "Sending"),
        ("sent", "Sent"),
        ("failed", "Failed"),
    ]

    title = models.CharField(max_length=255)
    message = models.TextField()
    image = models.ImageField(upload_to='broadcast_images/', null=True, blank=True)

    cart_filter = models.CharField(max_length=12, default='all', choices=[('all','Savat bo‘yicha cheklov yo‘q'),('nonempty','Faqat savatida mahsulot borlar'),('empty','Savatida mahsulot borlarni chiqarish')])
    target_all = models.BooleanField(default=True)
    target_active = models.BooleanField(default=False)
    target_has_orders = models.BooleanField(default=False)

    region = models.CharField(max_length=100, blank=True, null=True)
    store_code = models.CharField(max_length=50, blank=True, null=True)

    include_webapp_button = models.BooleanField(default=False)
    webapp_destination = models.CharField('Tugma bosilganda', max_length=10, default='home', choices=[('home','Mini App bosh sahifasi'),('category','Aniq kategoriya'),('product','Aniq mahsulot'),('collection','Maxsus mahsulotlar to‘plami')])
    webapp_collection = models.ForeignKey('products.ProductFeedBanner', verbose_name='Maxsus to‘plam', null=True, blank=True, on_delete=models.SET_NULL, related_name='broadcast_buttons')
    webapp_category = models.ForeignKey('products.Category', verbose_name='Kategoriya', null=True, blank=True, on_delete=models.SET_NULL, related_name='broadcast_buttons')
    webapp_product = models.ForeignKey('products.Product', verbose_name='Mahsulot', null=True, blank=True, on_delete=models.SET_NULL, related_name='broadcast_buttons')


    customer = models.ForeignKey("customers.Customer", null=True, blank=True, on_delete=models.SET_NULL)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default="draft")
    created_at = models.DateTimeField(auto_now_add=True)
    sent_at = models.DateTimeField(blank=True, null=True)

    def clean(self):
        super().clean()
        _validate_webapp_destination(self)

    def __str__(self):
        return self.title


class BroadcastLog(models.Model):
    broadcast = models.ForeignKey(BroadcastMessage, on_delete=models.CASCADE, related_name="logs")
    telegram_id = models.BigIntegerField()

    status = models.CharField(max_length=20, default="pending")
    error = models.TextField(blank=True, null=True)

    sent_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.broadcast_id} - {self.telegram_id} - {self.status}"


class DirectMessage(models.Model):
    customer = models.ForeignKey("customers.Customer", on_delete=models.CASCADE)
    message = models.TextField()
    image = models.ImageField(upload_to='broadcast_images/', null=True, blank=True)

    include_webapp_button = models.BooleanField(default=False)
    webapp_destination = models.CharField('Tugma bosilganda', max_length=10, default='home', choices=[('home','Mini App bosh sahifasi'),('category','Aniq kategoriya'),('product','Aniq mahsulot'),('collection','Maxsus mahsulotlar to‘plami')])
    webapp_collection = models.ForeignKey('products.ProductFeedBanner', verbose_name='Maxsus to‘plam', null=True, blank=True, on_delete=models.SET_NULL, related_name='direct_buttons')
    webapp_category = models.ForeignKey('products.Category', verbose_name='Kategoriya', null=True, blank=True, on_delete=models.SET_NULL, related_name='direct_buttons')
    webapp_product = models.ForeignKey('products.Product', verbose_name='Mahsulot', null=True, blank=True, on_delete=models.SET_NULL, related_name='direct_buttons')




    status = models.CharField(max_length=20, default="draft")
    sent_at = models.DateTimeField(null=True, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)

    def clean(self):
        super().clean()
        _validate_webapp_destination(self)

    def __str__(self):
        return f"Direct -> {self.customer}"


class OrderTelegramMessage(models.Model):
    order = models.OneToOneField(
        "orders.Order",
        on_delete=models.CASCADE,
        related_name="sale_group_telegram_message",
    )
    chat_id = models.CharField(max_length=64)
    topic_id = models.CharField(max_length=64, blank=True, default="")
    message_id = models.BigIntegerField()
    deletion_check_at = models.DateTimeField(default=timezone.now, null=True, db_index=True)
    order_status = models.CharField(max_length=32, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"{self.order_id} -> {self.chat_id}/{self.message_id}"

class OrderNotificationJob(models.Model):
    """Durable intent committed in the same transaction as the new order."""
    order = models.OneToOneField('orders.Order', on_delete=models.CASCADE, related_name='notification_job')
    group_state = models.CharField(max_length=16, default='pending')
    private_state = models.CharField(max_length=16, default='pending')
    group_attempts = models.PositiveIntegerField(default=0)
    private_attempts = models.PositiveIntegerField(default=0)
    private_message_id = models.BigIntegerField(null=True, blank=True)
    group_sent_at = models.DateTimeField(null=True, blank=True)
    private_sent_at = models.DateTimeField(null=True, blank=True)
    next_attempt_at = models.DateTimeField(default=timezone.now, db_index=True)
    done = models.BooleanField(default=False, db_index=True)
    last_error = models.CharField(max_length=80, blank=True, default='')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    class Meta:
        ordering = ['created_at','pk']
        verbose_name = 'Buyurtma xabar navbati'
        verbose_name_plural = 'Buyurtma xabar navbati'
