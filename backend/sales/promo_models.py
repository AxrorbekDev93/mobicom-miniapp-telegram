from core.currency import default_currency
from decimal import Decimal
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models.functions import Upper, Trim


class PromoCode(models.Model):
    currency = models.CharField(max_length=3, choices=[('UZS', 'So‘m'), ('USD', 'USD')], default=default_currency, editable=False)
    code = models.CharField('Kod', max_length=64, unique=True)
    name = models.CharField('Nomi', max_length=160)
    description = models.TextField('Izoh', blank=True)
    active = models.BooleanField('Faol', default=True)
    discount_type = models.CharField('Chegirma turi', max_length=10, choices=[('percent', 'Foiz'), ('fixed', 'Summa')])
    value = models.DecimalField('Qiymat', max_digits=14, decimal_places=2)
    maximum_discount_amount = models.DecimalField('Maksimal chegirma', max_digits=14, decimal_places=2, null=True, blank=True)
    minimum_order_amount = models.DecimalField('Minimal eligible summa', max_digits=14, decimal_places=2, null=True, blank=True)
    valid_from = models.DateTimeField('Boshlanish')
    valid_until = models.DateTimeField('Tugash')
    scope = models.CharField('Qamrov', max_length=16, default='nationwide', choices=[('nationwide', 'Respublika'), ('stores', 'Tanlangan do‘konlar')])
    stores = models.ManyToManyField('stores.Store', blank=True, verbose_name='Do‘konlar')
    audience = models.CharField('Mijozlar', max_length=16, default='all', choices=[('all', 'Hamma mijozlar'), ('customers', 'Tanlangan mijozlar')])
    customers = models.ManyToManyField('customers.Customer', blank=True, verbose_name='Tanlangan mijozlar')
    global_usage_limit = models.PositiveIntegerField('Umumiy limit', null=True, blank=True)
    per_customer_limit = models.PositiveIntegerField('Har bir mijoz limiti', null=True, blank=True)

    class Meta:
        verbose_name = 'Promokod'
        verbose_name_plural = 'Promokodlar'
        constraints = [models.UniqueConstraint(Upper(Trim('code')), name='promo_normalized_code_unique'), models.CheckConstraint(condition=models.Q(value__gt=0), name='promo_positive_value')]

    def clean(self):
        self.code = self.code.strip().upper()
        if not self.code or len(self.code) > 64:
            raise ValidationError({'code': 'Kod talab qilinadi (1–64 belgi).'})
        if self.value is not None and (not self.value.is_finite() or self.value <= 0 or (self.discount_type == 'percent' and self.value > 100)):
            raise ValidationError({'value': 'Qiymat musbat, foiz esa 100 dan oshmasligi kerak.'})
        if self.valid_from and self.valid_until and self.valid_until <= self.valid_from:
            raise ValidationError({'valid_until': 'Tugash boshlanishdan keyin bo‘lishi kerak.'})
        for field in ('maximum_discount_amount', 'minimum_order_amount'):
            value = getattr(self, field)
            if value is not None and (not value.is_finite() or value < Decimal(0)):
                raise ValidationError({field: 'Manfiy qiymat mumkin emas.'})

    def save(self, *args, **kwargs):
        self.code = self.code.strip().upper()
        self.full_clean(exclude=['stores', 'customers'])
        return super().save(*args, **kwargs)

    def __str__(self):
        return self.code


class PromoUsage(models.Model):
    promo = models.ForeignKey(PromoCode, on_delete=models.PROTECT, related_name='usages')
    customer = models.ForeignKey('customers.Customer', on_delete=models.PROTECT)
    order = models.OneToOneField('orders.Order', on_delete=models.PROTECT, related_name='promo_usage')
    discount_amount = models.DecimalField(max_digits=14, decimal_places=2)
    status = models.CharField(max_length=10, default='used', choices=[('used', 'Ishlatilgan'), ('released', 'Qaytarilgan')])
    used_at = models.DateTimeField(auto_now_add=True)
    released_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name = 'Promokod ishlatilishi'
        verbose_name_plural = 'Promokod tarixi'
