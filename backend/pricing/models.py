from django.db import models,transaction
from django.core.exceptions import ValidationError


class CurrencyConfiguration(models.Model):
    id = models.PositiveSmallIntegerField(primary_key=True, default=1, editable=False)
    base_currency = models.CharField(max_length=3, default='UZS', choices=[('UZS', 'So‘m'), ('USD', 'USD')], editable=False)
    legacy_usd_uzs_rate = models.DecimalField(max_digits=18, decimal_places=6, null=True, blank=True, editable=False)
    display_usd_uzs_rate = models.DecimalField('1 USD uchun so‘m', max_digits=18, decimal_places=6, null=True, blank=True)
    rate_date = models.DateField('Smartup kursi sanasi', null=True, blank=True)
    activated_at = models.DateTimeField(null=True, blank=True, editable=False)
    migration_audit = models.JSONField(default=dict, blank=True, editable=False)

    def clean(self):
        super().clean()
        if self.pk != 1:
            raise ValidationError('Faqat bitta valyuta sozlamasi bo‘lishi mumkin.')
        if self.display_usd_uzs_rate is not None and (not self.display_usd_uzs_rate.is_finite() or self.display_usd_uzs_rate <= 0):
            raise ValidationError({'display_usd_uzs_rate': 'Musbat Smartup kursini kiriting.'})
        if bool(self.display_usd_uzs_rate) != bool(self.rate_date):
            raise ValidationError('Kurs va uning sanasini birga kiriting.')
        if self.rate_date:
            from django.utils import timezone
            if self.rate_date > timezone.localdate():
                raise ValidationError('Kurs sanasi kelajakda bo‘lishi mumkin emas.')

    @transaction.atomic
    def save(self,*args,**kwargs):
        previous = type(self).objects.select_for_update().filter(pk=self.pk).values('activated_at','legacy_usd_uzs_rate','base_currency').first()
        if previous and previous['activated_at'] and (self.legacy_usd_uzs_rate != previous['legacy_usd_uzs_rate'] or self.base_currency != previous['base_currency']):
            raise ValidationError('Tarixiy konvertatsiya kursi va asosiy valyuta o‘zgartirilmaydi.')
        return super().save(*args,**kwargs)

    class Meta:
        verbose_name = verbose_name_plural = 'Valyuta va Smartup kursi'
        constraints = [models.CheckConstraint(condition=models.Q(id=1), name='single_currency_configuration')]


class GlobalDiscount(models.Model):
    name = models.CharField(max_length=255)
    percent = models.DecimalField(max_digits=5, decimal_places=2, default=0)

    is_active = models.BooleanField(default=True)

    starts_at = models.DateTimeField(null=True, blank=True)
    ends_at = models.DateTimeField(null=True, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "global_discounts"
        ordering = ["-created_at"]
        verbose_name = "Global Discount"
        verbose_name_plural = "Global Discounts"

    def __str__(self):
        return f"{self.name} ({self.percent}%)"
