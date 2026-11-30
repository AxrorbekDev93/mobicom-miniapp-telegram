from django.utils import timezone
from .assistant_models import AssistantRecommendation,AssistantSaleAttribution

def attribute_order(order):
    """Last clicked same-SKU recommendation in seven days; credit only matching line."""
    items=list(order.items.all())
    recommendations=AssistantRecommendation.objects.filter(
        turn__conversation__customer_id=order.customer_id,
        sap_id__in=[item.product_sap_id for item in items],
        currency=order.currency,
        clicked_at__gte=order.created_at-timezone.timedelta(days=7),
        clicked_at__lte=order.created_at,
    ).order_by('-clicked_at','-pk')
    latest={}
    for rec in recommendations:latest.setdefault(rec.sap_id,rec)
    AssistantSaleAttribution.objects.bulk_create([
        AssistantSaleAttribution(order_item=item,recommendation=latest[item.product_sap_id])
        for item in items if item.product_sap_id in latest
    ],ignore_conflicts=True)
