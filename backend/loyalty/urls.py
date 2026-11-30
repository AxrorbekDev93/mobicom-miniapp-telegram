from django.urls import path
from .api import LoyaltyAPIView
urlpatterns=[path('',LoyaltyAPIView.as_view())]
