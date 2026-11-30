from django.urls import path

from .views import (
    ReportsCustomersAPIView,
    ReportsFiltersAPIView,
    ReportsInsightsAPIView,
    ReportsOverviewAPIView,
    ReportsProductsAPIView,
    ReportsStatusesAPIView,
    ReportsStoresAPIView,
)

urlpatterns = [
    path("overview/", ReportsOverviewAPIView.as_view(), name="reports-overview"),
    path("statuses/", ReportsStatusesAPIView.as_view(), name="reports-statuses"),
    path("customers/", ReportsCustomersAPIView.as_view(), name="reports-customers"),
    path("stores/", ReportsStoresAPIView.as_view(), name="reports-stores"),
    path("products/", ReportsProductsAPIView.as_view(), name="reports-products"),
    path("filters/", ReportsFiltersAPIView.as_view(), name="reports-filters"),
    path("insights/", ReportsInsightsAPIView.as_view(), name="reports-insights"),
]
