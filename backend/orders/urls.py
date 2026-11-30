from django.urls import path
from .views import (
    CreateOrderAPIView,
    OrderListAPIView,
    OrderDetailAPIView,
    CancelOrderAPIView,
    UpdateOrderStatusAPIView,
)

urlpatterns = [
    path("orders/create/", CreateOrderAPIView.as_view()),
    path("orders/", OrderListAPIView.as_view()),
    path("orders/<str:order_number>/", OrderDetailAPIView.as_view()),
    path("orders/<str:order_number>/cancel/", CancelOrderAPIView.as_view()),
    path("orders/<str:order_number>/status/", UpdateOrderStatusAPIView.as_view()),
]
