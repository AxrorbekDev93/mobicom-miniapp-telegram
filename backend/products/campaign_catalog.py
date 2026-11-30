"""Resolve campaign membership without changing prices, stock, or product categories."""
import re
from .campaign_models import CampaignCategory, CampaignProduct, CampaignVisualGroup


class CampaignUnavailable(ValueError):
    pass


def resolve_campaign(category_id, group_id=None, *, customer=None):
    if group_id is not None and (not category_id or not re.fullmatch(r'[1-9][0-9]{0,15}', group_id)):
        raise CampaignUnavailable('INVALID_CAMPAIGN_GROUP')
    campaign = CampaignCategory.objects.select_related('category').filter(category_id=category_id).first() if category_id else None
    from .campaign_access import can_view_campaign
    if campaign and (not campaign.is_active or not campaign.category.is_active or not can_view_campaign(customer, campaign)):
        raise CampaignUnavailable('CAMPAIGN_UNAVAILABLE')
    selected = None
    if group_id is not None:
        if not campaign:
            raise CampaignUnavailable('CAMPAIGN_GROUP_UNAVAILABLE')
        selected = CampaignVisualGroup.objects.filter(campaign=campaign, pk=group_id, is_active=True).exclude(image='').first()
        if selected is None:
            raise CampaignUnavailable('CAMPAIGN_GROUP_UNAVAILABLE')
    return campaign, selected


def campaign_product_ids(campaign, selected=None):
    members = CampaignProduct.objects.filter(campaign=campaign)
    if selected:
        # Campaign restriction is retained even if malformed rows are inserted outside admin.
        members = members.filter(group_items__group=selected)
        return list(members.order_by('group_items__position', 'group_items__id').values_list('product_id', flat=True))
    # The campaign page also represents its ordinary category. Keep curated
    # ordering first, then append category members without duplicating SKUs.
    # Highlight/card selections above remain limited to their curated members.
    from .models import Product
    curated_ids = list(members.order_by('position', 'id').values_list('product_id', flat=True))
    category_ids = Product.objects.filter(category_id=campaign.category_id).order_by(
        '-category_sort_order', 'name', 'id'
    ).values_list('id', flat=True)
    return list(dict.fromkeys([*curated_ids, *category_ids]))


def campaign_payload(campaign, request, selected=None):
    def image_url(field):
        try:
            return request.build_absolute_uri(field.url) if field else ''
        except ValueError:
            return ''
    circles, cards = [], []
    for group in campaign.visual_groups.filter(is_active=True).exclude(image='').order_by('position', 'id'):
        record = {'id': group.pk, 'title': group.title, 'image_url': image_url(group.image)}
        if group.kind == CampaignVisualGroup.CIRCLE:
            circles.append(record)
        elif group.kind == CampaignVisualGroup.CARD and len(cards) < 9:
            cards.append(record)
    return {'id': campaign.pk, 'category_id': campaign.category_id, 'title': campaign.title,
            'banner_image_url': image_url(campaign.banner_image), 'circles': circles, 'cards': cards,
            'selected_group': {'id': selected.pk, 'title': selected.title} if selected else None}
