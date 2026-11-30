"""Per-campaign and section visibility; no global date or administrator bypass."""
from django.utils import timezone



def private_campaign_response(response):
    from django.utils.cache import patch_vary_headers
    response['Cache-Control'] = 'private, no-store'
    patch_vary_headers(response, ['Authorization'])
    return response


class CampaignScopedResponseMixin:
    def finalize_response(self, *args, **kwargs):
        return private_campaign_response(super().finalize_response(*args, **kwargs))


def can_view_campaign(customer, campaign=None):
    from .visibility import approved, visible_to_customer
    if not approved(customer):
        return False
    return campaign is None or (campaign.is_active and visible_to_customer(campaign, customer))


def customer_for_campaign(request):
    from customers.models import Customer
    telegram_id = getattr(request, 'telegram_id', None)
    return Customer.objects.filter(telegram_id=telegram_id, is_active=True).first() if telegram_id else None


def hidden_campaign_category_ids(customer):
    """Shared category visibility for all catalogue, banner and mobile routes."""
    from .campaign_models import CampaignCategory
    from .models import CategorySection, CategorySectionItem
    from .visibility import visible_configs
    campaigns = CampaignCategory.objects.all()
    visible_campaigns = visible_configs(campaigns.filter(is_active=True), customer)
    hidden = set(campaigns.exclude(pk__in=visible_campaigns.values('pk')).values_list('category_id', flat=True))
    restricted_categories = set(CategorySectionItem.objects.exclude(
        section__visibility_mode='public').values_list('category_id', flat=True))
    if restricted_categories:
        # A category deliberately listed in another public section stays public there.
        permitted_sections = visible_configs(CategorySection.objects.all(), customer)
        permitted_categories = set(CategorySectionItem.objects.filter(
            section__in=permitted_sections, category_id__in=restricted_categories,
        ).values_list('category_id', flat=True))
        hidden.update(restricted_categories - permitted_categories)
    return hidden
