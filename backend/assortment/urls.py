from . import views
from django.urls import path
from .views import price_map_view, config_choices_api, product_config_bulk_view

urlpatterns = [
    path('similar-products/', views.similar_products_view, name='similar_products'),
    path("product-config-bulk/", product_config_bulk_view, name="assortment_product_config_bulk"),
    path("config-choices/", config_choices_api, name="assortment_config_choices"),
    path("price-map/", price_map_view, name="assortment_price_map"),
]
