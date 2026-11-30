from django import forms
from django.contrib import admin
from django.conf import settings
from django.urls import reverse_lazy
from django.utils import timezone
from django.utils.html import format_html
from .models import ProductFeedBanner, BannerCollectionItem

class CollectionFormSet(forms.models.BaseInlineFormSet):
    def clean(self):
        super().clean()
        if any(self.errors): return
        seen = set()
        duplicates = False
        for form in self.forms:
            row = form.cleaned_data
            if not row or row.get('DELETE') or not row.get('product'):
                continue
            product_id = row['product'].pk
            if product_id in seen:
                form.add_error('product', 'Bu mahsulot to‘plamga allaqachon qo‘shilgan. Takrorlangan qatorni olib tashlang yoki boshqa mahsulot tanlang.')
                duplicates = True
            seen.add(product_id)
        if duplicates:
            raise forms.ValidationError('Bir mahsulotni bitta to‘plamga faqat bir marta qo‘shish mumkin.')
        rows=[form.cleaned_data for form in self.forms if form.cleaned_data and not form.cleaned_data.get("DELETE")]
        if self.instance.destination_type == "collection" and not any(row.get("product") for row in rows):
            raise forms.ValidationError("Kamida bitta mahsulot tanlang.")

class CollectionItemInline(admin.TabularInline):
    model=BannerCollectionItem
    formset=CollectionFormSet
    autocomplete_fields=("product",)
    fields=("product","position")
    extra=0
    verbose_name_plural="To‘plam mahsulotlari"


class FeedBannerForm(forms.ModelForm):
    class Meta:
        model=ProductFeedBanner
        fields='__all__'
    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs)
        self.fields['first_after'].required=False
        self.fields['destination_type'].choices = [('none', 'Hech qayerga'), ('product', 'Mahsulotga'), ('category', 'Kategoriyaga'), ('collection', 'Maxsus mahsulotlar to‘plamiga')]
        self.fields['destination_type'].help_text = 'Maxsus to‘plam uchun nom kiriting va pastdagi ro‘yxatga mahsulotlarni qo‘shing. Mahsulotni nomi yoki SAP ID orqali qidiring.'

    def clean(self):
        data = super().clean()
        kind = data.get('destination_type')
        if data.get('destination_product') and kind != 'product':
            self.add_error('destination_type', 'Mahsulot tanlangan. “Bosilganda” maydonida “Mahsulot”ni tanlang yoki mahsulotni tozalang.')
        if data.get('destination_category') and kind != 'category':
            self.add_error('destination_type', 'Kategoriya tanlangan. “Bosilganda” maydonida “Kategoriya”ni tanlang yoki kategoriyani tozalang.')
        return data

@admin.register(ProductFeedBanner)
class ProductFeedBannerAdmin(admin.ModelAdmin):
    form=FeedBannerForm
    inlines=(CollectionItemInline,)
    list_display=('name','delete_link','preview','placement','banner_format','placement_category','placement_mode','first_after','repeat','repeat_every','sort_order','is_active','status','starts_at','ends_at')
    list_filter=('placement','banner_format','is_active')
    search_fields=('name',)
    autocomplete_fields=('placement_category','destination_category','destination_product')
    list_select_related=('placement_category','destination_category','destination_product')
    readonly_fields=('preview','status')
    fieldsets=(('Asosiy',{'fields':('name','image','preview','is_active','status')}),('Joylashuv',{'fields':('placement','placement_category','banner_format')}),('Ketma-ketlik',{'fields':('placement_mode','first_after','repeat','repeat_every','sort_order')}),('Destination',{'fields':('destination_type','destination_product','destination_category','collection_name')}),('Vaqt',{'fields':('starts_at','ends_at')}))
    class Media:
        js = ('products/js/feed_banner_destination_collections.js',)

    @admin.display(description="O‘chirish")
    def delete_link(self, obj):
        return format_html('<a href="{}" style="color:#dc2626">O‘chirish</a>',
            reverse_lazy('admin:products_productfeedbanner_delete', args=[obj.pk]))

    def get_list_display(self, request):
        columns = super().get_list_display(request)
        if not self.has_delete_permission(request):
            return tuple(column for column in columns if column != 'delete_link')
        return columns

    def status(self,obj):
        if not obj.is_active:
            return 'Inactive'
        now = timezone.now()
        if obj.starts_at and obj.starts_at > now:
            return 'Scheduled'
        if obj.ends_at and obj.ends_at <= now:
            return 'Expired'
        return 'Live'
    def preview(self,obj):
        if not obj or not obj.image:return '—'
        return format_html('<img alt="" src="{}" style="width:160px;aspect-ratio:{};object-fit:cover;border-radius:16px">',obj.image.url,'16/9' if obj.banner_format=='full_width' else '177/231')

for group in getattr(settings,'UNFOLD',{}).get('SIDEBAR',{}).get('navigation',[]):
    if str(group.get('title',''))=='Mini App':
        group.setdefault('items',[]).append({'title':'Mahsulotlar orasidagi bannerlar','icon':'ads_click','link':reverse_lazy('admin:products_productfeedbanner_changelist'),'permission':lambda request:request.user.has_perm('products.view_productfeedbanner')})
