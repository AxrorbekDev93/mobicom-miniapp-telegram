"""Per-section and per-campaign audiences, evaluated on every request."""
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Q
from django.utils import timezone

PUBLIC = 'public'
SELECTED = 'selected'
SCHEDULED = 'scheduled'
CHOICES = [(PUBLIC, 'Hammaga'), (SELECTED, 'Faqat tanlangan mijozlarga'),
           (SCHEDULED, 'Belgilangan vaqtdan boshlab hammaga')]


class AudienceVisibility(models.Model):
    visibility_mode = models.CharField('Kimlarga ko‘rinsin?', max_length=12,
        choices=CHOICES, default=PUBLIC,
        help_text='Faol bo‘lim uchun amal qiladi. Vaqtli ochilishgacha faqat tanlangan mijozlar ko‘radi.')
    visible_customers = models.ManyToManyField('customers.Customer', blank=True,
        related_name='%(app_label)s_%(class)s_visibility', verbose_name='Tanlangan mijozlar',
        help_text='Ism, telefon yoki SAP ID orqali qidiring. Vaqtli ochilishda bu mijozlar oldindan ko‘ra oladi.')
    public_at = models.DateTimeField('Hammaga ochilish vaqti', null=True, blank=True,
        help_text='Toshkent vaqti (UTC+5). Belgilangan paytda avtomatik ochiladi; qo‘shimcha yoqish talab qilinmaydi.')

    class Meta:
        abstract = True

    def clean(self):
        super().clean()
        if self.visibility_mode == SCHEDULED and self.public_at is None:
            raise ValidationError({'public_at': 'Hammaga ochilish sanasi va vaqtini kiriting.'})


def approved(customer):
    return bool(customer and getattr(customer, 'is_active', False)
                and getattr(customer, 'status', None) == 'approved')


def visible_configs(queryset, customer, at=None):
    if not approved(customer):
        return queryset.none()
    at = at or timezone.now()
    return queryset.filter(
        Q(visibility_mode=PUBLIC)
        | Q(visibility_mode=SCHEDULED, public_at__lte=at)
        | Q(visibility_mode__in=[SELECTED, SCHEDULED], visible_customers=customer)
    ).distinct()


def visible_to_customer(obj, customer, at=None):
    if not approved(customer):
        return False
    if obj.visibility_mode == PUBLIC:
        return True
    if obj.visibility_mode == SCHEDULED and obj.public_at and (at or timezone.now()) >= obj.public_at:
        return True
    return obj.visibility_mode in (SELECTED, SCHEDULED) and obj.visible_customers.filter(pk=customer.pk).exists()
