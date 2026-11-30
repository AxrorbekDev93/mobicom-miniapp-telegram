"""Banner snapshots in existing V3 telemetry; no business/order writes or schema."""
from django.utils import timezone
from rest_framework.exceptions import ValidationError
from products.models import HomeHeroBanner, ProductFeedBanner

BANNER_KINDS=('feed_banner_impression','feed_banner_click')
SOURCE='banner_v1'

def banner_snapshot(kind,pk):
    now=timezone.now()
    query=HomeHeroBanner.objects.filter(pk=pk,is_active=True) if kind=='home' else ProductFeedBanner.objects.filter(pk=pk,is_active=True,starts_at__lte=now,ends_at__gt=now)
    b=query.select_related('destination_product','destination_category').first()
    if not b or not b.image:raise ValidationError('BANNER_UNAVAILABLE')
    return {**({'target_saps':list(b.collection_items.order_by('position','id').values_list('product__sap_id',flat=True))} if kind=='feed' and b.destination_type=='collection' else {}),'source':SOURCE,'banner_key':f'{kind}:{pk}','banner_kind':kind,'banner_id':pk,'banner_title':(b.title if kind=='home' else b.name) or f'Banner {pk}','banner_placement':kind,'target_kind':b.destination_type,'target_sap':b.destination_product.sap_id if b.destination_type=='product' and b.destination_product_id else '', 'target_category':b.destination_category_id if b.destination_type=='category' else None}
