from django.urls import path
from .views import MeAPIView
from .first_purchase_api import FirstPurchasesAPIView

from .offline_api import OfflineHistoryAPIView, PurchasedProductsAPIView

urlpatterns = [
    path("offline-purchases/", OfflineHistoryAPIView.as_view()),
    path("offline-purchases/<int:pk>/", OfflineHistoryAPIView.as_view()),
    path("purchased-products/", PurchasedProductsAPIView.as_view()),
    path("first-purchases/", FirstPurchasesAPIView.as_view()),
    path("me/", MeAPIView.as_view()),
]

from .offline_api import FrequentProductsAPIView
urlpatterns += [path("frequent-products/", FrequentProductsAPIView.as_view(), name="frequent-products")]
