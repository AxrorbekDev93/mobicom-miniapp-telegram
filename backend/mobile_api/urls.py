from django.urls import path

from .views import (
    health,
    me,
    request_code,
    verify_code,
    MobileCategoriesAPIView,
    MobileProductsAPIView,
    MobileCartAPIView,
    MobileCartAddAPIView,
    mobile_product_detail,
    mobile_cart_update,
    mobile_cart_remove,
    mobile_orders,
    mobile_order_detail,
    mobile_checkout,
    mobile_category_layout,
    mobile_loyalty,
)

urlpatterns = [
    path("health/", health, name="mobile-health"),
    path("auth/request-code/", request_code, name="mobile-request-code"),
    path("auth/verify-code/", verify_code, name="mobile-verify-code"),
    path("me/", me, name="mobile-me"),

    path("categories/", MobileCategoriesAPIView.as_view(), name="mobile-categories"),
    path("category-layout/", mobile_category_layout, name="mobile-category-layout"),
    path("products/", MobileProductsAPIView.as_view(), name="mobile-products"),
    path("products/<int:product_id>/", mobile_product_detail, name="mobile-product-detail"),
    path("cart/", MobileCartAPIView.as_view(), name="mobile-cart"),
    path("cart/add/", MobileCartAddAPIView.as_view(), name="mobile-cart-add"),
    path("cart/<int:item_id>/", mobile_cart_update, name="mobile-cart-update"),
    path("cart/<int:item_id>/remove/", mobile_cart_remove, name="mobile-cart-remove"),
    path("orders/", mobile_orders, name="mobile-orders"),
    path("orders/<str:order_number>/", mobile_order_detail, name="mobile-order-detail"),
    path("checkout/", mobile_checkout, name="mobile-checkout"),
    path("loyalty/", mobile_loyalty, name="mobile-loyalty"),
]
