from django.contrib import admin
from .models import CurrencyConfiguration


@admin.register(CurrencyConfiguration)
class CurrencyConfigurationAdmin(admin.ModelAdmin):
    list_display = ['base_currency', 'display_usd_uzs_rate', 'rate_date', 'activated_at']
    readonly_fields = ['base_currency', 'legacy_usd_uzs_rate', 'activated_at', 'migration_audit']

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
