from django.urls import path
from .views import AddBatchToCartView, CartView, AddToCartView, UpdateCartItemView, RemoveCartItemView, ClearCartView

from .promo_views import CartPromoView

urlpatterns = [
    path("cart/promo/", CartPromoView.as_view()),
    path("cart/", CartView.as_view()),
    path("cart/add-batch/", AddBatchToCartView.as_view()),
    path("cart/add/", AddToCartView.as_view()),
    path("cart/update/", UpdateCartItemView.as_view()),
    path("cart/remove/", RemoveCartItemView.as_view()),
    path("cart/clear/", ClearCartView.as_view()),
]
