from django.core.exceptions import ValidationError
from django.db import models
from django.utils import timezone


def valid_feed_image(value):
    try:
        from PIL import Image
        value.open('rb')
        Image.open(value).verify()
        value.seek(0)
    except Exception:
        raise ValidationError('Haqiqiy rasm faylini yuklang.') from None


class ProductFeedBanner(models.Model):
    name = models.CharField('Nomi', max_length=200)
    image = models.ImageField('Rasm', upload_to='feed_banners/', validators=[valid_feed_image], help_text='Yonlama: 16:9; slot: vertikal creative. Chetlari kesilishi mumkin; aniq o‘lcham talab qilinmaydi.')
    is_active = models.BooleanField('Faol', default=False)
    banner_format = models.CharField('Banner turi', max_length=16, choices=[('full_width','Yonlama banner'),('product_slot','Mahsulot posti o‘rnida')], help_text='Banner qo‘shimcha slot; mahsulotlar o‘chirilmaydi.')
    placement = models.CharField('Joylashuv', max_length=8, choices=[('home','Asosiy ekran'),('category','Kategoriya ichida')], help_text='Home: hisob asosiy promo bloklardan keyingi oqimdan. Kategoriya: birinchi real mahsulotdan.')
    placement_category = models.ForeignKey('products.Category', verbose_name='Qaysi kategoriyada ko‘rinsin', null=True, blank=True, on_delete=models.PROTECT, related_name='feed_placements')
    placement_mode = models.CharField('Joylashish usuli', max_length=20, choices=[('before_products','Mahsulotlardan oldin'),('after_products','N ta mahsulotdan keyin')], default='after_products')
    first_after = models.PositiveIntegerField('Birinchi ko‘rinish', help_text='Masalan 6 — oltita real mahsulotdan keyin. Yonlama banner uchun juft son tavsiya qilinadi.')
    repeat = models.BooleanField('Takrorlash', default=False)
    repeat_every = models.PositiveIntegerField('Har nechta mahsulotda', null=True, blank=True, help_text='Takrorlashda musbat interval kerak. UX uchun kamida4 tavsiya; bu qat’iy limit emas.')
    sort_order = models.PositiveIntegerField('Tartib', default=0, help_text='Kichik son oldin; teng bo‘lsa ID bo‘yicha.')
    destination_type = models.CharField('Bosilganda', max_length=10, choices=[('none','Hech qayerga'),('product','Mahsulot'),('category','Kategoriya'),('collection','Maxsus mahsulotlar to‘plamiga')], default='none')
    destination_product = models.ForeignKey('products.Product', verbose_name='Mahsulot', null=True, blank=True, on_delete=models.PROTECT, related_name='feed_destinations')
    destination_category = models.ForeignKey('products.Category', verbose_name='Bosilganda qaysi kategoriyaga o‘tsin', null=True, blank=True, on_delete=models.PROTECT, related_name='feed_destinations')
    collection_name = models.CharField('To‘plam nomi', max_length=200, blank=True, default='')
    starts_at = models.DateTimeField('Boshlanish', default=timezone.now)
    ends_at = models.DateTimeField('Tugash')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'Mahsulotlar orasidagi banner'
        verbose_name_plural = 'Mahsulotlar orasidagi bannerlar'
        ordering = ['sort_order','id']
        indexes = [models.Index(fields=['placement','placement_category','is_active','starts_at','ends_at'], name='feed_eligible')]
        constraints = [
            models.CheckConstraint(condition=models.Q(banner_format__in=['full_width','product_slot']), name='feed_format_valid'),
            models.CheckConstraint(condition=models.Q(placement='home',placement_category__isnull=True)|models.Q(placement='category',placement_category__isnull=False),name='feed_placement_valid'),
            models.CheckConstraint(condition=models.Q(placement_mode='before_products',first_after=0)|models.Q(placement_mode='after_products',first_after__gt=0),name='feed_first_valid'),
            models.CheckConstraint(condition=models.Q(repeat=False)|models.Q(repeat=True,repeat_every__isnull=False,repeat_every__gt=0),name='feed_repeat_valid'),
            models.CheckConstraint(condition=models.Q(ends_at__gt=models.F('starts_at')),name='feed_schedule_valid'),
            models.CheckConstraint(condition=models.Q(destination_type__in=['none','collection'],destination_product__isnull=True,destination_category__isnull=True)|models.Q(destination_type='product',destination_product__isnull=False,destination_category__isnull=True)|models.Q(destination_type='category',destination_product__isnull=True,destination_category__isnull=False),name='feed_destination_valid'),
        ]

    def __str__(self): return self.name

    def clean(self):
        errors = {}
        if self.destination_type == 'collection' and not self.collection_name.strip(): errors['collection_name']='To‘plam nomini kiriting.'
        if self.placement == 'home': self.placement_category = None
        elif self.placement == 'category' and not self.placement_category_id: errors['placement_category']='Kategoriya ichida joylashtirish uchun kategoriya tanlang.'
        if self.placement_mode == 'before_products': self.first_after = 0
        elif self.first_after is None or self.first_after < 1: errors['first_after']='Nechta mahsulotdan keyin chiqishini kiriting (kamida1).'
        if not self.repeat: self.repeat_every = None
        elif not self.repeat_every or self.repeat_every < 1: errors['repeat_every']='Takrorlash uchun musbat interval kiriting.'
        if self.destination_type != 'product' and self.destination_product_id: errors['destination_product']='Tanlangan mahsulot uchun Bosilganda → Mahsulotga tanlang yoki mahsulotni tozalang.'
        if self.destination_type != 'category' and self.destination_category_id: errors['destination_category']='Tanlangan kategoriya uchun Bosilganda → Kategoriyaga tanlang yoki kategoriyani tozalang.'
        if self.destination_type == 'product' and not self.destination_product_id: errors['destination_product']='Mahsulot tanlang.'
        if self.destination_type == 'category' and not self.destination_category_id: errors['destination_category']='Destination kategoriya tanlang.'
        for field in ['placement_category','destination_product','destination_category']:
            target=getattr(self,field,None)
            if target and not target.is_active: errors[field]='Faol mahsulot/kategoriya tanlang.'
        if self.starts_at and self.ends_at and self.ends_at <= self.starts_at: errors['ends_at']='Tugash boshlanishdan keyin bo‘lsin.'
        if errors: raise ValidationError(errors)


class BannerCollectionItem(models.Model):
    banner = models.ForeignKey(ProductFeedBanner, on_delete=models.CASCADE, related_name='collection_items')
    product = models.ForeignKey('products.Product', on_delete=models.CASCADE, verbose_name='Mahsulot')
    position = models.PositiveIntegerField('Tartib', default=0)

    def __str__(self):
        return str(self.product)

    class Meta:
        ordering = ['position', 'id']
        verbose_name = 'To‘plam mahsuloti'
        verbose_name_plural = 'To‘plam mahsulotlari'
        constraints = [models.UniqueConstraint(fields=['banner','product'], name='banner_collection_product_once')]
