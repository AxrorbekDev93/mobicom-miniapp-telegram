from django.urls import path
from .views import HomeShortcutListAPIView, CategoryListAPIView, ProductListAPIView, NewProductsAPIView, ProductDetailAPIView, ProductVariantsAPIView
from .hero_api import HomeHeroBannerAPIView, HomeHeroBannerImageAPIView

from .home_categories_api import HomeCategoriesAPIView
from pricing.currency_api import CurrencyInfoAPIView

urlpatterns = [
    path('currency/', CurrencyInfoAPIView.as_view(), name='currency-info'),
    path("home-categories/", HomeCategoriesAPIView.as_view(), name="home-categories"),
    path("home-shortcuts/", HomeShortcutListAPIView.as_view(), name="home-shortcuts"),
    path("hero-banner/", HomeHeroBannerAPIView.as_view(), name="hero-banner"),
    path("hero-banner/image/", HomeHeroBannerImageAPIView, name="hero-banner-image"),
    path("categories/", CategoryListAPIView.as_view(), name="category-list"),
    path("products/new/", NewProductsAPIView.as_view(), name="product-new-list"),
    path("products/", ProductListAPIView.as_view(), name="product-list"),
    path("products/<str:sap_id>/variants/", ProductVariantsAPIView.as_view(), name="product-variants"),
    path("products/<str:sap_id>/", ProductDetailAPIView.as_view(), name="product-detail"),
]

from tracking.entry_api import EntryPromotionAPIView, EntryPromotionEventAPIView
urlpatterns += [path("entry-promotion/", EntryPromotionAPIView.as_view(), name="entry-promotion"), path("entry-promotion/events/", EntryPromotionEventAPIView.as_view(), name="entry-promotion-event")]

from .category_layout import CategoryLayoutAPIView
urlpatterns += [path("category-layout/", CategoryLayoutAPIView.as_view(), name="category-layout")]

from .feed_api import FeedBannerAPIView, FeedBannerEventAPIView
urlpatterns += [path('feed-banners/', FeedBannerAPIView.as_view(), name='feed-banners'), path('feed-banners/events/', FeedBannerEventAPIView.as_view(), name='feed-banner-events')]

from .home_promotion_api import HomePromotionsAPIView
urlpatterns += [path("home-promotions/", HomePromotionsAPIView.as_view(), name="home-promotions")]

from tracking.assistant_api import AssistantQueryAPIView,AssistantClickAPIView
urlpatterns += [path("assistant/query/",AssistantQueryAPIView.as_view(),name="assistant-query"),path("assistant/click/",AssistantClickAPIView.as_view(),name="assistant-click")]

from .campaign_home_api import HomeCampaignProductsAPIView
urlpatterns += [path("home-campaign-products/", HomeCampaignProductsAPIView.as_view(), name="home-campaign-products")]
