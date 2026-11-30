from core.currency import default_currency
import re
from stores.stock_sources import customer_stock_code
from django.http import Http404
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status

from customers.models import Customer
from sales.models import PersonalSale
from .models import HomeShortcut, Category, Product, ProductVariant
from stores.models import ProductStock
from .serializers import HomeShortcutSerializer, CategorySerializer, ProductSerializer
from .campaign_access import CampaignScopedResponseMixin
from new_arrivals.availability import visible_new_products, active_arrivals
from django.db.models import Q


DEFAULT_PAGE_SIZE = 20
MAX_PAGE_SIZE = 100




def _catalog_ready_only(products):
    return [p for p in products if getattr(p, "is_catalog_ready", False)]



def _local_store_ready_only(products, customer):
    if not customer:
        return []

    customer_store_code = customer_stock_code(customer)
    if not customer_store_code:
        return []

    products_list = list(products)
    product_ids = [p.id for p in products_list if getattr(p, "id", None)]

    if not product_ids:
        return []

    ready_ids = set(
        ProductStock.objects.filter(
            product_id__in=product_ids,
            store__store_code=customer_store_code,
            quantity__gt=0,
        ).values_list("product_id", flat=True).distinct()
    )

    # Agar parent stockda bo‘lmasa, lekin uning variantlaridan biri shu do‘konda bor bo‘lsa,
    # parentni vaqtincha ready deb hisoblaymiz. Keyin _collapse_color_variant_groups()
    # shu guruh ichidan stocki bor variantni katalogga chiqaradi.
    parent_ids_with_ready_variants = set(
        ProductVariant.objects.filter(
            parent_id__in=product_ids,
            variant_id__in=ready_ids,
            is_active=True,
            parent__is_active=True,
            variant__is_active=True,
        ).values_list("parent_id", flat=True).distinct()
    )

    allowed_ids = ready_ids | parent_ids_with_ready_variants

    return [
        p for p in products_list
        if p.id in allowed_ids
        and getattr(p, "has_base_price", False)
        and getattr(p, "has_image", False)
    ]


def _collapse_color_variant_groups(products):
    """
    Listing/category/search ichida bir variant guruhidagi SKUlarni
    bitta mahsulot kartasiga collapse qiladi.

    Yangi inline guruhlarda har bir SKU parent bo'lishi mumkin,
    shuning uchun oddiy parent_id emas, ProductVariant graph
    connected-component sifatida hisoblanadi.
    """
    products_list = list(products)
    if not products_list:
        return products_list

    product_by_id = {p.id: p for p in products_list}
    product_position = {p.id: index for index, p in enumerate(products_list)}
    ready_ids = set(product_by_id)

    links = list(
        ProductVariant.objects
        .filter(
            is_active=True,
            parent__is_active=True,
            variant__is_active=True,
        )
        .values_list("parent_id", "variant_id")
    )

    if not links:
        return products_list

    # Undirected graph: bir-biriga variant sifatida bog'langan
    # barcha SKUlar bitta mahsulot oilasi.
    graph = {}

    for parent_id, variant_id in links:
        graph.setdefault(parent_id, set()).add(variant_id)
        graph.setdefault(variant_id, set()).add(parent_id)

    visited = set()
    chosen_for_component = {}
    member_to_component = {}

    for node in graph:
        if node in visited:
            continue

        stack = [node]
        component = set()

        while stack:
            current = stack.pop()

            if current in visited:
                continue

            visited.add(current)
            component.add(current)

            for neighbour in graph.get(current, ()):
                if neighbour not in visited:
                    stack.append(neighbour)

        visible_members = component & ready_ids

        if not visible_members:
            continue

        # Listingdagi tartibni saqlaymiz:
        # component ichidan products_list'da birinchi kelgan
        # sotiladigan SKU asosiy kartochka bo'ladi.
        chosen_id = min(visible_members, key=product_position.__getitem__)

        if chosen_id is None:
            continue

        component_key = min(component)
        chosen_for_component[component_key] = chosen_id

        for member_id in component:
            member_to_component[member_id] = component_key

    result = []
    added_components = set()

    for product in products_list:
        component_key = member_to_component.get(product.id)

        # Variant groupga kirmaydigan oddiy product.
        if component_key is None:
            result.append(product)
            continue

        if component_key in added_components:
            continue

        chosen_id = chosen_for_component.get(component_key)

        if chosen_id is not None:
            result.append(product_by_id[chosen_id])
            added_components.add(component_key)

    return result


class CategoryListAPIView(CampaignScopedResponseMixin, APIView):
    def get(self, request):
        telegram_id = getattr(request, "telegram_id", None)
        if not telegram_id:
            return Response({"detail": "telegram_id is required"}, status=400)

        try:
            customer = Customer.objects.get(telegram_id=telegram_id, is_active=True)
        except Customer.DoesNotExist:
            return Response({"detail": "Customer not found"}, status=404)

        regular_category_ids = Product.objects.filter(
            is_active=True,
            category__is_active=True,
        ).values_list("category_id", flat=True)

        personal_sales_qs = PersonalSale.objects.filter(
            customer=customer,
            product__is_active=True,
            product__category__is_active=True,
        )

        # Agar modelda is_active bo'lsa, ishlatamiz
        try:
            if any(f.name == "is_active" for f in PersonalSale._meta.fields):
                personal_sales_qs = personal_sales_qs.filter(is_active=True)
        except Exception:
            pass

        personal_category_ids = personal_sales_qs.values_list("product__category_id", flat=True)

        category_ids = set(regular_category_ids) | set(personal_category_ids)
        from .campaign_models import CampaignCategory
        category_ids.update(CampaignCategory.objects.filter(is_active=True, category__is_active=True).values_list('category_id', flat=True))
        from .campaign_access import hidden_campaign_category_ids
        category_ids.difference_update(hidden_campaign_category_ids(customer))

        # Do not advertise an empty new-arrival feed for this customer.
        new_category_id = Category.objects.filter(slug="yangilik", is_active=True).values_list("id", flat=True).first()
        if new_category_id:
            category_ids.discard(new_category_id)
            if new_category_id not in hidden_campaign_category_ids(customer) and visible_new_products(customer).exists():
                category_ids.add(new_category_id)

        categories = Category.objects.filter(
            is_active=True,
            id__in=category_ids,
        ).order_by("sort_order", "name")

        serializer = CategorySerializer(categories, many=True, context={"request": request})
        return Response(serializer.data)



class NewProductsAPIView(APIView):
    def get(self, request):
        if request.GET.get("home_settings") == "1":
            telegram_id = getattr(request, "telegram_id", None)
            if not telegram_id or not Customer.objects.filter(telegram_id=telegram_id, is_active=True).exists():
                return Response({"detail": "Authentication required"}, status=401)
            from new_arrivals.models import NewArrivalHomeSettings
            return Response({"home_carousel_enabled": NewArrivalHomeSettings.is_enabled()}, headers={"Cache-Control": "private, no-store"})
        # Reuse the exact customer-aware list contract, including price and stock.
        query = request.GET.copy()
        query["category_id"] = "new"
        request._request.GET = query
        return ProductListAPIView().get(request)


class ProductListAPIView(APIView):

    def finalize_response(self, request, *args, **kwargs):
        response = super().finalize_response(request, *args, **kwargs)
        if request.GET.get('collection_id') is not None or request.GET.get('category_id') is not None:
            response['Cache-Control'] = 'private, no-store'
        return response

    def get(self, request):
        telegram_id = getattr(request, "telegram_id", None)
        category_id = request.GET.get("category_id")
        search = request.GET.get("search")
        collection_id = request.GET.get("collection_id")
        collection = None
        campaign = None
        selected_group = None
        campaign_group_id = request.GET.get('campaign_group_id')
        if campaign_group_id is not None and (not category_id or collection_id is not None or request.GET.get('assistant')):
            return Response({'detail': 'INVALID_CAMPAIGN_GROUP'}, status=400)


        try:
            page = int(request.GET.get("page", 1))
            page_size = int(request.GET.get("page_size", DEFAULT_PAGE_SIZE))
            if page < 1 or page_size < 1: raise ValueError
        except (ValueError, TypeError):
            return Response({'detail':'INVALID_PAGINATION'}, status=400)

        if page_size > MAX_PAGE_SIZE:
            page_size = MAX_PAGE_SIZE

        if not telegram_id:
            return Response(
                {"detail": "telegram_id is required"},
                status=status.HTTP_400_BAD_REQUEST
            )

        try:
            customer = Customer.objects.get(
                telegram_id=telegram_id,
                is_active=True
            )
        except Customer.DoesNotExist:
            return Response(
                {"detail": "Customer not found"},
                status=status.HTTP_404_NOT_FOUND
            )

        if collection_id is not None:
            from .feed_api import eligible
            if not re.fullmatch(r'[1-9][0-9]{0,15}', collection_id) or category_id or search or request.GET.get('assistant'):
                return Response({'detail':'INVALID_COLLECTION'}, status=400)
            collection = eligible().filter(pk=collection_id, destination_type='collection').first()
            if not collection:
                return Response({'detail':'COLLECTION_UNAVAILABLE'}, status=404)
            if request.GET.get('sort','default') not in ('default','low','high'):
                return Response({'detail':'INVALID_SORT'}, status=400)

        from .price_range import parse_price_range, filter_price_range
        low, high = None, None
        if request.GET.get('assistant') != '1':
            try:
                low, high = parse_price_range(request.GET)
            except ValueError as exc:
                return Response({'detail': 'INVALID_PRICE_RANGE', 'message': str(exc)}, status=400)

        from .campaign_access import hidden_campaign_category_ids
        hidden_categories = hidden_campaign_category_ids(customer)
        if str(category_id).isascii() and str(category_id).isdigit() and len(str(category_id)) <= 16 and int(category_id) in hidden_categories:
            return Response({'detail': 'CATEGORY_NOT_FOUND'}, status=404)
        products = Product.objects.filter(is_active=True,currency=default_currency()).exclude(category_id__in=hidden_categories).select_related("category")

        # Opt-in AI search uses this authenticated customer's canonical catalog.
        if request.GET.get("assistant") == "1":
            from .assistant_search import search as assistant_search
            return Response(assistant_search(products, customer, request, _collapse_color_variant_groups))


        new_category_id = Category.objects.filter(slug="yangilik").values_list("id", flat=True).first()
        is_new_category = str(category_id) == "new" or (new_category_id is not None and str(category_id) == str(new_category_id))
        if is_new_category and new_category_id in hidden_categories:
            return Response({'detail': 'CATEGORY_NOT_FOUND'}, status=404)
        if is_new_category:
            products = visible_new_products(customer).filter(currency=default_currency()).select_related("category")
        elif category_id:
            if len(category_id) > 16 or not category_id.isascii() or not category_id.isdigit() or not 0 < int(category_id) <= 9007199254740991:
                return Response({"detail": "INVALID_CATEGORY_ID"}, status=400)
            if not Category.objects.filter(pk=int(category_id), is_active=True).exists():
                return Response({"detail": "CATEGORY_NOT_FOUND"}, status=404)
            from .campaign_catalog import resolve_campaign, CampaignUnavailable
            try:
                campaign, selected_group = resolve_campaign(category_id, campaign_group_id, customer=customer)
            except CampaignUnavailable as exc:
                return Response({'detail': str(exc)}, status=404)
            if not campaign:
                products = products.filter(category_id=category_id)

        if is_new_category and campaign_group_id is not None:
            return Response({'detail': 'CAMPAIGN_GROUP_UNAVAILABLE'}, status=404)

        if campaign and request.GET.get('sort', 'default') not in ('default', 'low', 'high'):
            return Response({'detail': 'INVALID_SORT'}, status=400)

        if search:
            products = products.filter(name__icontains=search)

        if campaign:
            from .campaign_catalog import campaign_product_ids
            ids = campaign_product_ids(campaign, selected_group)
            by_id = {product.pk: product for product in products.filter(pk__in=ids)}
            products = [by_id[pk] for pk in ids if pk in by_id]
        elif collection:
            ids=list(collection.collection_items.order_by('position','id').values_list('product_id',flat=True))
            by_id={product.pk:product for product in products.filter(pk__in=ids)}
            products=[by_id[pk] for pk in ids if pk in by_id]
        elif category_id:
            products = list(products.order_by("-category_sort_order", "name"))
        else:
            products = list(products.order_by("-home_sort_order", "name"))

        if not is_new_category:
            products = _local_store_ready_only(products, customer)

        products = filter_price_range(products, customer, low, high)

        if not collection and not campaign:
            products = _collapse_color_variant_groups(products)

        total = len(products)

        start = (page - 1) * page_size
        end = start + page_size

        campaign_data = {}
        if campaign:
            from .campaign_catalog import campaign_payload
            campaign_data = {'campaign': campaign_payload(campaign, request, selected_group)}

        if campaign and request.GET.get('sort') in ('low', 'high'):
            from pricing.services import build_price_maps, calculate_final_price
            price_maps = build_price_maps([product.pk for product in products], customer)
            products = sorted(products, key=lambda product: calculate_final_price(product, customer, price_maps=price_maps)['final_price'], reverse=request.GET['sort'] == 'high')

        if collection and request.GET.get('sort') in ('low','high'):
            from decimal import Decimal
            rows=ProductSerializer(products,many=True,context={'customer':customer,'request':request}).data
            rows=sorted(rows,key=lambda row:Decimal(str(row.get('final_price') or 0)),reverse=request.GET['sort']=='high')
            return Response({'page':page,'page_size':page_size,'total':total,'items':rows[start:end],
                **({'collection': {'id': collection.pk, 'name': collection.collection_name}} if collection else {}), **campaign_data})
        products = products[start:end]

        serializer = ProductSerializer(
            products,
            many=True,
            context={"customer": customer, "request": request}
        )

        return Response({
            "page": page,
            "page_size": page_size,
            "total": total,
            "items": serializer.data,
            **({"collection":{"id":collection.pk,"name":collection.collection_name}} if collection else {}),
            **campaign_data,
        })


class ProductDetailAPIView(APIView):

    def get(self, request, sap_id):

        telegram_id = getattr(request, "telegram_id", None)

        if not telegram_id:
            return Response(
                {"detail": "telegram_id is required"},
                status=status.HTTP_400_BAD_REQUEST
            )

        try:
            customer = Customer.objects.get(
                telegram_id=telegram_id,
                is_active=True
            )
        except Customer.DoesNotExist:
            return Response(
                {"detail": "Customer not found"},
                status=status.HTTP_404_NOT_FOUND
            )

        try:
            product = Product.objects.select_related("category").get(
                sap_id=sap_id,
                currency=default_currency(),
                is_active=True
            )
        except Product.DoesNotExist:
            return Response(
                {"detail": "Product not found"},
                status=status.HTTP_404_NOT_FOUND
            )

        customer_store_code = customer_stock_code(customer)
        local_stock_exists = False

        if customer_store_code:
            try:
                local_stock_exists = product.store_stocks.filter(
                    store__store_code=customer_store_code,
                    quantity__gt=0
                ).exists()
            except Exception:
                local_stock_exists = False

        # New clients request an exact SKU. Legacy clients retain their existing
        # group fallback; no cart/checkout/business rules are changed here.
        exact = request.GET.get("exact") == "1"
        if exact and not local_stock_exists:
            return Response({"detail": "PRODUCT_UNAVAILABLE_IN_STORE"}, status=status.HTTP_409_CONFLICT)

        if not local_stock_exists:
            # Agar ochilgan mahsulot parent/variant guruhida bo‘lsa,
            # shu mijoz do‘konida bor birinchi variantni detail sifatida ochamiz.
            reverse_link = (
                ProductVariant.objects
                .filter(variant=product, is_active=True, parent__is_active=True)
                .select_related("parent")
                .first()
            )
            group_parent = reverse_link.parent if reverse_link else product

            links = (
                ProductVariant.objects
                .filter(parent=group_parent, is_active=True, variant__is_active=True,variant__currency=default_currency())
                .select_related("variant")
                .order_by("sort_order", "id")
            )

            for link in links:
                candidate = link.variant
                if (
                    getattr(candidate, "has_base_price", False)
                    and (
                        getattr(candidate, "has_image", False)
                        or getattr(group_parent, "has_image", False)
                    )
                    and candidate.store_stocks.filter(
                        store__store_code=customer_store_code,
                        quantity__gt=0
                    ).exists()
                ):
                    # Variantda rasm bo‘lmasa, parent rasmini vaqtincha ishlatamiz.
                    if not getattr(candidate, "has_image", False) and getattr(group_parent, "has_image", False):
                        candidate.image = group_parent.image

                    product = candidate
                    local_stock_exists = True
                    break

        # A new badge must never bypass the normal detail readiness checks.
        is_new_arrival = active_arrivals().filter(product=product).exists()
        new_ready = not is_new_arrival or visible_new_products(customer).filter(pk=product.pk).exists()
        if not (new_ready and getattr(product, "has_base_price", False) and getattr(product, "has_image", False) and local_stock_exists):
            return Response(
                {"detail": "Product not found"},
                status=status.HTTP_404_NOT_FOUND
            )

        serializer = ProductSerializer(
            product,
            context={"customer": customer, "request": request}
        )

        data = dict(serializer.data)
        group_link = ProductVariant.objects.filter(
            variant=product, is_active=True, parent__is_active=True
        ).select_related("parent").first()
        data["variant_config"] = (group_link.parent if group_link else product).variant_config
        return Response(data)



class ProductVariantsAPIView(APIView):

    def get(self, request, sap_id):
        telegram_id = getattr(request, "telegram_id", None)

        if not telegram_id:
            return Response({"detail": "telegram_id is required"}, status=status.HTTP_400_BAD_REQUEST)

        try:
            customer = Customer.objects.get(telegram_id=telegram_id, is_active=True)
        except Customer.DoesNotExist:
            return Response({"detail": "Customer not found"}, status=status.HTTP_404_NOT_FOUND)

        try:
            parent = Product.objects.get(sap_id=sap_id, is_active=True,currency=default_currency())
        except Product.DoesNotExist:
            return Response({"detail": "Product not found"}, status=status.HTTP_404_NOT_FOUND)

        reverse_link = (
            ProductVariant.objects
            .filter(variant=parent, is_active=True, parent__is_active=True,parent__currency=default_currency())
            .select_related("parent")
            .first()
        )
        group_parent = reverse_link.parent if reverse_link else parent

        links = (
            ProductVariant.objects
            .filter(parent=group_parent, is_active=True, variant__is_active=True,variant__currency=default_currency())
            .select_related("variant", "variant__category")
            .order_by("sort_order", "id")
        )

        items = []
        unavailable_items = []

        def guess_color_name(product):
            """
            Variant nomini product name oxiridan avtomatik kesmaymiz.
            Asosiy mahsulot o'ziga variant qilib biriktirilsa, admin kiritgan
            color_name ishlaydi. Bu fallback faqat eski/bo'sh holatlar uchun.
            """
            return str(getattr(product, "name", "") or "").strip()[:24]

        def append_product(product, color_name=None, variant_link_id=None, color_hex=""):
            # Variantlar oynasida faqat mijoz do‘konida stocki bor mahsulotlar chiqadi.
            has_local_stock = product.store_stocks.filter(
                store__store_code=customer_stock_code(customer),
                quantity__gt=0
            ).exists()

            # Inline variantlarda mijoz faqat hozir sotib olishi mumkin bo'lgan
            # variantlarni ko'radi. Stock yo'q variant umuman ko'rsatilmaydi.
            # Model-matrix (chexol/shisha) eski behaviorini saqlaymiz.
            if not has_local_stock:
                if group_parent.variant_display_mode == "inline":
                    return
                if group_parent.variant_display_mode == "model_matrix":
                    return

            # Variantda rasm bo‘lmasa, parent rasmi orqali ko‘rsatamiz.
            if not getattr(product, "has_image", False) and getattr(group_parent, "has_image", False):
                product.image = group_parent.image
                product.image_url = group_parent.image_url

            if not (getattr(product, "has_base_price", False) and (getattr(product, "has_image", False) or getattr(group_parent, "has_image", False))):
                return

            serializer = ProductSerializer(
                product,
                context={"customer": customer, "request": request}
            )

            data = dict(serializer.data)

            # Mijoz uchun real hisoblangan narx bo'lmasa yoki 0 bo'lsa,
            # inline variant selector ichida mahsulotni ko'rsatmaymiz.
            # Narx keyinchalik paydo bo'lsa endpoint avtomatik qayta chiqaradi.
            try:
                final_price = float(data.get("final_price") or 0)
            except (TypeError, ValueError):
                final_price = 0

            if group_parent.variant_display_mode == "inline" and final_price <= 0:
                return

            data["color_name"] = color_name or guess_color_name(product)
            data["variant_link_id"] = variant_link_id
            data["color_hex"] = color_hex
            data["available"] = has_local_stock
            data["variant_config"] = group_parent.variant_config
            (items if has_local_stock else unavailable_items).append(data)

        if links.exists():
            self_link = next((link for link in links if link.variant_id == group_parent.id), None)

            if self_link:
                append_product(group_parent, self_link.color_name, self_link.id, self_link.color_hex)
            else:
                append_product(group_parent, guess_color_name(group_parent), None)

            for link in links:
                if link.variant_id == group_parent.id:
                    continue
                append_product(link.variant, link.color_name, link.id, link.color_hex)

        return Response({
            "parent_sap_id": group_parent.sap_id,
            "variant_config": group_parent.variant_config,
            "unavailable_items": unavailable_items,
            "count": len(items),
            "items": items,
        })


class HomeShortcutListAPIView(CampaignScopedResponseMixin, APIView):
    def get(self, request):
        from .campaign_access import customer_for_campaign, hidden_campaign_category_ids
        hidden = hidden_campaign_category_ids(customer_for_campaign(request))
        qs = HomeShortcut.objects.filter(is_active=True, is_home_category=False).exclude(category_id__in=hidden).select_related("category").order_by("sort_order", "id")[:5]
        data = HomeShortcutSerializer(qs, many=True, context={"request": request}).data
        return Response(data)
