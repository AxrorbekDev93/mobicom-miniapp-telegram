from decimal import Decimal
from rest_framework import serializers
from .models import CartItem
from pricing.services import calculate_final_price


class CartItemSerializer(serializers.ModelSerializer):
    product_name = serializers.CharField(source="product.name", read_only=True)
    sap_id = serializers.CharField(source="product.sap_id", read_only=True)
    pricing = serializers.SerializerMethodField()
    line_total = serializers.SerializerMethodField()
    store_code = serializers.SerializerMethodField()
    store_name = serializers.SerializerMethodField()
    image_url = serializers.SerializerMethodField()

    class Meta:
        model = CartItem
        fields = [
            "id",
            "sap_id",
            "product_name",
            "image_url",
            "source_type",
            "store_code",
            "store_name",
            "quantity",
            "pricing",
            "line_total",
        ]

    def get_pricing(self, obj):
        customer = self.context.get("customer")
        cache = self.context.setdefault("pricing_cache", {})
        if obj.product_id not in cache:
            cache[obj.product_id] = calculate_final_price(obj.product, customer, price_maps=self.context.get("price_maps"))
        return dict(cache[obj.product_id])

    def get_line_total(self, obj):
        customer = self.context.get("customer")
        pricing = self.get_pricing(obj)
        final_price = Decimal(str(pricing["final_price"]))
        from core.currency import money
        return money(final_price * obj.quantity)

    def get_store_code(self, obj):
        return obj.store.store_code if obj.store else ""

    def get_store_name(self, obj):
        return obj.store.store_name if obj.store else ""


    def get_image_url(self, obj):
        product = obj.product
        if getattr(product, "image", None):
            try:
                if product.image:
                    return product.image.url
            except Exception:
                pass
        return getattr(product, "image_url", "") or ""
