"""Guest (not signed-in) catalogue for the mobile app.

A guest may browse public sections, categories and products, but never sees prices: prices are
per-customer (price type, store, personal discounts, cashback). Sign-in is required to add to cart.
"""
from django.db.models import Q
from django.utils import timezone

# Everything derived from the customer's price type / discounts / loyalty.
PRICE_FIELDS = (
    "pricing", "price_type", "base_price", "final_price", "discount_percent", "is_discounted",
    "uzs_price", "uzs_price_updated_at", "cashback",
)


def public_only(queryset):
    """Audience-scoped configs visible to everyone (public, or scheduled and already opened)."""
    if not hasattr(queryset.model, "visibility_mode"):  # schema without per-audience visibility
        return queryset
    return queryset.filter(
        Q(visibility_mode="public") | Q(visibility_mode="scheduled", public_at__lte=timezone.now())
    )


def guest_hidden_category_ids():
    """Category ids a guest must not see: inactive/non-public campaigns and categories of private sections."""
    from products.campaign_models import CampaignCategory
    from products.models import CategorySection, CategorySectionItem

    campaigns = CampaignCategory.objects.all()
    visible = public_only(campaigns.filter(is_active=True))
    hidden = set(campaigns.exclude(pk__in=visible.values("pk")).values_list("category_id", flat=True))
    if hasattr(CategorySection, "visibility_mode"):
        restricted = set(
            CategorySectionItem.objects.exclude(section__visibility_mode="public").values_list("category_id", flat=True)
        )
        if restricted:
            permitted = set(
                CategorySectionItem.objects.filter(
                    section__in=public_only(CategorySection.objects.all()), category_id__in=restricted
                ).values_list("category_id", flat=True)
            )
            hidden |= restricted - permitted
    return hidden


def hidden_category_ids(customer):
    from products.campaign_access import hidden_campaign_category_ids

    return hidden_campaign_category_ids(customer) if customer is not None else guest_hidden_category_ids()


def guest_in_stock(products):
    """Guest listing: products in stock in at least one store (no customer store to scope to)."""
    from stores.models import ProductStock

    products = list(products)
    ids = [p.id for p in products]
    if not ids:
        return []
    ready = set(
        ProductStock.objects.filter(product_id__in=ids, quantity__gt=0).values_list("product_id", flat=True).distinct()
    )
    return [p for p in products if p.id in ready]


def strip_prices(item):
    """Remove price data from one serialized product (dict) and mark it as hidden for the client."""
    if isinstance(item, dict):
        for key in PRICE_FIELDS:
            item.pop(key, None)
        item["price_hidden"] = True
    return item
