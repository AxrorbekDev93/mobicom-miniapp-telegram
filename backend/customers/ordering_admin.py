from django.contrib import admin
from django.urls import reverse_lazy
from unfold.admin import ModelAdmin
from .ordering_models import MiniAppOrderingSettings, OrderingAllowedCustomer, TelegramStartMessageRule

@admin.register(MiniAppOrderingSettings)
class OrderingSettingsAdmin(ModelAdmin):
    fields = ('ordering_enabled', 'start_maintenance_message', 'updated_at', 'updated_by')
    readonly_fields = ('updated_at', 'updated_by')
    list_display = ('__str__', 'updated_at', 'updated_by')
    def has_add_permission(self, request):
        return super().has_add_permission(request) and not MiniAppOrderingSettings.objects.exists()
    def has_delete_permission(self, request, obj=None):
        return False
    def save_model(self, request, obj, form, change):
        obj.pk = 1
        obj.updated_by = request.user
        super().save_model(request, obj, form, change)

@admin.register(OrderingAllowedCustomer)
class OrderingAllowedCustomerAdmin(ModelAdmin):
    autocomplete_fields = ('customer',)
    fields = ('customer', 'created_at', 'created_by')
    readonly_fields = ('created_at', 'created_by')
    list_display = ('customer_name', 'phone', 'sap_id', 'store', 'created_at', 'created_by')
    list_select_related = ('customer', 'created_by')
    search_fields = ('customer__full_name','customer__phone','customer__sap_id','=customer__id')
    @admin.display(description='Mijoz', ordering='customer__full_name')
    def customer_name(self, obj): return obj.customer.full_name
    def phone(self, obj): return obj.customer.phone
    def sap_id(self, obj): return obj.customer.sap_id
    def store(self, obj): return obj.customer.store_name
    def save_model(self, request, obj, form, change):
        if not change: obj.created_by = request.user
        super().save_model(request, obj, form, change)

def install_navigation(config):
    nav = config.setdefault('SIDEBAR', {}).setdefault('navigation', [])
    if not any(x.get('title') == 'Mini App — Buyurtma berish' for x in nav):
        nav.append({'title':'Mini App — Buyurtma berish','separator':True,'items':[
            {'title':'Buyurtma berish sozlamalari','icon':'settings','link':reverse_lazy('admin:customers_miniapporderingsettings_changelist'), 'permission':lambda r:r.user.has_perm('customers.view_miniapporderingsettings')},
            {'title':'Istisno mijozlar','icon':'group','link':reverse_lazy('admin:customers_orderingallowedcustomer_changelist'), 'permission':lambda r:r.user.has_perm('customers.view_orderingallowedcustomer')},
            {'title':'Start xabarlari','icon':'chat','link':reverse_lazy('admin:customers_telegramstartmessagerule_changelist'), 'permission':lambda r:r.user.has_perm('customers.view_telegramstartmessagerule')},
        ]})

@admin.register(TelegramStartMessageRule)
class TelegramStartMessageRuleAdmin(ModelAdmin):
    list_display = ('name', 'priority', 'condition_type', 'message_template', 'is_active', 'updated_at')
    list_filter = ('is_active', 'condition_type')
    search_fields = ('name', 'message_template')
    fields = ('name', 'priority', 'condition_type', 'message_template', 'preview', 'is_active', 'created_at', 'updated_at', 'created_by', 'updated_by')
    readonly_fields = ('preview', 'created_at', 'updated_at', 'created_by', 'updated_by')
    @admin.display(description='Namuna (Alisher, 2 imkoniyat)')
    def preview(self, obj):
        from .start_messages import render_start_message
        return render_start_message(obj.message_template, {'Ism':'Alisher','Qoldi':2,'ChegirmaFoizi':3}) if obj else 'Saqlangan matn namunasi shu yerda ko‘rinadi.'
    def save_model(self, request, obj, form, change):
        if not change: obj.created_by = request.user
        obj.updated_by = request.user
        super().save_model(request, obj, form, change)
