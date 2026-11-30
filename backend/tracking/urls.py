from django.urls import path
from .views import MiniAppEventTrackAPIView

urlpatterns = [
    path("events/track/", MiniAppEventTrackAPIView.as_view(), name="tracking-event-track"),
]
