from django.urls import path
from .telegram_webhook import TelegramWebhookAPIView

urlpatterns = [
    path("telegram/webhook/", TelegramWebhookAPIView.as_view(), name="telegram-webhook"),
]
