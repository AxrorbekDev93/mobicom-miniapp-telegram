from customers.models import Customer
from django.db import models
from django import forms
from django.urls import path, reverse
from django.shortcuts import redirect
from django.utils.html import format_html
from django.contrib import admin

# Register your models here.

from .models import SaleGroup


@admin.register(SaleGroup)
class SaleGroupAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "name",
        "store",
        "group_id",
        "is_active",
    )
    list_filter = ("is_active",)
    search_fields = ("name", "group_id", "store__name", "store__store_code")
    fields = (
        "store",
        "name",
        "group_id",
        "is_active",
        "new_topic_id",
        "confirmed_topic_id",
        "processing_topic_id",
        "shipped_topic_id",
        "completed_topic_id",
        "cancelled_topic_id",
    )

from .models import BroadcastMessage, BroadcastLog
from .services import send_broadcast_message



class BroadcastMessageAdminForm(forms.ModelForm):
    catalog_destination = forms.CharField(label='Kategoriya yoki maxsus to‘plam', required=False,
        widget=forms.Select(attrs={'class':'admin-autocomplete','data-ajax--url':'/admin/notifications/broadcastmessage/catalog-targets/',
            'data-app-label':'notifications','data-model-name':'broadcastmessage','data-field-name':'webapp_category',
            'data-allow-clear':'true','data-placeholder':'Kategoriya yoki maxsus to‘plamni qidiring'}))
    class Meta:
        model = BroadcastMessage
        fields = "__all__"
        widgets = {
            "title": forms.TextInput(attrs={
                "placeholder": "Sarlavha kiriting",
                "style": "background:#fff;color:#111;padding:12px 14px;border:1px solid #d1d5db;border-radius:10px;width:100%;"
            }),
            "message": forms.Textarea(attrs={
                "placeholder": "Xabar matnini shu yerga yozing",
                "rows": 8,
                "style": "background:#fff;color:#111;padding:12px 14px;border:1px solid #d1d5db;border-radius:10px;width:100%;min-height:180px;"
            }),
            "region": forms.TextInput(attrs={
                "placeholder": "Masalan: Farg'ona",
                "style": "background:#fff;color:#111;padding:12px 14px;border:1px solid #d1d5db;border-radius:10px;width:100%;"
            }),
            "store_code": forms.TextInput(attrs={
                "placeholder": "Masalan: 44",
                "style": "background:#fff;color:#111;padding:12px 14px;border:1px solid #d1d5db;border-radius:10px;width:100%;"
            }),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['webapp_destination'].choices = [('home','Mini App bosh sahifasi'),('category','Kategoriya yoki maxsus to‘plam'),('product','Aniq mahsulot')]
        selected='';label=''
        if self.instance.webapp_destination == 'collection' and self.instance.webapp_collection_id:
            selected=f'collection:{self.instance.webapp_collection_id}';label=self.instance.webapp_collection.collection_name+' — Maxsus to‘plam'
            self.initial['webapp_destination']='category'
        elif self.instance.webapp_destination == 'category' and self.instance.webapp_category_id:
            selected=f'category:{self.instance.webapp_category_id}';label=self.instance.webapp_category.name
        if self.is_bound and self.data.get('catalog_destination'):
            from .catalog_targets import selected_target
            try:
                selected_kind, selected_object = selected_target(self.data['catalog_destination'])
                selected=self.data['catalog_destination']
                label=selected_object.name if selected_kind=='category' else selected_object.collection_name+' — Maxsus to‘plam'
            except forms.ValidationError: pass
        self.fields['catalog_destination'].widget.choices=[('','')]+([(selected,label)] if selected else [])
        self.initial['catalog_destination']=selected
        if "customer" in self.fields:
            self.fields["customer"].help_text = "Agar shu joyda mijoz tanlansa, xabar faqat shu mijozga yuboriladi."
        if self._meta.model is BroadcastMessage:
            from .audience import region_choices, store_choices, normalize_region
            self.fields['region']=forms.ChoiceField(label='Viloyat / hudud',required=False,choices=region_choices(self.instance.region))
            self.fields['region'].help_text='Faqat tanlangan viloyatdagi do‘konlar mijozlariga yuboriladi. Bo‘sh — barcha hududlar.'
            self.initial['region']=normalize_region(self.initial.get('region') or '')
            self.fields['store_code']=forms.ChoiceField(label='Do‘kon',required=False,choices=store_choices(self.instance.store_code))
            self.fields['store_code'].help_text='Do‘kon tanlansa faqat shu koddagi mijozlar olinadi. Distribyutsa uchun viloyat qo‘llanmaydi.'
            self.fields['target_all'].label='Barcha faol mijozlar (tanlangan hudud/do‘kon doirasida)'
            self.fields['target_active'].label='Faqat faol mijozlar'
            self.fields['target_has_orders'].label='Faqat buyurtmasi bor mijozlar'

    def clean(self):
        data=super().clean()
        kind=data.get('webapp_destination')
        category=collection=None
        if kind == 'category':
            from .catalog_targets import selected_target
            value=data.get('catalog_destination','')
            if data.get('include_webapp_button') or value:
                try: target_kind,target=selected_target(value)
                except forms.ValidationError as error: self.add_error('catalog_destination',error)
                else:
                    if target_kind=='category':category=target
                    else:collection=target;data['webapp_destination']='collection'
        data['webapp_category']=category;data['webapp_collection']=collection
        self.instance.webapp_category=category;self.instance.webapp_collection=collection
        if self._meta.model is BroadcastMessage:
            from .audience import normalize_region
            from stores.models import Store
            data['region']=normalize_region(data.get('region') or '')
            store=Store.objects.filter(store_code=data.get('store_code') or '').first()
            if store and not store.broadcast_region:
                data['region']=''
            elif store and data['region'] and store.broadcast_region != data['region']:
                self.add_error('store_code','Tanlangan do‘kon bu viloyatga tegishli emas.')
            if data.get('customer'):
                customer=data['customer']
                if data.get('store_code') and customer.store_code != data['store_code']:
                    self.add_error('customer','Mijoz tanlangan do‘konga tegishli emas.')
                elif data['region'] and data['region']!='viloyat' and not Store.objects.filter(store_code=customer.store_code,broadcast_region=data['region']).exists():
                    self.add_error('customer','Mijoz tanlangan viloyatga tegishli emas.')
        return data

from .broadcast_console import BroadcastConsoleMixin, build_console_form
BroadcastConsoleForm = build_console_form(BroadcastMessageAdminForm)

@admin.register(BroadcastMessage)
class BroadcastMessageAdmin(BroadcastConsoleMixin, admin.ModelAdmin):
    change_list_template = "admin/notifications/broadcastmessage/change_list.html"
    form = BroadcastConsoleForm
    list_display = ("title", "status", "target_all", "target_active", "target_has_orders", "region", "store_code", "customer", "created_at", "sent_at")
    list_filter = ("status", "target_all", "target_active", "target_has_orders", "region")
    search_fields = ("title", "message", "region", "store_code", "customer__full_name", "customer__phone", "customer__telegram_id")
    actions = ["send_selected_broadcasts", "retry_selected_broadcasts"]
    autocomplete_fields = ("customer", "webapp_product")
    readonly_fields = ("admin_actions_block", "audience_preview", "status", "sent_at")
    fields = (
        "title",
        "message",
        "image",
        "customer",
        "audience_scope",
        "cart_filter",
        "target_all",
        "target_active",
        "target_has_orders",
        "region",
        "store_code",
        "audience_preview",
        "include_webapp_button",
        "webapp_destination",
        "catalog_destination",
        "webapp_product",
        "status",
        "sent_at",
        "admin_actions_block",
    )

    class Media:
        js = ('notifications/broadcast_console_v1.js',)

    def send_selected_broadcasts(self, request, queryset):
        return self.enqueue_selected(request, queryset, retry=False)
    send_selected_broadcasts.short_description = 'Tanlanganlarni navbatga qo‘yish'

    def retry_selected_broadcasts(self, request, queryset):
        return self.enqueue_selected(request, queryset, retry=True)
    retry_selected_broadcasts.short_description = 'Yuborilmaganlarga davom ettirish'

    def formfield_for_choice_field(self, db_field, request, **kwargs):
        return super().formfield_for_choice_field(db_field, request, **kwargs)

    def get_urls(self):
        urls = super().get_urls()
        custom_urls = [
            path("audience-preview/",self.admin_site.admin_view(self.audience_preview_view),name="notifications_broadcast_audience_preview"),
            path('catalog-targets/', self.admin_site.admin_view(self.catalog_targets_view), name='notifications_broadcast_catalog_targets'),
            path("<int:object_id>/send-now/", self.admin_site.admin_view(self.send_now_view), name="notifications_broadcast_send_now"),
            path("<int:object_id>/retry-send/", self.admin_site.admin_view(self.retry_send_view), name="notifications_broadcast_retry_send"),
            path("<int:object_id>/send-test/", self.admin_site.admin_view(self.send_test_view), name="notifications_broadcast_send_test"),
        ]
        return self.console_urls() + custom_urls + urls

    def catalog_targets_view(self, request):
        from .catalog_targets import catalog_targets_response
        if not (self.has_change_permission(request) or self.has_add_permission(request)):
            from django.http import JsonResponse
            return JsonResponse({'error':'PERMISSION_DENIED'},status=403)
        return catalog_targets_response(request)

    def audience_preview_view(self,request):
        from .audience import preview_response
        if not (self.has_change_permission(request) or self.has_add_permission(request)):
            from django.http import JsonResponse
            return JsonResponse({'error':'PERMISSION_DENIED'},status=403)
        return preview_response(request)

    def audience_preview(self,obj):
        from .audience import select_customers
        from stores.models import Store
        import json
        count=select_customers(obj or BroadcastMessage()).count()
        regions=dict(Store.objects.values_list('store_code','broadcast_region'))
        return format_html('<div id="broadcast-audience-preview" aria-live="polite" data-url="{}" data-regions="{}">Tanlangan auditoriya: {} ta mijoz</div>',
            reverse('admin:notifications_broadcast_audience_preview'),json.dumps(regions),count)
    audience_preview.short_description='Xabar kimlarga boradi'

    def admin_actions_block(self, obj):
        if not obj or not obj.pk:
            return "Avval broadcastni saqlang, keyin yuborish tugmalari chiqadi."
        send_url = reverse("admin:notifications_broadcast_send_now", args=[obj.pk])
        retry_url = reverse("admin:notifications_broadcast_retry_send", args=[obj.pk])
        test_url = reverse("admin:notifications_broadcast_send_test", args=[obj.pk])
        return format_html(
            '<a class="button" href="{}" style="margin-right:8px;background:#16a34a;color:white;padding:8px 12px;border-radius:8px;">Hozir yuborish</a>'
            '<a class="button" href="{}" style="margin-right:8px;background:#2563eb;color:white;padding:8px 12px;border-radius:8px;">Qayta yuborish</a>'
            '<a class="button" href="{}" style="background:#f59e0b;color:white;padding:8px 12px;border-radius:8px;">Test yuborish</a>',
            send_url, retry_url, test_url
        )
    admin_actions_block.short_description = "Broadcast boshqaruvi"

    def send_test_view(self, request, object_id):
        self.message_user(request, "Test yuborish hozircha o‘chirildi. Avval customer field modelga to‘g‘ri ulanadi.")
        return redirect(f"/admin/notifications/broadcastmessage/{object_id}/change/")


@admin.register(BroadcastLog)
class BroadcastLogAdmin(admin.ModelAdmin):
    list_display = ("broadcast", "telegram_id", "status", "sent_at")
    list_filter = ("status", "sent_at")
    search_fields = ("telegram_id", "error")


from .models import DirectMessage
from .services import send_direct_message


class DirectMessageAdminForm(BroadcastMessageAdminForm):
    class Meta(BroadcastMessageAdminForm.Meta):
        model = DirectMessage

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['catalog_destination'].widget.attrs.update({
            'data-ajax--url':'/admin/notifications/directmessage/catalog-targets/',
            'data-model-name':'directmessage'})
        self.fields['customer'].help_text='Xabar yuboriladigan mijozni tanlang.'


@admin.register(DirectMessage)
class DirectMessageAdmin(admin.ModelAdmin):
    form = DirectMessageAdminForm
    change_list_template = "admin/notifications/directmessage/change_list.html"
    list_display = ("customer", "status", "created_at", "sent_at")
    search_fields = ("customer__full_name", "customer__phone", "customer__telegram_id", "customer__sap_id", "customer__store_name", "customer__store_code")
    autocomplete_fields = ("customer", "webapp_product")

    readonly_fields = ("sent_at", "direct_actions_block")

    fields = (
        "customer",
        "message",
        "image",
        "include_webapp_button",
        "webapp_destination",
        "catalog_destination",
        "webapp_product",
        "status",
        "sent_at",
        "direct_actions_block",
    )

    class Media:
        js = ('notifications/js/broadcast_webapp_catalog_destination.js',)

    def catalog_targets_view(self, request):
        from .catalog_targets import catalog_targets_response
        if not (self.has_change_permission(request) or self.has_add_permission(request)):
            from django.http import JsonResponse
            return JsonResponse({'error':'PERMISSION_DENIED'},status=403)
        return catalog_targets_response(request)

    def get_urls(self):
        from django.urls import path
        urls = super().get_urls()
        custom = [
            path("catalog-targets/", self.admin_site.admin_view(self.catalog_targets_view), name="notifications_directmessage_catalog_targets"),
            path("<int:object_id>/send/", self.admin_site.admin_view(self.send_view), name="notifications_directmessage_send"),
        ]
        return custom + urls

    def send_view(self, request, object_id):
        from django.shortcuts import redirect
        obj = DirectMessage.objects.get(pk=object_id)
        send_direct_message(obj)
        self.message_user(request, "Xabar yuborildi")
        return redirect(f"/admin/notifications/directmessage/{object_id}/change/")

    def direct_actions_block(self, obj):
        if not obj or not obj.pk:
            return "Avval xabarni saqlang, keyin yuborish tugmasi chiqadi."
        send_url = reverse("admin:notifications_directmessage_send", args=[obj.pk])
        return format_html(
            '<a class="button" href="{}" style="background:#16a34a;color:white;padding:10px 14px;border-radius:8px;">Yuborish</a>',
            send_url
        )
    direct_actions_block.short_description = "Direct xabar boshqaruvi"
