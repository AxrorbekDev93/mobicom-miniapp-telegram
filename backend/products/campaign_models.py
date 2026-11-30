"""Curated campaign categories; catalogue products keep their original category."""
from django.core.exceptions import ValidationError
from django.core.validators import FileExtensionValidator
from django.db import models


campaign_image_extensions = FileExtensionValidator(['jpg', 'jpeg', 'png', 'webp'])


def validate_campaign_image(file):
    if file.size > 8 * 1024 * 1024:
        raise ValidationError('Rasm hajmi 8 MB dan oshmasin.')


from .visibility import AudienceVisibility


class CampaignCategory(AudienceVisibility):
    category = models.OneToOneField('products.Category', on_delete=models.PROTECT,
        related_name='campaign_page', verbose_name='Aksiya kategoriyasi')
    title = models.CharField('Aksiya nomi', max_length=160)
    banner_image = models.ImageField('Tepadagi uzun banner', upload_to='campaigns/banners/',
        blank=True, validators=[campaign_image_extensions, validate_campaign_image],
        help_text='Bitta rasm. Highlight yoki karta tanlanganda ham shu banner saqlanadi. Bo‘sh bo‘lsa kategoriyaning mavjud uzun banneri ko‘rsatiladi.')
    is_active = models.BooleanField('Faol', default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'Aksiya kategoriyasi'
        verbose_name_plural = 'Aksiya kategoriyalari'
        ordering = ['id']

    def __str__(self):
        return self.title

    def clean(self):
        super().clean()
        if self.category_id and self.category.slug == 'yangilik':
            raise ValidationError({'category': 'Yangilik maxsus bo‘limi o‘rniga alohida aksiya kategoriyasini tanlang.'})


class CampaignProduct(models.Model):
    campaign = models.ForeignKey(CampaignCategory, on_delete=models.CASCADE,
        related_name='product_items', verbose_name='Aksiya')
    product = models.ForeignKey('products.Product', on_delete=models.CASCADE, verbose_name='Mahsulot')
    position = models.PositiveIntegerField('Tartib', default=0)

    class Meta:
        verbose_name = 'Aksiya mahsuloti'
        verbose_name_plural = 'Aksiya mahsulotlari'
        ordering = ['position', 'id']
        constraints = [models.UniqueConstraint(fields=['campaign', 'product'], name='campaign_product_once')]

    def __str__(self):
        return str(self.product)


class CampaignVisualGroup(models.Model):
    CIRCLE = 'circle'
    CARD = 'card'
    campaign = models.ForeignKey(CampaignCategory, on_delete=models.CASCADE,
        related_name='visual_groups', verbose_name='Aksiya')
    kind = models.CharField('Ko‘rinish', max_length=8,
        choices=[(CIRCLE, 'Dumaloq highlight'), (CARD, 'To‘rtburchak karta')], default=CIRCLE)
    title = models.CharField('Nomi', max_length=100)
    image = models.ImageField('Rasm', upload_to='campaigns/groups/',
        validators=[campaign_image_extensions, validate_campaign_image],
        help_text='JPG, PNG yoki WebP. Highlight uchun kvadrat; karta uchun 4:5 nisbat tavsiya qilinadi. Rasm mahsulotning amaldagi narxini o‘zgartirmaydi.')
    position = models.PositiveIntegerField('Tartib', default=0)
    is_active = models.BooleanField('Faol', default=True)

    class Meta:
        verbose_name = 'Aksiya highlighti yoki kartasi'
        verbose_name_plural = 'Highlightlar va rasmli kartalar'
        ordering = ['position', 'id']
        constraints = [models.CheckConstraint(condition=models.Q(kind__in=['circle', 'card']), name='campaign_visual_kind_valid')]

    def __str__(self):
        return self.title

    def clean(self):
        super().clean()
        if self.campaign_id and self.kind == self.CARD and self.is_active and not getattr(self, '_campaign_inline_limit', False):
            count = type(self).objects.filter(campaign_id=self.campaign_id, kind=self.CARD, is_active=True).exclude(pk=self.pk).count()
            if count >= 9:
                raise ValidationError({'kind': 'Bitta aksiyada ko‘pi bilan 9 ta faol to‘rtburchak karta bo‘lishi mumkin.'})


class CampaignGroupProduct(models.Model):
    group = models.ForeignKey(CampaignVisualGroup, on_delete=models.CASCADE,
        related_name='product_items', verbose_name='Highlight yoki karta')
    campaign_product = models.ForeignKey(CampaignProduct, on_delete=models.CASCADE,
        verbose_name='Aksiya mahsuloti', related_name='group_items')
    position = models.PositiveIntegerField('Tartib', default=0)

    class Meta:
        verbose_name = 'Guruh mahsuloti'
        verbose_name_plural = 'Ushbu highlight yoki karta mahsulotlari'
        ordering = ['position', 'id']
        constraints = [models.UniqueConstraint(fields=['group', 'campaign_product'], name='campaign_group_product_once')]

    def clean(self):
        super().clean()
        if self.group_id and self.campaign_product_id and self.group.campaign_id != self.campaign_product.campaign_id:
            raise ValidationError({'campaign_product': 'Faqat shu aksiyaga biriktirilgan mahsulotni tanlang.'})

    def __str__(self):
        return str(self.campaign_product)
