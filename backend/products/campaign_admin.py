from django import forms
from django.conf import settings
from django.contrib import admin
from django.contrib.admin.widgets import AutocompleteSelect
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Count
from django.http import JsonResponse, HttpResponseNotAllowed
from django.shortcuts import get_object_or_404
from django.urls import reverse, reverse_lazy, path
from django.utils.html import format_html
from .campaign_models import CampaignCategory, CampaignProduct, CampaignVisualGroup, CampaignGroupProduct


class CampaignProductInline(admin.TabularInline):
    model = CampaignProduct
    fields = ('product', 'position')
    autocomplete_fields = ('product',)
    extra = 0
    readonly_fields = ('remove_action',)

    def get_fields(self, request, obj=None):
        fields = self.fields
        if self.has_delete_permission(request, obj):
            fields += ('remove_action',)
        return fields

    @admin.display(description='Amal')
    def remove_action(self, obj):
        if not obj or not obj.pk:
            return '—'
        return format_html(
            '<button type="button" class="campaign-product-remove" '
            'data-campaign-remove-url="{}" data-campaign-remove-label="{}" '
            'aria-label="{} mahsulotini aksiyadan olib tashlash">Olib tashlash</button>',
            reverse('admin:products_campaigncategory_remove_product', args=[obj.campaign_id, obj.pk]),
            str(obj.product), str(obj.product),
        )

    class Media:
        js = ('mobicom_ui/campaign-product-remove-20261123.js',)


class VisualGroupFormSet(forms.models.BaseInlineFormSet):
    def clean(self):
        super().clean()
        if any(self.errors):
            return
        active_cards = [form for form in self.forms if form.cleaned_data and not form.cleaned_data.get('DELETE')
                        and form.cleaned_data.get('kind') == 'card' and form.cleaned_data.get('is_active')]
        if len(active_cards) > 9:
            raise forms.ValidationError('Ko‘pi bilan 9 ta faol to‘rtburchak karta qo‘shing.')


class VisualGroupInlineForm(forms.ModelForm):
    class Meta:
        model = CampaignVisualGroup
        fields = '__all__'

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # The complete inline formset validates additions and deletions together.
        self.instance._campaign_inline_limit = True


class CampaignVisualGroupInline(admin.TabularInline):
    model = CampaignVisualGroup
    form = VisualGroupInlineForm
    formset = VisualGroupFormSet
    fields = ('kind', 'title', 'image', 'position', 'is_active', 'products_link')
    readonly_fields = ('products_link',)
    show_change_link = True
    extra = 0

    @admin.display(description='Mahsulotlar')
    def products_link(self, obj):
        if not obj.pk:
            return 'Avval saqlang, so‘ng mahsulotlarni tanlang.'
        return format_html('<a href="{}">Mahsulotlarni tanlash →</a>', reverse('admin:products_campaignvisualgroup_products', args=[obj.pk]))


from .visibility_admin import AudienceFormMixin, AudienceAdminMixin


class CampaignAudienceForm(AudienceFormMixin, forms.ModelForm):
    class Meta:
        model = CampaignCategory
        fields = "__all__"


@admin.register(CampaignCategory)
class CampaignCategoryAdmin(AudienceAdminMixin, admin.ModelAdmin):
    form = CampaignAudienceForm

    class Media:
        js = ("admin/category-visibility-v1.js",)
    list_display = ('title', 'category', 'product_count', 'is_active', 'visibility_status')
    search_fields = ('title', 'category__name')
    list_filter = ('is_active',)
    autocomplete_fields = ('category', 'visible_customers')
    inlines = (CampaignProductInline, CampaignVisualGroupInline)
    fieldsets = ((None, {'fields': ('title', 'category', 'banner_image', 'banner_preview', 'is_active')}),
                 ('Kimlarga ko‘rinsin?', {'fields': AudienceAdminMixin.audience_fields()}))
    readonly_fields = ('banner_preview', 'visibility_status')

    def get_urls(self):
        return [path(
            '<int:object_id>/products/<int:member_id>/remove/',
            self.admin_site.admin_view(self.remove_product_view),
            name='products_campaigncategory_remove_product',
        ), *super().get_urls()]

    def remove_product_view(self, request, object_id, member_id):
        if request.method != 'POST':
            return HttpResponseNotAllowed(['POST'])
        with transaction.atomic():
            campaign = get_object_or_404(self.get_queryset(request), pk=object_id)
            if (not self.has_change_permission(request, campaign)
                    or not request.user.has_perm('products.delete_campaignproduct')):
                raise PermissionDenied
            member = get_object_or_404(
                CampaignProduct.objects.select_for_update().select_related('product'),
                campaign=campaign, pk=member_id,
            )
            label = str(member.product)
            member.delete()
            self.log_change(request, campaign, [{
                'deleted': {'name': str(CampaignProduct._meta.verbose_name), 'object': label},
            }])
            return JsonResponse({'removed': True, 'member_id': member_id})

    def get_queryset(self, request):
        return super().get_queryset(request).select_related('category').annotate(_products=Count('product_items'))

    @admin.display(description='Mahsulotlar soni')
    def product_count(self, obj):
        return obj._products

    @admin.display(description='Banner ko‘rinishi')
    def banner_preview(self, obj):
        if not obj or not obj.banner_image:
            return 'Uzun banner yuklanmagan.'
        return format_html('<img src="{}" alt="" style="max-width:360px;max-height:130px;object-fit:contain">', obj.banner_image.url)


class MemberAutocomplete(AutocompleteSelect):
    def __init__(self, *args, campaign_id=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.campaign_id = campaign_id

    def get_url(self):
        return super().get_url() + '?campaign_id=' + str(self.campaign_id or '')


class CampaignGroupProductInline(admin.TabularInline):
    model = CampaignGroupProduct
    fields = ('campaign_product', 'position')
    autocomplete_fields = ('campaign_product',)
    extra = 0

    def get_formset(self, request, obj=None, **kwargs):
        campaign_id = obj.campaign_id if obj else request.GET.get('campaign')
        if campaign_id is not None and not (str(campaign_id).isascii() and str(campaign_id).isdigit() and len(str(campaign_id)) <= 16):
            campaign_id = None
        parent = self
        def field_callback(db_field, **options):
            if db_field.name == 'campaign_product':
                options['queryset'] = CampaignProduct.objects.filter(campaign_id=campaign_id).select_related('product') if campaign_id else CampaignProduct.objects.none()
                options['widget'] = MemberAutocomplete(db_field.remote_field, parent.admin_site, campaign_id=campaign_id)
            return parent.formfield_for_dbfield(db_field, request=request, **options)
        kwargs['formfield_callback'] = field_callback
        return super().get_formset(request, obj, **kwargs)


@admin.register(CampaignVisualGroup)
class CampaignVisualGroupAdmin(admin.ModelAdmin):
    def get_urls(self):
        from .campaign_picker import picker_view
        return [path('<path:object_id>/products/', self.admin_site.admin_view(
            lambda request, object_id: picker_view(self, request, object_id)
        ), name='products_campaignvisualgroup_products'), *super().get_urls()]

    change_form_template = 'admin/products/campaignvisualgroup/change_form.html'

    list_display = ('title', 'kind', 'campaign', 'preview', 'is_active', 'position')
    list_filter = ('campaign', 'kind', 'is_active')
    search_fields = ('title', 'campaign__title')
    autocomplete_fields = ('campaign',)
    inlines = (CampaignGroupProductInline,)
    readonly_fields = ('preview',)
    fields = ('campaign', 'kind', 'title', 'image', 'preview', 'position', 'is_active')
    list_select_related = ('campaign',)

    def get_readonly_fields(self, request, obj=None):
        return self.readonly_fields + (('campaign',) if obj else ())

    @admin.display(description='Rasm')
    def preview(self, obj):
        if not obj or not obj.image:
            return '—'
        return format_html('<img src="{}" alt="" style="width:90px;height:90px;object-fit:cover;border-radius:{}">', obj.image.url, '50%' if obj.kind == 'circle' else '10px')


@admin.register(CampaignProduct)
class CampaignProductAdmin(admin.ModelAdmin):
    search_fields = ('product__sap_id', 'product__name')
    list_select_related = ('product',)

    def get_model_perms(self, request):
        return {}

    def has_view_permission(self, request, obj=None):
        return request.user.has_perm('products.view_campaigncategory') or request.user.has_perm('products.change_campaigncategory')

    def get_search_results(self, request, queryset, search_term):
        queryset, duplicates = super().get_search_results(request, queryset, search_term)
        if request.path.endswith('/autocomplete/'):
            value = request.GET.get('campaign_id', '')
            queryset = queryset.filter(campaign_id=value) if value.isascii() and value.isdigit() and len(value) <= 16 else queryset.none()
        return queryset, duplicates


navigation = getattr(settings, 'UNFOLD', {}).get('SIDEBAR', {}).setdefault('navigation', [])
if not any(str(group.get('title')) == 'Aksiya bo‘limi' for group in navigation):
    navigation.append({'title': 'Aksiya bo‘limi', 'separator': True, 'items': [
        {'title': 'Aksiya kategoriyalari', 'icon': 'local_offer', 'link': reverse_lazy('admin:products_campaigncategory_changelist'), 'permission': lambda request: request.user.has_perm('products.view_campaigncategory')},
        {'title': 'Highlightlar va rasmli kartalar', 'icon': 'view_module', 'link': reverse_lazy('admin:products_campaignvisualgroup_changelist'), 'permission': lambda request: request.user.has_perm('products.view_campaignvisualgroup')},
    ]})
