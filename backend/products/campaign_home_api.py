"""Read-only home campaign shelf, using the existing catalog and preview policy."""
from decimal import Decimal, ROUND_DOWN

from django.utils import timezone
from rest_framework.response import Response
from rest_framework.views import APIView

from core.currency import default_currency
from .campaign_access import CampaignScopedResponseMixin, can_view_campaign, customer_for_campaign
from .campaign_catalog import campaign_product_ids
from .campaign_models import CampaignCategory
from .home_promotion_models import HomePromotion
from .models import Product
from .serializers import ProductSerializer
from .views import _local_store_ready_only


HOME_PRODUCT_LIMIT = 12


class HomeCampaignProductsAPIView(CampaignScopedResponseMixin, APIView):
    def get(self, request):
        if not getattr(request, 'telegram_id', None):
            return Response({'detail': 'Authentication required'}, status=401)
        customer = customer_for_campaign(request)
        if customer is None:
            return Response({'detail': 'Customer not found'}, status=404)
        now = timezone.now()
        payload = {'enabled': False, 'server_time': now.isoformat(), 'sections': []}
        if not can_view_campaign(customer):
            return Response(payload)

        # Reuse the same live campaign clock as the home promotion. Never invent
        # a marketing deadline from the reference screenshot.
        promotion = next((card for card in HomePromotion.objects.filter(
            kind=HomePromotion.CAMPAIGN, is_active=True, settings__enabled=True,
        ) if card.phase(now) in ('upcoming', 'active')), None)
        clock = ({'starts_at': promotion.starts_at.isoformat(),
                  'ends_at': promotion.ends_at.isoformat()} if promotion else None)

        from .visibility import visible_configs
        from .campaign_access import hidden_campaign_category_ids
        hidden_categories = hidden_campaign_category_ids(customer)
        campaigns = visible_configs(CampaignCategory.objects.select_related('category').filter(
            is_active=True, category__is_active=True,
        ), customer).exclude(category_id__in=hidden_categories)
        for campaign in campaigns.order_by('pk'):
            ids = campaign_product_ids(campaign)
            by_id = {p.pk: p for p in Product.objects.filter(
                pk__in=ids, is_active=True, currency=default_currency(),
            ).select_related('category')}
            ordered = [by_id[pk] for pk in ids if pk in by_id]
            # Preserve curated SKU order and the category's canonical stock,
            # image and price eligibility; no variant substitution.
            ready = _local_store_ready_only(ordered, customer)
            if not ready:
                continue
            rows = ProductSerializer(ready[:HOME_PRODUCT_LIMIT], many=True,
                context={'customer': customer, 'request': request}).data
            maximum_discount = Decimal('0')
            for row in rows:
                old = Decimal(str(row['base_price']))
                price = Decimal(str(row['final_price']))
                if old > 0 and price < old:
                    declared = Decimal(str(row['discount_percent'] or '0'))
                    percent = declared if 0 < declared <= 100 else (1 - price / old) * 100
                    maximum_discount = max(maximum_discount, percent)
            payload['sections'].append({
                'id': campaign.pk, 'category_id': campaign.category_id,
                'category_name': campaign.category.name, 'title': 'Xaridga ulguring',
                'max_discount_percent': str(maximum_discount.quantize(Decimal('1'), rounding=ROUND_DOWN)),
                'total': len(ready), 'items': rows, 'clock': clock,
            })
        payload['enabled'] = bool(payload['sections'])
        return Response(payload)
