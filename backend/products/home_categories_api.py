from rest_framework.views import APIView
from rest_framework.response import Response
from .models import HomeShortcut, HomeCategorySettings
from .campaign_access import CampaignScopedResponseMixin

class HomeCategoriesAPIView(CampaignScopedResponseMixin, APIView):
    def get(self, request):
        # Existing Telegram middleware remains authoritative for this endpoint.
        if not getattr(request, "telegram_id", None):
            return Response({"detail": "telegram_id is required"}, status=403)
        # configured=True is intentional even when empty: older clients must
        # never fall back to the general catalog after curated rows are removed.
        enabled = HomeCategorySettings.is_enabled()
        if not enabled:
            return Response({"configured": True, "enabled": False, "items": []})
        configs = HomeShortcut.objects.filter(is_home_category=True)
        items = configs.filter(is_active=True, category__is_active=True).select_related("category").order_by("sort_order", "id")
        from .campaign_access import customer_for_campaign, hidden_campaign_category_ids
        items = items.exclude(category_id__in=hidden_campaign_category_ids(customer_for_campaign(request)))
        return Response({"configured": True, "enabled": True, "items": [{
            "id": obj.pk, "category_id": obj.category_id,
            "name": obj.category.name, "slug": obj.category.slug,
            "image_url": request.build_absolute_uri(obj.image.url) if obj.image else "",
            "background_color": obj.background_color, "text_color": obj.text_color,
            "sort_order": obj.sort_order,
        } for obj in items]})
