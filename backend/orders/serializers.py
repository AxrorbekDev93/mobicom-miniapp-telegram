from rest_framework import serializers
from .models import Order, OrderItem


class OrderItemSerializer(serializers.ModelSerializer):
    image_url = serializers.SerializerMethodField()

    def get_image_url(self, obj):
        from products.models import Product
        cache = self.context.setdefault('_order_images', {})
        if obj.product_sap_id not in cache and not self.context.get('_order_images_loaded'):
            product = Product.objects.filter(sap_id=obj.product_sap_id).first()
            url = (product.image.url if product.image else product.image_url) if product else ''
            request = self.context.get('request')
            cache[obj.product_sap_id] = request.build_absolute_uri(url) if request and url else url
        return cache.get(obj.product_sap_id, '')

    class Meta:
        model = OrderItem
        fields = [
            "id",
            "product_sap_id",
            "product_name",
            "image_url",
            "source_type",
            "store_code",
            "store_name",
            "quantity",
            "price_type",
            "base_price",
            "final_price",
            "discount_percent",
            "line_total",
        ]


class OrderSerializer(serializers.ModelSerializer):
    def to_representation(self, instance):
        if '_order_images' not in self.context:
            from products.models import Product
            orders = self.parent.instance if isinstance(self.parent, serializers.ListSerializer) else [instance]
            sap_ids = OrderItem.objects.filter(order_id__in=[o.pk for o in orders]).values_list('product_sap_id', flat=True)
            request = self.context.get('request')
            images = {}
            for product in Product.objects.filter(sap_id__in=sap_ids).only('sap_id', 'image', 'image_url'):
                url = product.image.url if product.image else product.image_url
                images[product.sap_id] = request.build_absolute_uri(url) if request and url else url
            self.context['_order_images'] = images
            self.context['_order_images_loaded'] = True
        from core.currency import present_order
        return present_order(super().to_representation(instance), instance.currency)

    validation_issues = serializers.SerializerMethodField()

    def get_validation_issues(self, obj):
        from .validation_issues import load_outcomes, public_issues
        if '_validation_outcomes' not in self.context:
            orders = self.parent.instance if isinstance(self.parent, serializers.ListSerializer) else [obj]
            self.context['_validation_outcomes'] = load_outcomes([o.pk for o in orders if o.status == 'cancelled'])
        return public_issues(obj, self.context['_validation_outcomes'].get(obj.pk))

    loyalty = serializers.SerializerMethodField()
    def get_loyalty(self,obj):
        from loyalty.models import OrderCashback
        row=OrderCashback.objects.filter(order=obj).first()
        if not row:
            return None
        from loyalty.services import order_cashback_state
        return {**row.snapshot, 'earn_status': order_cashback_state(obj, row.snapshot)}
    first_purchase_discount = serializers.SerializerMethodField()

    def get_first_purchase_discount(self, obj):
        if obj.discount_breakdown:
            snapshot = obj.discount_breakdown
            discount = snapshot["first_purchase_discount"]
            return {**discount, "applied": float(discount["amount"]) > 0, "subtotal": snapshot["amount_before_first_purchase_discount"]}
        from customers.models import FirstPurchaseUsage
        usage = FirstPurchaseUsage.objects.filter(order=obj).first()
        return {"percent": 3, "amount": usage.discount_amount if usage else 0, "applied": bool(usage), "subtotal": obj.total_amount + (usage.discount_amount if usage else 0)}

    items = OrderItemSerializer(many=True, read_only=True)
    stock_adjustment_message = serializers.SerializerMethodField()

    def get_stock_adjustment_message(self, obj):
        return getattr(obj, "stock_adjustment_message", "")

    class Meta:
        model = Order
        fields = [
            "id",
            "order_number",
            "currency",
            "status",
            "total_qty",
            "total_amount",
            "created_at",
            "items",
            "stock_adjustment_message",
            "validation_issues",
            "first_purchase_discount",
            "discount_breakdown",
            "loyalty",
        ]
