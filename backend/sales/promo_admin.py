from django import forms
from django.contrib import admin
from django.utils import timezone
from .models import PromoCode, PromoUsage

class PromoForm(forms.ModelForm):
    class Meta:
        model = PromoCode
        fields = '__all__'
    def clean(self):
        data = super().clean()
        if data.get('scope') == 'stores' and not data.get('stores'):
            self.add_error('stores', 'Kamida bitta do‘kon tanlang.')
        if data.get('audience') == 'customers' and not data.get('customers'):
            self.add_error('customers', 'Kamida bitta mijoz tanlang.')
        return data

class PeriodFilter(admin.SimpleListFilter):
    title = 'Muddat'; parameter_name = 'period'
    def lookups(self, request, model_admin): return [('valid','Amaldagi'), ('expired','Tugagan'), ('future','Boshlanmagan')]
    def queryset(self, request, qs):
        now = timezone.now()
        if self.value() == 'valid': return qs.filter(valid_from__lte=now, valid_until__gt=now)
        if self.value() == 'expired': return qs.filter(valid_until__lte=now)
        if self.value() == 'future': return qs.filter(valid_from__gt=now)
        return qs

@admin.register(PromoCode)
class PromoAdmin(admin.ModelAdmin):
    form = PromoForm
    autocomplete_fields = ('stores', 'customers')
    list_display = ('code', 'name', 'discount_type', 'value', 'scope', 'valid_from', 'valid_until', 'active', 'usage_count', 'global_usage_limit')
    search_fields = ('code', 'name')
    list_filter = ('active', PeriodFilter, 'scope', 'stores')
    readonly_fields = ('usage_count',)
    fieldsets = (
        ('Asosiy', {'fields': ('code','name','description','active')}),
        ('Chegirma', {'fields': ('discount_type','value','maximum_discount_amount','minimum_order_amount')}),
        ('Muddat', {'fields': ('valid_from','valid_until')}),
        ('Qamrov', {'fields': ('scope','stores','audience','customers')}),
        ('Limit', {'fields': ('global_usage_limit','per_customer_limit','usage_count')}),
    )
    @admin.display(description='Ishlatilgan')
    def usage_count(self, obj): return obj.usages.filter(status='used').count() if obj.pk else 0
    def has_delete_permission(self, request, obj=None):
        return super().has_delete_permission(request,obj) and (obj is None or not obj.usages.exists())

@admin.register(PromoUsage)
class PromoUsageAdmin(admin.ModelAdmin):
    list_display = ('promo','customer','order','discount_amount','status','used_at','released_at')
    search_fields = ('promo__code','customer__full_name','customer__sap_id','order__order_number')
    list_filter = ('status','used_at')
    def has_add_permission(self, request): return False
    def has_change_permission(self, request, obj=None): return False
    def has_delete_permission(self, request, obj=None): return False
