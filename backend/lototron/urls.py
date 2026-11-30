from django.urls import path

from . import views


app_name = "lototron"

urlpatterns = [
    path(
        "transactions/<int:transaction_id>/delete/",
        views.delete_transaction,
        name="delete-transaction",
    ),
    path("customers/create/", views.create_customer, name="create-customer"),
    path("customers/", views.customer_search, name="customers"),
    path("coupons/", views.create_coupon, name="create-coupon"),
    path("history/", views.history, name="history"),
    path("dashboard/", views.dashboard, name="dashboard"),
]
