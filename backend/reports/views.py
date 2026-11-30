from rest_framework.permissions import IsAdminUser
from rest_framework.response import Response
from rest_framework.views import APIView

from .selectors import (
    get_action_insights,
    get_customers_data,
    get_overview_data,
    get_products_data,
    get_statuses_data,
    get_stores_data,
    get_store_choices,
)


def _filters(request):
    return {
        "date_from": request.GET.get("from") or None,
        "date_to": request.GET.get("to") or None,
        "store_code": request.GET.get("store") or None,
    }


class ReportsOverviewAPIView(APIView):
    permission_classes = [IsAdminUser]

    def get(self, request):
        return Response(get_overview_data(**_filters(request)))


class ReportsStatusesAPIView(APIView):
    permission_classes = [IsAdminUser]

    def get(self, request):
        return Response({"results": get_statuses_data(**_filters(request))})


class ReportsCustomersAPIView(APIView):
    permission_classes = [IsAdminUser]

    def get(self, request):
        return Response(get_customers_data(**_filters(request)))


class ReportsStoresAPIView(APIView):
    permission_classes = [IsAdminUser]

    def get(self, request):
        return Response({"results": get_stores_data(**_filters(request))})


class ReportsProductsAPIView(APIView):
    permission_classes = [IsAdminUser]

    def get(self, request):
        return Response(get_products_data(**_filters(request)))


class ReportsFiltersAPIView(APIView):
    permission_classes = [IsAdminUser]

    def get(self, request):
        return Response({
            "stores": get_store_choices(),
        })


class ReportsInsightsAPIView(APIView):
    permission_classes = [IsAdminUser]

    def get(self, request):
        return Response({
            "results": get_action_insights(**_filters(request))
        })
