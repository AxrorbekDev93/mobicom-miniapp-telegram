from core.currency import display
from django.contrib import admin, messages
from django.conf import settings
from django.urls import reverse_lazy, reverse, path
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.http import HttpResponseNotAllowed
from django.shortcuts import get_object_or_404, redirect
from django.template.response import TemplateResponse
from django.utils import timezone
from django.utils.html import format_html, format_html_join
from .models import EntryPromotion
from .entry_services import metrics


class EntryArchiveFilter(admin.SimpleListFilter):
    title = 'Reklamalar'
    parameter_name = 'archive'

    def lookups(self, request, model_admin):
        return [('current', 'Ro‘yxatdagilar'), ('removed', 'O‘chirilganlar'), ('all', 'Barchasi')]

    def queryset(self, request, queryset):
        if self.value() == 'all':
            return queryset
        return queryset.filter(archived_at__isnull=self.value() != 'removed')

    def choices(self, changelist):
        for key, title in self.lookup_choices:
            yield {'selected': (self.value() or 'current') == key,
                   'query_string': changelist.get_query_string({self.parameter_name: key}),
                   'display': title}


@admin.register(EntryPromotion)
class EntryPromotionAdmin(admin.ModelAdmin):
    autocomplete_fields = ('product','category')
    search_fields = ('name',)
    list_filter = (EntryArchiveFilter,'is_active','starts_at','ends_at')
    list_display = ('name','is_active','campaign_status','starts_at','ends_at','priority','daily_impression_limit','impressions','clicks','ctr','cart_adds','orders','revenue','updated_at')
    readonly_fields = ('preview','campaign_status','performance','target_readiness','created_at','updated_at')
    fieldsets = (
        ('Campaign', {'fields':('name','image','preview','is_active','starts_at','ends_at','display_seconds','daily_impression_limit','cta_text','destination_type','product','category','target_readiness','priority','campaign_status')}),
        ('Performance', {'fields':('performance',)}),
        ('History', {'fields':('created_at','updated_at')}),
    )
    def has_delete_permission(self, request, obj=None): return False
    def has_change_permission(self, request, obj=None):
        return super().has_change_permission(request, obj) and not (obj and obj.archived_at)

    def can_remove(self, request, obj=None):
        return (request.user.is_active and request.user.is_staff
                and super().has_change_permission(request, obj)
                and super().has_delete_permission(request, obj))

    def get_urls(self):
        return [
            path('<int:object_id>/remove/', self.admin_site.admin_view(self.archive_view),
                 name='tracking_entrypromotion_remove'),
            path('<int:object_id>/restore/', self.admin_site.admin_view(self.archive_view),
                 {'restore': True}, name='tracking_entrypromotion_restore'),
        ] + super().get_urls()

    def get_list_display(self, request):
        columns = tuple(super().get_list_display(request))
        if not self.can_remove(request):
            return columns

        @admin.display(description='Amallar')
        def campaign_action(obj):
            restore = bool(obj.archived_at)
            url = reverse('admin:tracking_entrypromotion_restore' if restore else 'admin:tracking_entrypromotion_remove', args=[obj.pk])
            return format_html('<a href="{}" style="display:inline-flex;align-items:center;padding:6px 10px;border:1px solid {};border-radius:7px;color:{};font-size:11px;font-weight:600;white-space:nowrap">{}</a>',
                url, '#b9dfcc' if restore else '#f0c9c9', '#21684f' if restore else '#c23b3b', 'Tiklash' if restore else 'O‘chirish')

        return columns[:1] + (campaign_action,) + columns[1:]

    def archive_view(self, request, object_id, restore=False):
        if not self.can_remove(request):
            raise PermissionDenied
        if request.method not in ('GET', 'POST'):
            return HttpResponseNotAllowed(['GET', 'POST'])
        queryset = self.get_queryset(request)
        obj = get_object_or_404(queryset, pk=object_id)
        if not self.can_remove(request, obj):
            raise PermissionDenied
        if request.method == 'POST':
            with transaction.atomic():
                obj = get_object_or_404(queryset.select_related(None).select_for_update(), pk=object_id)
                if not self.can_remove(request, obj):
                    raise PermissionDenied
                changed = bool(obj.archived_at) if restore else not obj.archived_at
                if changed:
                    now = timezone.now()
                    # Restoring leaves the campaign inactive until explicitly enabled.
                    queryset.filter(pk=obj.pk).update(archived_at=None if restore else now, is_active=False, updated_at=now)
                    self.log_change(request, obj, 'Kirish reklamasi tiklandi; faol emas.' if restore else 'Kirish reklamasi o‘chirildi; statistika saqlandi.')
            self.message_user(request, 'Reklama tiklandi. Ko‘rsatish uchun uni alohida faollashtiring.' if restore else 'Reklama o‘chirildi. Statistikasi va buyurtma tarixi saqlandi.', messages.SUCCESS)
            return redirect('admin:tracking_entrypromotion_changelist')
        context = {**self.admin_site.each_context(request), 'opts': self.model._meta,
                   'title': 'Reklamani tiklash' if restore else 'Reklamani o‘chirish',
                   'promotion': obj, 'restore': restore,
                   'list_url': reverse('admin:tracking_entrypromotion_changelist'),
                   'has_view_permission': True}
        return TemplateResponse(request, 'admin/tracking/entrypromotion_confirm_remove.html', context)
    def get_queryset(self, request): return super().get_queryset(request).select_related('product','category')
    def changelist_view(self, request, extra_context=None):
        response = super().changelist_view(request, extra_context)
        if getattr(response,'context_data',None) and 'cl' in response.context_data:
            rows = list(response.context_data['cl'].result_list)
            totals = metrics(rows)
            for obj in rows: obj._entry_metrics = totals[obj.pk]
            response.context_data['cl'].result_list = rows
        return response
    def summary(self,obj):
        if not hasattr(obj,'_entry_metrics'): obj._entry_metrics=metrics([obj])[obj.pk]
        return obj._entry_metrics
    def impressions(self,obj): return self.summary(obj)['impressions']
    def clicks(self,obj): return self.summary(obj)['clicks']
    def ctr(self,obj): return f"{self.summary(obj)['ctr']}%"
    @admin.display(description='Successful line adds')
    def cart_adds(self,obj): return self.summary(obj)['add_actions']
    def orders(self,obj): return self.summary(obj)['orders']
    def revenue(self,obj): return display(self.summary(obj)['revenue'])
    def campaign_status(self,obj):
        if obj.archived_at:return 'O‘chirilgan'
        if not obj.is_active:return 'Inactive'
        if obj.starts_at>timezone.now():return 'Scheduled'
        if obj.ends_at<=timezone.now():return 'Expired'
        return 'Live'
    def preview(self,obj):
        return format_html('<img src="{}" alt="9:16 creative" style="width:108px;aspect-ratio:9/16;object-fit:cover">',obj.image.url) if obj and obj.image else '—'
    def target_readiness(self,obj):
        if not obj or not obj.product_id:return 'Category validity tekshiriladi.'
        p=obj.product
        warnings=[label for ok,label in [(p.is_active,'Product faol emas'),(p.has_base_price,'Bazaviy narx yo‘q'),(p.has_image,'Product rasmi yo‘q'),(p.has_stock,'Stock yo‘q')] if not ok]
        return '; '.join(warnings) or 'Umumiy tayyorlik OK; mijoz do‘koni bo‘yicha GET vaqtida qayta tekshiriladi.'
    def performance(self,obj):
        if not obj or not obj.pk:return 'Saqlangandan keyin ko‘rinadi.'
        data=self.summary(obj)
        return format_html('<table>{}</table>',format_html_join('', '<tr><th>{}</th><td>{}</td></tr>', ((key, display(value) if 'revenue' in key else f'{value}%' if 'conversion' in key or key=='ctr' else value) for key,value in data.items())))

# Existing production sidebar is explicit; extend only its Mini App section.
for group in getattr(settings, 'UNFOLD', {}).get('SIDEBAR', {}).get('navigation', []):
    if str(group.get('title','')) == 'Mini App':
        if not any(str(item.get('title',''))=='Kirish reklamalari' for item in group.get('items',[])):
            group.setdefault('items',[]).append({'title':'Kirish reklamalari','icon':'campaign','link':reverse_lazy('admin:tracking_entrypromotion_changelist'),'permission':lambda request:request.user.has_perm('tracking.view_entrypromotion')})
