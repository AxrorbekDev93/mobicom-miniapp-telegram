"""Campaign-scoped, additive product selection for visual groups."""
from collections import Counter
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.paginator import Paginator
from django.db import transaction
from django.http import Http404, HttpResponseRedirect
from django.template.response import TemplateResponse
from django.urls import reverse
from django.contrib import messages
from .models import Product
from .campaign_models import CampaignProduct, CampaignGroupProduct, CampaignVisualGroup
from .campaign_catalog import campaign_product_ids


def product_group(product):
    try:
        configured = product.assortment_profile.product_group.strip()
    except (AttributeError, Product.assortment_profile.RelatedObjectDoesNotExist):
        configured = ''
    if configured:
        return configured
    words = product.name.split()
    prefix = ' '.join(words[:2]).casefold()
    pairs = {'ekran shisha': 'Ekran Shisha', 'avto holder': 'Avto Holder',
             'power bank': 'Power Bank', 'smart watch': 'Smart Watch',
             'car bluetooth': 'Car Bluetooth', 'wireless charger': 'Wireless Charger',
             'zaryadka avto': 'Zaryadka Avto', 'zaryadka wireless': 'Zaryadka Wireless',
             'shisha camera': 'Shisha Camera', 'smart ochki': 'Smart Ochki',
             'mobile kamera': 'Mobile Kamera'}
    if prefix in pairs:
        return pairs[prefix]
    first = words[0].casefold() if words else ''
    return {'usb': 'USB', 'airpods': 'Airpods'}.get(first, first.capitalize() or 'Boshqa')


def scoped_products(group):
    return list(Product.objects.filter(pk__in=campaign_product_ids(group.campaign))
                .select_related('assortment_profile').order_by('name', 'id'))


def add_products(group, product_ids):
    """Recheck membership inside the transaction; never replace existing links."""
    with transaction.atomic():
        group = CampaignVisualGroup.objects.select_for_update().select_related('campaign').get(pk=group.pk)
        allowed = set(campaign_product_ids(group.campaign))
        selected = set(product_ids)
        if not selected or not selected <= allowed:
            raise ValidationError('Faqat shu aksiyadagi mahsulotlarni tanlang.')
        added = 0
        for product_id in sorted(selected):
            member, _ = CampaignProduct.objects.get_or_create(campaign=group.campaign, product_id=product_id)
            _, created = CampaignGroupProduct.objects.get_or_create(group=group, campaign_product=member)
            added += int(created)
        return added


def picker_view(model_admin, request, object_id):
    group = model_admin.get_object(request, object_id)
    if group is None:
        raise Http404
    if not model_admin.has_change_permission(request, group):
        raise PermissionDenied
    products = scoped_products(group)
    counts = Counter(product_group(p) for p in products)
    selected_group = request.GET.get('group', '')
    query = request.GET.get('q', '').strip()[:200]
    filtered = [p for p in products if (not selected_group or product_group(p) == selected_group)
                and (not query or query.casefold() in p.name.casefold() or query.casefold() in p.sap_id.casefold())]
    if request.method == 'POST':
        try:
            if request.POST.get('action') == 'add_filtered':
                # Never accidentally add the whole campaign from an unfiltered page.
                if not selected_group or selected_group not in counts:
                    raise ValidationError('Avval mahsulot guruhini tanlang.')
                ids = [p.pk for p in filtered]
            elif request.POST.get('action') == 'add_selected':
                raw_ids = request.POST.getlist('products')
                if len(raw_ids) > len(products) or any(not x.isascii() or not x.isdigit() or len(x) > 16 for x in raw_ids):
                    raise ValidationError('Mahsulot tanlovi noto‘g‘ri.')
                ids = [int(x) for x in raw_ids]
            else:
                raise ValidationError('Amalni tanlang.')
            added = add_products(group, ids)
            model_admin.message_user(request, f'{added} ta mahsulot qo‘shildi. Oldingi tanlovlar saqlandi; takroriy yozuv yaratilmadi.', messages.SUCCESS)
            return HttpResponseRedirect(request.get_full_path())
        except ValidationError as exc:
            model_admin.message_user(request, ' '.join(exc.messages), messages.ERROR)
    assigned = set(group.product_items.values_list('campaign_product__product_id', flat=True))
    page = Paginator(filtered, 50).get_page(request.GET.get('page'))
    for product in page:
        product.picker_group = product_group(product)
        product.picker_selected = product.pk in assigned
    params = request.GET.copy(); params.pop('page', None)
    context = {**model_admin.admin_site.each_context(request), 'opts': model_admin.model._meta,
               'title': f'{group.title} — mahsulotlarni tanlash', 'group_object': group,
               'campaign_total': len(products), 'assigned_total': len(assigned),
               'groups': sorted(counts.items(), key=lambda pair: pair[0].casefold()),
               'selected_group': selected_group, 'query': query, 'page_obj': page,
               'filtered_total': len(filtered), 'page_query': params.urlencode(),
               'back_url': reverse('admin:products_campaignvisualgroup_change', args=[group.pk])}
    return TemplateResponse(request, 'admin/products/campaignvisualgroup/product_picker.html', context)
