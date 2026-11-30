from rest_framework.views import APIView
from rest_framework.response import Response

from .models import HomeHeroBanner
from .serializers import HomeHeroBannerSerializer
from .campaign_access import CampaignScopedResponseMixin


class HomeHeroBannerAPIView(CampaignScopedResponseMixin, APIView):
    def get(self, request):
        qs = HomeHeroBanner.objects.filter(is_active=True).select_related("destination_product", "destination_category").order_by("order", "-id")
        from .campaign_access import customer_for_campaign, hidden_campaign_category_ids
        qs = qs.exclude(destination_category_id__in=hidden_campaign_category_ids(customer_for_campaign(request)))

        if request.GET.get("all") in ("1", "true", "yes"):
            data = HomeHeroBannerSerializer(qs, many=True, context={"request": request}).data
            return Response({"banners": data})

        banner = qs.first()
        if not banner:
            return Response({"banner": None})

        data = HomeHeroBannerSerializer(banner, context={"request": request}).data
        return Response(data)


from django.http import FileResponse, Http404


def HomeHeroBannerImageAPIView(request):
    banner = (
        HomeHeroBanner.objects
        .filter(is_active=True)
        .order_by("order", "-id")
        .first()
    )

    if not banner:
        raise Http404("Active hero banner not found")

    image = banner.mobile_image or banner.image

    if not image:
        raise Http404("Hero image not found")

    response = FileResponse(
        image.open("rb"),
        content_type="image/png",
    )

    response["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
    response["Pragma"] = "no-cache"
    response["Expires"] = "0"

    return response
