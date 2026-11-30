from django.contrib import admin
from django.db.models import Count
from django.http import HttpResponseRedirect
from django.utils import timezone
from django.utils.html import format_html
from unfold.forms import ActionForm
from .restoration_admin import OrderRestorationAdminMixin
from .archive_admin import OrderArchiveAdminMixin, ArchiveFilter

from stores.models import StoreUserAccess
from .models import Order, OrderItem, OrderKanban
from core.admin_list import ListPagerMixin, UzDateFieldListFilter, time_ago, titled_filter
from django.urls import reverse


# Same validated status colors as the dashboard (core/dashboard_admin.py).
ORDER_STATUS_COLORS = {"new": "#2a78d6", "confirmed": "#70e000", "processing": "#e87ba4",
                       "shipped": "#eda100", "cancelled": "#e34948", "completed": "#008300"}
# Light fills need a darker text tone to stay readable.
ORDER_STATUS_TEXT = {"confirmed": "#3d7a00"}


def _ago(value):
    seconds = int((timezone.now() - value).total_seconds())
    if seconds < 60:
        return "hozirgina"
    if seconds < 3600:
        return f"{seconds // 60} daqiqa oldin"
    if seconds < 86400:
        return f"{seconds // 3600} soat oldin"
    days = seconds // 86400
    return "kecha" if days == 1 else f"{days} kun oldin"


class StatusFilter(admin.ChoicesFieldListFilter):
    def __init__(self, field, request, params, model, model_admin, field_path):
        super().__init__(field, request, params, model, model_admin, field_path)
        self.title = "holat"


class CreatedFilter(admin.DateFieldListFilter):
    LABELS = {"Any date": "Istalgan sana", "Today": "Bugun", "Past 7 days": "So‘nggi 7 kun",
              "This month": "Shu oy", "This year": "Shu yil", "No date": "Sanasiz", "Has date": "Sanali"}

    def __init__(self, field, request, params, model, model_admin, field_path):
        super().__init__(field, request, params, model, model_admin, field_path)
        self.title = "sana"
        self.links = tuple((self.LABELS.get(str(title), title), query) for title, query in self.links)


def _allowed_store_codes_for_user(request):
    if request.user.is_superuser:
        return None
    return list(
        StoreUserAccess.objects.filter(
            user=request.user,
            is_active=True,
            store__is_active=True,
        ).values_list("store__store_code", flat=True)
    )


class StoreRestrictedOrderAdminMixin:
    def get_queryset(self, request):
        qs = super().get_queryset(request)
        store_codes = _allowed_store_codes_for_user(request)
        if store_codes is None:
            return qs
        if not store_codes:
            return qs.none()
        return qs.filter(customer__store_code__in=store_codes)


class OrderItemInline(admin.TabularInline):
    model = OrderItem
    extra = 0
    fields = (
        "product_sap_id",
        "product_name",
        "quantity",
        "final_price",
        "line_total",
        "store_code",
    )
    readonly_fields = fields
    can_delete = False
    show_change_link = False


from .transfer_admin import OrderTransferAdminMixin

@admin.register(Order)
class OrderAdmin(ListPagerMixin, OrderRestorationAdminMixin, OrderTransferAdminMixin, OrderArchiveAdminMixin, StoreRestrictedOrderAdminMixin, admin.ModelAdmin):
    # Unfold action controls require x-model bindings to show the Run button.
    action_form = ActionForm
    list_display = (
        "order_col",
        "customer_col",
        "status_col",
        "qty_col",
        "amount_col",
        "created_col",
    )
    list_display_links = ("order_col",)
    list_filter = (ArchiveFilter, ("status", StatusFilter), ("created_at", CreatedFilter))
    list_filter_sheet = True
    list_per_page = 10
    ordering = ("-created_at",)
    list_select_related = ("customer",)
    search_fields = ("order_number", "customer__full_name", "customer__store_name", "customer__sap_id")
    search_help_text = "Buyurtma raqami, do‘kon nomi, mijoz yoki SAP kodi bo‘yicha"
    list_after_template = "admin/orders/order/list_after.html"
    pager_noun = "ta buyurtma"
    readonly_fields = ("order_number", "total_qty", "total_amount", "created_at", "updated_at")
    inlines = [OrderItemInline]

    # --- list columns -------------------------------------------------------------
    @admin.display(description="Buyurtma", ordering="order_number")
    def order_col(self, obj):
        return format_html('<span class="ol-num">{}</span><span class="ol-sub">#{}</span>', obj.order_number, obj.pk)

    @admin.display(description="Mijoz", ordering="customer__store_name")
    def customer_col(self, obj):
        c = obj.customer
        name = ((getattr(c, "store_name", "") or getattr(c, "full_name", "") or "—")).strip()
        initials = "".join(w[0] for w in name.split()[:2]).upper() or "—"
        full = getattr(c, "full_name", "") or ""
        sub = " · ".join(x for x in [getattr(c, "sap_id", "") or "", full if full != name else ""] if x)
        return format_html(
            '<span class="ol-who"><span class="ol-av">{}</span><span class="ol-who-text">'
            '<span class="ol-name">{}</span><span class="ol-sub">{}</span></span></span>',
            initials, name, sub)

    @admin.display(description="Holat", ordering="status")
    def status_col(self, obj):
        color = ORDER_STATUS_COLORS.get(obj.status, "#738092")
        archived = format_html('<span class="ol-arch">Arxiv</span>') if obj.archived_at else ""
        text = ORDER_STATUS_TEXT.get(obj.status, f"color-mix(in srgb,{color} 72%,#000)")
        return format_html('<span class="ol-pill" style="--c:{};color:{}">{}</span>{}', color, text, obj.get_status_display(), archived)

    @admin.display(description="Miqdor", ordering="total_qty")
    def qty_col(self, obj):
        return format_html('<span class="ol-qty">{} <small>dona</small></span>', obj.total_qty)

    @admin.display(description="Summa", ordering="total_amount")
    def amount_col(self, obj):
        return format_html('<span class="ol-amt">{} <small>{}</small></span>', f"{obj.total_amount:,.2f}", obj.currency)

    @admin.display(description="Sana", ordering="created_at")
    def created_col(self, obj):
        local = timezone.localtime(obj.created_at)
        return format_html('<span class="ol-date">{}</span><span class="ol-sub">{}</span>',
                           local.strftime("%d.%m.%Y · %H:%M"), _ago(obj.created_at))



@admin.register(OrderItem)
class OrderItemAdmin(ListPagerMixin, admin.ModelAdmin):
    list_display = ("product_col", "order_col", "store_col", "qty_col", "price_col", "total_col", "created_col")
    list_display_links = ("product_col",)
    list_filter = (
        ("source_type", titled_filter(admin.ChoicesFieldListFilter, "manba")),
        ("price_type", titled_filter(admin.AllValuesFieldListFilter, "narx turi")),
        ("created_at", UzDateFieldListFilter),
    )
    list_filter_sheet = True
    list_per_page = 10
    ordering = ("-created_at",)
    list_select_related = ("order",)
    search_fields = ("product_name", "product_sap_id", "order__order_number", "store_code", "store_name")
    search_help_text = "Mahsulot nomi, SAP kodi, buyurtma raqami yoki do\u2018kon bo\u2018yicha"
    list_after_template = "admin/orders/orderitem/list_after.html"
    pager_noun = "ta mahsulot qatori"
    readonly_fields = ("created_at",)

    # --- list columns (same visual language as the orders list) -------------------
    def changelist_view(self, request, extra_context=None):
        self._images = None  # product images are looked up once per page, lazily
        return super().changelist_view(request, extra_context)

    def _image(self, obj):
        if self._images is None:
            self._images = {}
        if obj.product_sap_id not in self._images:
            url = ""
            try:
                from products.models import Product
                prod = Product.objects.filter(sap_id=obj.product_sap_id).only("image", "image_url").first()
                if prod is not None:
                    if prod.image:
                        try:
                            url = prod.image.url
                        except ValueError:
                            url = ""
                    url = url or (getattr(prod, "image_url", "") or "")
            except Exception:
                url = ""
            self._images[obj.product_sap_id] = url
        return self._images[obj.product_sap_id]

    @admin.display(description="Mahsulot", ordering="product_name")
    def product_col(self, obj):
        img = self._image(obj)
        thumb = format_html('<span class="ol-thumb"><img src="{}" alt="" loading="lazy"></span>', img) if img else \
            format_html('<span class="ol-thumb"><span class="material-symbols-outlined">inventory_2</span></span>')
        sub = " \u00b7 ".join(x for x in [obj.product_sap_id, obj.get_source_type_display()] if x)
        return format_html('<span class="ol-who">{}<span class="ol-who-text"><span class="ol-name">{}</span><span class="ol-sub">{}</span></span></span>',
                           thumb, obj.product_name, sub)

    @admin.display(description="Buyurtma", ordering="order__order_number")
    def order_col(self, obj):
        o = obj.order
        color = ORDER_STATUS_COLORS.get(o.status, "#738092")
        text = ORDER_STATUS_TEXT.get(o.status, f"color-mix(in srgb,{color} 72%,#000)")
        return format_html('<a class="ol-num" href="{}">{}</a><span class="ol-pill" style="--c:{};color:{};margin-top:3px">{}</span>',
                           reverse("admin:orders_order_change", args=[o.pk]), o.order_number, color, text, o.get_status_display())

    @admin.display(description="Do\u2018kon", ordering="store_name")
    def store_col(self, obj):
        return format_html('<span class="ol-name">{}</span><span class="ol-sub">{}</span>', obj.store_name or "\u2014", obj.store_code or "")

    @admin.display(description="Miqdor", ordering="quantity")
    def qty_col(self, obj):
        return format_html('<span class="ol-qty">{} <small>dona</small></span>', obj.quantity)

    @admin.display(description="Narx", ordering="final_price")
    def price_col(self, obj):
        sub = ""
        if obj.discount_percent and obj.base_price and obj.base_price != obj.final_price:
            sub = format_html('<span class="ol-sub">\u2212{}% \u00b7 <s>{}</s></span>', f"{obj.discount_percent:g}", f"{obj.base_price:,.2f}")
        return format_html('<span class="ol-qty">{}</span>{}', f"{obj.final_price:,.2f}", sub)

    @admin.display(description="Jami", ordering="line_total")
    def total_col(self, obj):
        return format_html('<span class="ol-amt">{} <small>{}</small></span>', f"{obj.line_total:,.2f}", obj.order.currency)

    @admin.display(description="Sana", ordering="created_at")
    def created_col(self, obj):
        local = timezone.localtime(obj.created_at)
        return format_html('<span class="ol-date">{}</span><span class="ol-sub">{}</span>', local.strftime("%d.%m.%Y \u00b7 %H:%M"), time_ago(obj.created_at))

    def get_queryset(self, request):
        qs = super().get_queryset(request)
        store_codes = _allowed_store_codes_for_user(request)
        if store_codes is None:
            return qs
        if not store_codes:
            return qs.none()
        return qs.filter(order__customer__store_code__in=store_codes)


import orders.kanban_admin  # noqa


@admin.register(OrderKanban)
class OrderKanbanAdmin(admin.ModelAdmin):
    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def changelist_view(self, request, extra_context=None):
        if not request.user.is_superuser:
            from django.core.exceptions import PermissionDenied
            raise PermissionDenied
        return HttpResponseRedirect("/admin/orders/order/kanban/")


from .models import OrderTransfer
@admin.register(OrderTransfer)
class OrderTransferAdmin(admin.ModelAdmin):
    list_display = ('original','replacement','actor','destination_store_code','created_at','message_cleaned')
    readonly_fields = ('original','replacement','actor','from_customer_id_snapshot','to_customer_id_snapshot','destination_store_code','note','created_at','message_cleaned')
    def has_add_permission(self,request):return False
    def has_change_permission(self,request,obj=None):return request.user.is_superuser
    def has_delete_permission(self,request,obj=None):return False
    def has_view_permission(self,request,obj=None):return request.user.is_superuser

from .models import OrderReassignment
@admin.register(OrderReassignment)
class OrderReassignmentAdmin(admin.ModelAdmin):
    list_display = ('order','actor','from_customer_id_snapshot','to_customer_id_snapshot','destination_store_code','created_at','message_cleaned')
    readonly_fields = ('order','actor','request_key','from_customer_id_snapshot','to_customer_id_snapshot','destination_store_code','note','before','after','created_at','message_cleaned')
    def has_add_permission(self,request):return False
    def has_change_permission(self,request,obj=None):return request.user.is_superuser
    def has_delete_permission(self,request,obj=None):return False
    def has_view_permission(self,request,obj=None):return request.user.is_superuser
