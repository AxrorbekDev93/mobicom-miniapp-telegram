import uuid
from decimal import Decimal
from django.db import models
from core.currency import default_currency
from django.db.models import Q
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator, MaxValueValidator

class CashbackPolicy(models.Model):
    product=models.ForeignKey('products.Product',on_delete=models.PROTECT,verbose_name='Mahsulot')
    scope=models.CharField('Qamrov',max_length=12,choices=[('nationwide','Respublika'),('store','Do‘kon')])
    store=models.ForeignKey('stores.Store',null=True,blank=True,on_delete=models.PROTECT,verbose_name='Do‘kon')
    percent=models.DecimalField('Cashback foizi',max_digits=5,decimal_places=2,validators=[MinValueValidator(0),MaxValueValidator(100)])
    is_active=models.BooleanField('Faol',default=True)
    valid_from=models.DateTimeField('Boshlanish',null=True,blank=True)
    valid_to=models.DateTimeField('Tugash',null=True,blank=True)
    created_at=models.DateTimeField(auto_now_add=True)
    updated_at=models.DateTimeField(auto_now=True)
    class Meta:
        verbose_name=verbose_name_plural='Cashback siyosati'
        constraints=[
            models.CheckConstraint(condition=Q(percent__gte=0,percent__lte=100),name='cashback_percent_range'),
            models.CheckConstraint(condition=Q(scope='nationwide',store__isnull=True)|Q(scope='store',store__isnull=False),name='cashback_scope_valid'),
            models.CheckConstraint(condition=Q(valid_from__isnull=True)|Q(valid_to__isnull=True)|Q(valid_to__gt=models.F('valid_from')),name='cashback_dates_valid'),
            models.UniqueConstraint(fields=['product'],condition=Q(scope='nationwide',is_active=True),name='cashback_unique_nationwide'),
            models.UniqueConstraint(fields=['product','store'],condition=Q(scope='store',is_active=True),name='cashback_unique_store'),
        ]
    def clean(self):
        super().clean()
        if self.scope=='nationwide' and self.store_id:raise ValidationError({'store':'Respublika siyosatida do‘kon tanlanmaydi.'})
        if self.scope=='store' and not self.store_id:raise ValidationError({'store':'Do‘konni tanlang.'})
        if self.valid_from and self.valid_to and self.valid_to<=self.valid_from:raise ValidationError({'valid_to':'Tugash boshlanishdan keyin bo‘lsin.'})
    def __str__(self):return f'{self.product} — {self.percent}%'

class LoyaltySettings(models.Model):
    id=models.PositiveSmallIntegerField(primary_key=True,default=1,editable=False)
    redemption_limit=models.DecimalField('Bir buyurtmada maksimal yechish',max_digits=14,decimal_places=2,default=0,validators=[MinValueValidator(0)],help_text='0 — yechish o‘chirilgan. Tasdiqlangan limitni kiriting; 500 000 UI qiymati avtomatik olinmaydi.')
    updated_at=models.DateTimeField(auto_now=True)
    class Meta:
        verbose_name=verbose_name_plural='Cashback yechish limiti'
        constraints=[models.CheckConstraint(condition=Q(id=1,redemption_limit__gte=0),name='loyalty_single_settings')]

class LoyaltyAccount(models.Model):
    currency = models.CharField(max_length=3, choices=[('UZS', 'So‘m'), ('USD', 'USD')], default=default_currency, editable=False)
    customer=models.OneToOneField('customers.Customer',on_delete=models.PROTECT,related_name='loyalty_account')
    identifier=models.UUIDField(default=uuid.uuid4,unique=True,editable=False)
    balance=models.DecimalField(max_digits=14,decimal_places=2,default=0,editable=False)
    status=models.CharField(max_length=10,choices=[('active','Faol'),('frozen','Bloklangan')],default='active')
    created_at=models.DateTimeField(auto_now_add=True)
    updated_at=models.DateTimeField(auto_now=True)
    class Meta:
        verbose_name=verbose_name_plural='Loyalty hisoblari'
        constraints=[models.CheckConstraint(condition=Q(balance__gte=0),name='loyalty_nonnegative_balance')]

class LoyaltyLedger(models.Model):
    currency = models.CharField(max_length=3, choices=[('UZS', 'So‘m'), ('USD', 'USD')], default='UZS', editable=False)
    source_currency = models.CharField(max_length=3, blank=True, default='')
    source_amount = models.DecimalField(max_digits=20, decimal_places=6, null=True, blank=True)
    account=models.ForeignKey(LoyaltyAccount,on_delete=models.PROTECT,related_name='entries')
    kind=models.CharField(max_length=12,choices=[(v,v) for v in ['EARN','SPEND','ADJUSTMENT','REVERSAL']])
    amount=models.DecimalField(max_digits=14,decimal_places=2)
    balance_before=models.DecimalField(max_digits=14,decimal_places=2)
    balance_after=models.DecimalField(max_digits=14,decimal_places=2)
    reference=models.CharField(max_length=160,unique=True)
    order=models.ForeignKey('orders.Order',null=True,blank=True,on_delete=models.PROTECT)
    order_item=models.ForeignKey('orders.OrderItem',null=True,blank=True,on_delete=models.PROTECT)
    reversal_of=models.OneToOneField('self',null=True,blank=True,on_delete=models.PROTECT,related_name='reversal')
    description=models.TextField(blank=True)
    created_at=models.DateTimeField(auto_now_add=True)
    class Meta:
        verbose_name=verbose_name_plural='Cashback tarixi'
        ordering=['-id']
        constraints=[models.CheckConstraint(condition=Q(balance_before__gte=0,balance_after__gte=0),name='ledger_nonnegative'),models.CheckConstraint(condition=Q(balance_after=models.F('balance_before')+models.F('amount')),name='ledger_arithmetic')]

class OrderCashback(models.Model):
    order=models.OneToOneField('orders.Order',on_delete=models.PROTECT,related_name='cashback_record')
    snapshot=models.JSONField(default=dict)
    created_at=models.DateTimeField(auto_now_add=True)


class WalletCurrencyConversion(models.Model):
    account = models.OneToOneField(LoyaltyAccount, on_delete=models.PROTECT, related_name='currency_conversion')
    before_uzs = models.DecimalField(max_digits=14, decimal_places=2)
    after_usd = models.DecimalField(max_digits=14, decimal_places=2)
    usd_uzs_rate = models.DecimalField(max_digits=18, decimal_places=6, null=True, blank=True)
    method = models.CharField(max_length=20, default='single_rate', choices=[('single_rate','Bitta tarixiy kurs'),('per_entry','Har operatsiya kursi')])
    created_at = models.DateTimeField(auto_now_add=True)


class LedgerCurrencyConversion(models.Model):
    """Immutable USD projection; the original ledger is never rewritten."""
    ledger = models.OneToOneField(LoyaltyLedger, on_delete=models.PROTECT, related_name='currency_conversion')
    usd_uzs_rate = models.DecimalField(max_digits=18, decimal_places=6)
    source_amount = models.DecimalField(max_digits=14, decimal_places=2)
    amount_usd = models.DecimalField(max_digits=14, decimal_places=2)
    balance_before_usd = models.DecimalField(max_digits=14, decimal_places=2)
    balance_after_usd = models.DecimalField(max_digits=14, decimal_places=2)
    source_evidence = models.CharField(max_length=250)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.CheckConstraint(condition=Q(usd_uzs_rate__gt=0),name='ledger_conversion_rate_positive'),
            models.CheckConstraint(condition=Q(balance_before_usd__gte=0,balance_after_usd__gte=0),name='ledger_conversion_nonnegative'),
            models.CheckConstraint(condition=Q(balance_after_usd=models.F('balance_before_usd')+models.F('amount_usd')),name='ledger_conversion_arithmetic'),
        ]

    def save(self,*args,**kwargs):
        if not self._state.adding:
            raise ValidationError('Konvertatsiya auditi o‘zgartirilmaydi.')
        return super().save(*args,**kwargs)

    def delete(self,*args,**kwargs):
        raise ValidationError('Konvertatsiya auditi o‘chirilmaydi.')

class CheckoutKey(models.Model):
    customer=models.ForeignKey('customers.Customer',on_delete=models.PROTECT)
    key=models.CharField(max_length=100)
    request_hash=models.CharField(max_length=64)
    order=models.OneToOneField('orders.Order',on_delete=models.PROTECT)
    class Meta:
        constraints=[models.UniqueConstraint(fields=['customer','key'],name='loyalty_checkout_key')]


class ManualAdjustment(models.Model):
    """Append-only metadata for an operator-originated ledger entry."""
    REASONS = [
        ('order_correction', 'Buyurtma bo‘yicha tuzatish'),
        ('refund_correction', 'Qaytarish bo‘yicha tuzatish'),
        ('goodwill', 'Mijozga kompensatsiya'),
        ('opening_correction', 'Boshlang‘ich balansni tuzatish'),
        ('other', 'Boshqa'),
        ('reversal', 'Oldingi o‘zgarishni bekor qilish'),
    ]
    ORDER_REQUIRED = {'order_correction', 'refund_correction'}
    ledger = models.OneToOneField(LoyaltyLedger, on_delete=models.PROTECT, related_name='manual_adjustment')
    operator = models.ForeignKey('auth.User', on_delete=models.PROTECT)
    operator_name = models.CharField(max_length=150)
    reason = models.CharField(max_length=30, choices=REASONS)
    note = models.TextField()
    idempotency_key = models.UUIDField(unique=True, editable=False)
    request_hash = models.CharField(max_length=64, editable=False)
    reverses = models.OneToOneField('self', null=True, blank=True, on_delete=models.PROTECT, related_name='reversed_by')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-pk']
        verbose_name = 'Qo‘lda balans o‘zgarishi'
        verbose_name_plural = 'Qo‘lda balans o‘zgarishlari'
        permissions = [
            ('adjust_balance', 'Loyalty balansini qo‘lda o‘zgartirish'),
            ('reverse_adjustment', 'Qo‘lda o‘zgarishni bekor qilish'),
        ]

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise ValidationError('Audit yozuvini o‘zgartirish mumkin emas.')
        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValidationError('Audit yozuvini o‘chirish mumkin emas.')


class AdjustmentEvidence(models.Model):
    # Evidence stays private: no public MEDIA_URL and no filesystem rollback orphans.
    adjustment = models.ForeignKey(ManualAdjustment, on_delete=models.PROTECT, related_name='evidence')
    filename = models.CharField(max_length=200)
    content_type = models.CharField(max_length=60)
    sha256 = models.CharField(max_length=64)
    size = models.PositiveIntegerField()
    content = models.BinaryField(editable=False)

    class Meta:
        default_permissions = ()

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise ValidationError('Dalilni o‘zgartirish mumkin emas.')
        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValidationError('Dalilni o‘chirish mumkin emas.')
