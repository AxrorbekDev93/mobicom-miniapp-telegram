"""Telegram-authenticated adapter for the existing Mobile Category Sections contract."""
from rest_framework.views import APIView
from rest_framework.response import Response
from customers.models import Customer
from .models import CategorySection
from .serializers import CategorySerializer
from .campaign_access import CampaignScopedResponseMixin


class CategoryLayoutAPIView(CampaignScopedResponseMixin, APIView):
    # Telegram middleware verifies initData, exactly as other legacy catalogue routes.
    def get(self, request):
        telegram_id = getattr(request, 'telegram_id', None)
        customer = Customer.objects.filter(telegram_id=telegram_id, is_active=True).first() if telegram_id else None
        if customer is None:
            return Response({'error': 'AUTH_REQUIRED'}, status=403)
        from .visibility import visible_configs
        sections = visible_configs(CategorySection.objects.filter(is_active=True), customer).prefetch_related('items__category').order_by('sort_order', 'id')
        from .campaign_access import hidden_campaign_category_ids
        hidden_campaigns = hidden_campaign_category_ids(customer)
        result = []
        for section in sections:
            items = sorted((item for item in section.items.all() if item.category.is_active and item.category_id not in hidden_campaigns), key=lambda item: (item.position, item.id))
            if not items and any(item.category_id in hidden_campaigns for item in section.items.all()):
                continue
            result.append({'id': section.id, 'title': section.title,
                           'layout_preset': section.layout_preset, 'sort_order': section.sort_order,
                           'categories': [{'position': item.position, 'category': CategorySerializer(item.category, context={'customer': customer, 'request': request}).data} for item in items]})
        response = Response({'sections': result})
        response['Cache-Control'] = 'private, no-store'
        return response
