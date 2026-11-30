from stores.stock_sources import customer_stock_code
from decimal import Decimal
from django.utils import timezone
from rest_framework import serializers
from .models import HomeShortcut, Category, Product, HomeHeroBanner
from pricing.services import calculate_final_price, build_price_maps
from stores.models import ProductStock, Store
from new_arrivals.models import NewArrival


TASHKENT_WAREHOUSE_CODE = "11"


class CategorySerializer(serializers.ModelSerializer):
    image_url = serializers.SerializerMethodField()

    class Meta:
        model = Category
        fields = ["id", "name", "slug", "image_url", "product_grid_columns"]

    def get_image_url(self, obj):
        if getattr(obj, "image", None):
            request = self.context.get("request")
            if request:
                return request.build_absolute_uri(obj.image.url)
            return obj.image.url
        return ""


class ProductSerializer(serializers.ModelSerializer):
    variant_config = serializers.JSONField(read_only=True)
    category = CategorySerializer(read_only=True)
    cashback = serializers.SerializerMethodField()
    warranty = serializers.SerializerMethodField()
    category_name = serializers.CharField(source="category.name", read_only=True)
    category_slug = serializers.CharField(source="category.slug", read_only=True)

    pricing = serializers.SerializerMethodField()
    uzs_price = serializers.SerializerMethodField()
    uzs_price_updated_at = serializers.DateTimeField(source='dual_prices_updated_at',read_only=True)
    price_type = serializers.SerializerMethodField()
    base_price = serializers.SerializerMethodField()
    final_price = serializers.SerializerMethodField()
    discount_percent = serializers.SerializerMethodField()
    is_discounted = serializers.SerializerMethodField()
    is_new = serializers.SerializerMethodField()

    local_stock = serializers.SerializerMethodField()
    tashkent_stock = serializers.SerializerMethodField()
    can_order_local = serializers.SerializerMethodField()
    can_order_tashkent = serializers.SerializerMethodField()
    default_source = serializers.SerializerMethodField()
    image_url = serializers.SerializerMethodField()

    class Meta:
        model = Product
        fields = [
            "id",
            "sap_id",
            "currency",
            "uzs_price",
            "uzs_price_updated_at",
            "variant_config",
            "name",
            "description",
            "warranty",
            "cashback",
            "image_url",

            "category",
            "category_name",
            "category_slug",

            "local_stock",
            "tashkent_stock",
            "can_order_local",
            "can_order_tashkent",
            "default_source",

            "pricing",
            "price_type",
            "base_price",
            "final_price",
            "discount_percent",
            "is_discounted",
            "is_new",
        ]

    def get_cashback(self,obj):
        from loyalty.services import policy_map,policy_for,earning,money
        from stores.models import Store
        from customers.first_purchases import progress_for
        if "_loyalty_rules" not in self.context or obj.pk not in self.context.get("_loyalty_product_ids", set()):
            batch=getattr(self.parent,"instance",None)
            products=list(batch) if batch is not None else [obj]
            self.context["_loyalty_rules"]=policy_map([p.pk for p in products])
            self.context["_loyalty_product_ids"]={p.pk for p in products}
            self.context["_loyalty_stores"]=dict(Store.objects.values_list("store_code","id"))
        customer=self.context.get("customer")
        code=str(getattr(customer,"store_code", ""))
        if self.get_default_source(obj)=="tashkent":
            from cart.services import TASHKENT_WAREHOUSE_CODE
            code=str(TASHKENT_WAREHOUSE_CODE)
        rule=policy_for(self.context["_loyalty_rules"],obj.pk,self.context["_loyalty_stores"].get(code))
        price=money(self.get_pricing(obj)["final_price"])
        if customer:
            if "_loyalty_progress" not in self.context:self.context["_loyalty_progress"]=progress_for(customer)
            if self.context["_loyalty_progress"]["available_count"]>0:price-=money(price*Decimal("0.03"))
        return {"percent":str(rule.percent) if rule else "0.00", "amount":str(earning(price,rule)), "store_code":code,"basis":"after_discounts_before_redemption"}

    def get_warranty(self, obj):
        from .models import CategoryWarranty
        if not hasattr(self, '_batch_warranties'):
            batch = getattr(self.parent, 'instance', None)
            ids = {p.category_id for p in batch} if batch is not None else {obj.category_id}
            self._batch_warranties = {r.category_id: {
                'period': r.period.strip(), 'return_condition': r.return_condition.strip(), 'note': r.note.strip()
            } for r in CategoryWarranty.objects.filter(category_id__in=ids, is_active=True)}
        return self._batch_warranties.get(obj.category_id)

    def get_is_new(self, obj):
        if not hasattr(self, '_batch_new_ids'):
            from django.db.models import Q
            batch = getattr(self.parent, 'instance', None)
            ids = [p.pk for p in batch] if batch is not None else [obj.pk]
            today = timezone.localdate()
            self._batch_new_ids = set(NewArrival.objects.filter(
                product_id__in=ids, status=NewArrival.Status.ACTIVE, start_date__lte=today,
            ).filter(Q(end_date__isnull=True) | Q(end_date__gte=today)).values_list('product_id', flat=True))
        return obj.pk in self._batch_new_ids

    def _get_product_ids_for_price_cache(self, obj):
        parent_instance = getattr(getattr(self, "parent", None), "instance", None)

        try:
            if parent_instance is not None:
                return [p.id for p in list(parent_instance) if getattr(p, "id", None)]
        except Exception:
            pass

        return [obj.id] if getattr(obj, "id", None) else []

    def _get_price_data(self, obj, customer):
        if not hasattr(self, "_price_maps"):
            self._price_maps = build_price_maps(self._get_product_ids_for_price_cache(obj), customer)
        if not hasattr(self, "_price_cache"):
            self._price_cache = {}
        if obj.pk not in self._price_cache:
            result = calculate_final_price(obj, customer, price_maps=self._price_maps)
            self._price_cache[obj.pk] = {key: result[key] for key in (
                "price_type", "base_price", "final_price", "discount_percent"
            )}
        return self._price_cache[obj.pk]

    def _pricing_data(self, obj):
        customer = self.context.get("customer")
        data = self._get_price_data(obj, customer) or {}
        return data

    def get_image_url(self, obj):
        request = self.context.get("request")
        if obj.image:
            from .image_variants import variant_urls
            # High-density phone displays need the 800px variant in cards too.
            size = "800"
            url = variant_urls(obj.image).get(size, obj.image.url)
            if request:
                return request.build_absolute_uri(url)
            return url
        return obj.image_url or ""

    def get_pricing(self, obj):
        return self._pricing_data(obj)

    def get_uzs_price(self,obj):
        self._get_price_data(obj, self.context.get('customer'))
        fixed = self._price_maps.get('fixed', {}).get(obj.pk)
        if fixed is not None:
            return str(fixed.sale_uzs)
        if obj.currency != 'USD' or obj.dual_prices_updated_at is None:
            return None
        region=str(getattr(self.context.get('customer'),'region','') or '').lower()
        field={'tashkent':'price_tashkent_uzs','navoiy':'price_navoiy_uzs'}.get(region,'price_viloyat_uzs')
        value=getattr(obj,field)
        return str(value) if value is not None and value>0 else None

    def get_price_type(self, obj):
        return self._pricing_data(obj).get("price_type")

    def get_base_price(self, obj):
        return self._pricing_data(obj).get("base_price")

    def get_final_price(self, obj):
        return self._pricing_data(obj).get("final_price")

    def get_discount_percent(self, obj):
        return self._pricing_data(obj).get("discount_percent")

    def get_is_discounted(self, obj):
        p = self._pricing_data(obj)
        price_type = p.get("price_type")
        base_price = p.get("base_price")
        final_price = p.get("final_price")
        discount_percent = p.get("discount_percent")

        try:
            if discount_percent and Decimal(str(discount_percent)) > 0:
                return True
        except Exception:
            pass

        try:
            if base_price is not None and final_price is not None and Decimal(str(final_price)) < Decimal(str(base_price)):
                return True
        except Exception:
            pass

        return price_type in ("global", "personal", "discount", "sale", "outlet")

    def _get_product_ids_for_stock_cache(self, obj):
        parent_instance = getattr(getattr(self, "parent", None), "instance", None)

        try:
            if parent_instance is not None:
                return [p.id for p in list(parent_instance) if getattr(p, "id", None)]
        except Exception:
            pass

        return [obj.id] if getattr(obj, "id", None) else []

    def _build_stock_map(self, obj):
        if hasattr(self, "_stock_map"):
            return self._stock_map

        customer = self.context.get("customer")
        local_store_code = customer_stock_code(customer)
        store_codes = [TASHKENT_WAREHOUSE_CODE]

        if local_store_code:
            store_codes.append(local_store_code)

        product_ids = self._get_product_ids_for_stock_cache(obj)

        stock_map = {}
        if product_ids:
            rows = ProductStock.objects.filter(
                product_id__in=product_ids,
                store__store_code__in=store_codes,
                store__is_active=True,
            ).values_list("product_id", "store__store_code", "quantity")

            for product_id, store_code, quantity in rows:
                stock_map[(product_id, str(store_code))] = quantity or 0

        self._stock_map = stock_map
        return stock_map

    def _get_stock_value_by_code(self, obj, store_code):
        if not store_code:
            return 0

        stock_map = self._build_stock_map(obj)
        return stock_map.get((obj.id, str(store_code)), 0)

    def _get_local_stock_value(self, obj):
        customer = self.context.get("customer")
        local_store_code = customer_stock_code(customer)
        return self._get_stock_value_by_code(obj, local_store_code)

    def _get_tashkent_stock_value(self, obj):
        return self._get_stock_value_by_code(obj, TASHKENT_WAREHOUSE_CODE)

    def get_local_stock(self, obj):
        return self._get_local_stock_value(obj)

    def get_tashkent_stock(self, obj):
        return self._get_tashkent_stock_value(obj)

    def get_can_order_local(self, obj):
        return self._price_available(obj) and self._get_local_stock_value(obj) > 0

    def get_can_order_tashkent(self, obj):
        return self._price_available(obj) and self._get_tashkent_stock_value(obj) > 0

    def _price_available(self,obj):
        from core.currency import default_currency
        if default_currency() != 'USD':return True
        pricing=self.get_pricing(obj)
        base=Decimal(str(pricing['base_price']));price=Decimal(str(pricing['final_price']))
        return base>0 and price>=0 and (price>0 or pricing['price_type']!='regular')

    def get_default_source(self, obj):
        if not self._price_available(obj):return None
        local_stock = self._get_local_stock_value(obj)
        tashkent_stock = self._get_tashkent_stock_value(obj)

        if local_stock > 0:
            return "local"
        if tashkent_stock > 0:
            return "tashkent"
        return None


class HomeHeroBannerSerializer(serializers.ModelSerializer):
    destination = serializers.SerializerMethodField()
    image_url = serializers.SerializerMethodField()
    mobile_image_url = serializers.SerializerMethodField()

    class Meta:
        model = HomeHeroBanner
        fields = [
            "id",
            "placement",
            "title",
            "subtitle",
            "image_url",
            "mobile_image_url",
            "is_active",
            "order",
            "updated_at",
            "destination",
        ]

    def get_destination(self, obj):
        if obj.destination_type == "frequent":
            return {"type": "frequent"}
        if obj.destination_type == "product" and obj.destination_product_id and obj.destination_product.is_active:
            return {"type": "product", "sap_id": obj.destination_product.sap_id}
        if obj.destination_type == "category" and obj.destination_category_id and obj.destination_category.is_active:
            target = obj.destination_category
            return {"type": "category", "id": target.pk, "name": target.name, "slug": target.slug}
        return {"type": "none"}

    def get_image_url(self, obj):
        if obj.image:
            return obj.image.url
        return ""

    def get_mobile_image_url(self, obj):
        if obj.mobile_image:
            return obj.mobile_image.url
        return ""


class HomeShortcutSerializer(serializers.ModelSerializer):
    image_url = serializers.SerializerMethodField()
    category_id = serializers.IntegerField(source="category.id", read_only=True)

    class Meta:
        model = HomeShortcut
        fields = ["id", "title", "image_url", "category_id", "custom_url", "sort_order"]

    def get_image_url(self, obj):
        request = self.context.get("request")
        if not obj.image:
            return ""
        url = obj.image.url
        return request.build_absolute_uri(url) if request else url
