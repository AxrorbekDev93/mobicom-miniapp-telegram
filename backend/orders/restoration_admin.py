from uuid import uuid4
from django import forms
from django.core.exceptions import PermissionDenied
from django.db import OperationalError
from django.http import HttpResponseNotAllowed
from django.shortcuts import get_object_or_404, redirect
from django.template.response import TemplateResponse
from django.urls import path, reverse
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import csrf_protect
from .models import Order
from .restoration import is_restore_admin, restore_order, RestoreConflict


class RestoreForm(forms.Form):
    reason = forms.CharField(label='Tiklash sababi', min_length=3, max_length=1000,
        strip=True, widget=forms.Textarea(attrs={'rows': 3, 'required': True}))
    confirmed = forms.BooleanField(label='Buyurtmani aktiv holatga tiklashni tasdiqlayman')
    request_id = forms.UUIDField(widget=forms.HiddenInput)
    expected_version = forms.CharField(widget=forms.HiddenInput)


class OrderRestorationAdminMixin:
    change_form_template = 'admin/orders/restore_change_form.html'

    def get_urls(self):
        return [path('<path:object_id>/restore/', self.admin_site.admin_view(self.restore_view),
            name='orders_order_restore')] + super().get_urls()

    def change_view(self, request, object_id, form_url='', extra_context=None):
        obj = self.get_object(request, object_id)
        context = dict(extra_context or {})
        context['restore_change_form_base'] = getattr(super(), 'change_form_template', None) or 'admin/change_form.html'
        context['can_restore_order'] = bool(obj and obj.status == Order.STATUS_CANCELLED and is_restore_admin(request.user))
        context['restore_order_url'] = reverse('admin:orders_order_restore', args=[object_id])
        return super().change_view(request, object_id, form_url, context)

    @method_decorator(csrf_protect)
    def restore_view(self, request, object_id):
        if not is_restore_admin(request.user):
            raise PermissionDenied
        if request.method not in ('GET', 'POST'):
            return HttpResponseNotAllowed(['GET', 'POST'])
        obj = get_object_or_404(self.get_queryset(request), pk=object_id)
        if not self.has_change_permission(request, obj):
            raise PermissionDenied
        form = RestoreForm(request.POST if request.method == 'POST' else None,
            initial={'request_id': uuid4(), 'expected_version': obj.updated_at.isoformat()})
        code = 200
        if request.method == 'POST':
            if form.is_valid():
                try:
                    order, replayed = restore_order(order_id=obj.pk, actor=request.user,
                        reason=form.cleaned_data['reason'], request_id=form.cleaned_data['request_id'],
                        expected_version=form.cleaned_data['expected_version'])
                except RestoreConflict as exc:
                    form.add_error(None, str(exc)); code = 409
                except OperationalError:
                    form.add_error(None, 'Bir vaqtdagi ombor yangilanishi yakunlanmadi. Qayta urinib ko‘ring.'); code = 409
                else:
                    self.message_user(request, 'Buyurtma tiklandi. Smartupga avtomatik yuborish bloklangan.')
                    return redirect('admin:orders_order_change', order.pk)
            else:
                code = 400
        elif obj.status != Order.STATUS_CANCELLED:
            form.add_error(None, 'Faqat bekor qilingan buyurtmani tiklash mumkin.'); code = 409
        return TemplateResponse(request, 'admin/orders/restore_confirm.html', {
            **self.admin_site.each_context(request), 'opts': self.model._meta,
            'title': 'Buyurtmani tiklash', 'original': obj, 'form': form,
            'back_url': reverse('admin:orders_order_change', args=[obj.pk]),
        }, status=code)


def install_restore_admin():
    # Keep independent admin extensions composable (same registry approach as
    # existing Kanban). It also preserves restoration if another extension
    # replaces OrderAdmin's declaration while retaining OrdersConfig.
    from django.contrib import admin
    registered = admin.site._registry.get(Order)
    if registered is not None and not isinstance(registered, OrderRestorationAdminMixin):
        base = registered.__class__
        registered.__class__ = type('OrderAdminRestorationPatched',
            (OrderRestorationAdminMixin, base), {'__module__': base.__module__})
