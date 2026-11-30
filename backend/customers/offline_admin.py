from django.contrib import admin
from .models import OfflinePurchase, OfflinePurchaseItem
from stores.models import StoreUserAccess

class Items(admin.TabularInline):
    model=OfflinePurchaseItem
    extra=0
    fields=('product_sap_id','product_name','quantity','unit_price','discount_amount','line_total')
    readonly_fields=fields
    can_delete=False
    def has_add_permission(self,request,obj=None):return False
    def has_change_permission(self,request,obj=None):return False

@admin.register(OfflinePurchase)
class OfflinePurchaseAdmin(admin.ModelAdmin):
    list_display=('external_id','customer','store_name','purchased_at','final_amount','source')
    search_fields=('external_id','customer__full_name','customer__sap_id')
    list_filter=('store','source','purchased_at')
    readonly_fields=tuple(f.name for f in OfflinePurchase._meta.fields)
    inlines=(Items,)
    def has_add_permission(self,request):return False
    def has_change_permission(self,request,obj=None):return False
    def has_delete_permission(self,request,obj=None):return False
    def get_queryset(self,request):
        qs=super().get_queryset(request).select_related('customer','store')
        if request.user.is_superuser:return qs
        codes=StoreUserAccess.objects.filter(user=request.user,is_active=True).values_list('store__store_code',flat=True)
        return qs.filter(store_code__in=codes)
