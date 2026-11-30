from django.conf import settings
from django.db import models
from .start_messages import validate_template
from core.ordering import START_MESSAGE

class MiniAppOrderingSettings(models.Model):
    id = models.PositiveSmallIntegerField(primary_key=True, default=1, editable=False)
    start_maintenance_message = models.TextField('Buyurtma yopiq paytdagi /start xabari', default=START_MESSAGE, validators=[validate_template], max_length=3000)
    ordering_enabled = models.BooleanField('Buyurtma berishga ruxsat', default=False)
    updated_at = models.DateTimeField(auto_now=True)
    updated_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, editable=False)
    class Meta:
        verbose_name = 'Buyurtma berish sozlamalari'
        verbose_name_plural = 'Buyurtma berish sozlamalari'
        constraints = [models.CheckConstraint(condition=models.Q(id=1), name='ordering_settings_singleton')]
    def __str__(self):
        return 'Yoqilgan' if self.ordering_enabled else 'To‘xtatilgan'

class OrderingAllowedCustomer(models.Model):
    customer = models.OneToOneField('customers.Customer', verbose_name='Mijoz', on_delete=models.CASCADE)
    created_at = models.DateTimeField(auto_now_add=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, editable=False)
    class Meta:
        verbose_name = 'Buyurtma bera oladigan istisno mijoz'
        verbose_name_plural = 'Buyurtma bera oladigan istisno mijozlar'
    def __str__(self):
        return str(self.customer)

class TelegramStartMessageRule(models.Model):
    class Condition(models.TextChoices):
        FIRST_PURCHASE = 'first_purchase_remaining', 'Birinchi 3 xarid chegirmasi qolgan'
        DEFAULT = 'default', 'Default / boshqa rule mos kelmasa'
    name = models.CharField('Nomi', max_length=150)
    priority = models.PositiveIntegerField('Prioritet', default=10, help_text='Kichik raqam birinchi tekshiriladi.')
    condition_type = models.CharField('Shart', max_length=40, choices=Condition.choices)
    message_template = models.TextField('Matn', max_length=3000, validators=[validate_template], help_text='Mavjud parametrlar: [Ism] — mijoz ismi; [Qoldi] — hozir foydalanish mumkin bo‘lgan imkoniyatlar; [ChegirmaFoizi] — chegirma foizi.')
    is_active = models.BooleanField('Faol', default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name='+', editable=False)
    updated_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name='+', editable=False)
    class Meta:
        ordering = ('priority', 'id')
        verbose_name = 'Start xabari'
        verbose_name_plural = 'Start xabarlari'
    def __str__(self):
        return self.name
