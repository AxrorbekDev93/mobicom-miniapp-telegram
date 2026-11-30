"""Admin-only reversible visibility; never changes order/accounting lifecycle."""
from django.contrib import admin, messages
from django.contrib.admin.helpers import ACTION_CHECKBOX_NAME
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.template.response import TemplateResponse
from django.utils import timezone

class ArchiveFilter(admin.SimpleListFilter):
    title = 'Arxiv holati'
    parameter_name = 'archive'

    def lookups(self, request, model_admin):
        return [('archived', 'Arxivlangan'), ('all', 'Barchasi (arxiv bilan)')]

    def choices(self, changelist):
        # Default ("All" in Django) actually shows only non-archived orders: label it as such.
        for i, choice in enumerate(super().choices(changelist)):
            if i == 0:
                choice = {**choice, 'display': 'Faol (arxivsiz)'}
            yield choice

    def queryset(self, request, queryset):
        if self.value() == 'all':
            return queryset
        return queryset.filter(archived_at__isnull=self.value() != 'archived')

class OrderArchiveAdminMixin:
    actions = ['archive_orders', 'restore_orders']

    @admin.action(description='Tanlangan buyurtmalarni arxivlash', permissions=['change'])
    def archive_orders(self, request, queryset):
        return self._archive_action(request, queryset, archive=True)

    @admin.action(description='Tanlangan buyurtmalarni arxivdan tiklash', permissions=['change'])
    def restore_orders(self, request, queryset):
        return self._archive_action(request, queryset, archive=False)

    def _archive_action(self, request, queryset, archive):
        if not self.has_change_permission(request):
            raise PermissionDenied
        action = 'archive_orders' if archive else 'restore_orders'
        title = 'Buyurtmalarni arxivlash' if archive else 'Buyurtmalarni arxivdan tiklash'
        queryset = queryset.filter(archived_at__isnull=archive)
        if request.POST.get('archive_confirm') != 'yes':
            return TemplateResponse(request, 'admin/orders/archive_confirm.html', {
                **self.admin_site.each_context(request), 'title': title,
                'opts': self.model._meta, 'orders': queryset, 'action': action,
                'action_checkbox_name': ACTION_CHECKBOX_NAME,
            })
        with transaction.atomic():
            # Only this display marker changes: no save hooks, status transitions,
            # stock, cashback, first-purchase usage, or Smartup side effects.
            rows = list(queryset.select_for_update())
            for order in rows:
                if not self.has_change_permission(request, order):
                    raise PermissionDenied
            self.model.objects.filter(pk__in=[o.pk for o in rows]).update(
                archived_at=timezone.now() if archive else None)
            for order in rows:
                self.log_change(request, order, title)
        self.message_user(request, f'{len(rows)} ta buyurtma: {title.lower()}.', messages.SUCCESS)
