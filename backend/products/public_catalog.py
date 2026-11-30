"""Authenticated employee catalogue with regional price and stock visibility."""
from functools import wraps
from pathlib import Path
from urllib.parse import urlsplit

from django.conf import settings
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db.models import Count, Q
from django.http import FileResponse, Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import path, reverse
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_GET, require_POST, require_http_methods
from PIL import Image, ImageOps

from products.models import Category, Product, ProductVariant
from stores.models import ProductStock, Store


CATALOG_CACHE_DIR = Path(settings.MEDIA_ROOT) / "catalog_cache"
PRICE_FIELDS = {"tashkent": "price_tashkent", "navoiy": "price_navoiy", "viloyat": "price_viloyat"}


def catalog_access_required(view):
    @wraps(view)
    @login_required(login_url="public-catalog-login")
    def wrapped(request, *args, **kwargs):
        if request.user.is_superuser or Store.objects.filter(
            user_accesses__user=request.user, user_accesses__is_active=True, is_active=True
        ).exists():
            return view(request, *args, **kwargs)
        return render(request, "public_catalog/no_access.html", status=403)
    return wrapped


def permitted_stores(user):
    stores = Store.objects.filter(is_active=True)
    if not user.is_superuser:
        stores = stores.filter(user_accesses__user=user, user_accesses__is_active=True)
    return stores.order_by("store_name", "store_code").distinct()


def selected_store(request):
    stores = permitted_stores(request.user)
    requested_id = request.GET.get("store", "")
    if requested_id.isdigit():
        store = stores.filter(pk=int(requested_id)).first()
        if store:
            return store
    # Superusers may see stores that are only distribution/technical records
    # and do not receive stock imports.  Prefer a real, stocked store for the
    # initial catalogue view, while retaining the employee's only permitted
    # store when it genuinely has no imported stock.
    return (
        stores.filter(product_stocks__quantity__gt=0)
        .order_by("store_name", "store_code")
        .distinct()
        .first()
        or stores.first()
    )


def price_region(store):
    if store.region == "tashkent" or store.broadcast_region == "tashkent":
        return "tashkent"
    if store.region == "navoiy" or store.broadcast_region == "navoiy":
        return "navoiy"
    return "viloyat"


def products():
    return Product.objects.filter(is_active=True).select_related("category").only(
        "id", "sap_id", "name", "description", "image", "image_url", "category_id",
        "variant_label", "currency", "price_tashkent", "price_navoiy", "price_viloyat",
        "category__id", "category__name", "category__slug", "category_sort_order",
        "home_sort_order", "sort_order",
    )


def source_image_url(product):
    value = product.image.url if product.image else product.image_url
    if value and (value.startswith("/media/") or urlsplit(value).scheme in ("https", "http")):
        return value
    return ""


def card(product, store, stock_map):
    return {
        "id": product.pk,
        "code": product.sap_id,
        "name": product.name,
        "image": reverse("public-catalog-image", args=(product.sap_id, 640)) if product.image else source_image_url(product),
        "category_id": product.category_id,
        "category": product.category.name,
        "price": str(getattr(product, PRICE_FIELDS[price_region(store)])),
        "currency": product.currency,
        "stock": stock_map.get(product.pk, 0),
    }


def stock_map_for(products_list, store):
    product_ids = [product.pk for product in products_list]
    if not product_ids or not store:
        return {}
    return dict(ProductStock.objects.filter(product_id__in=product_ids, store=store).values_list("product_id", "quantity"))


def paginate_products(request):
    queryset = products()
    search = request.GET.get("q", "").strip()[:160]
    category = request.GET.get("category", "")
    if search:
        for term in search.split()[:8]:
            queryset = queryset.filter(Q(name__icontains=term) | Q(sap_id__icontains=term))
    if category:
        if not category.isdigit():
            return None, JsonResponse({"error": "Kategoriya noto‘g‘ri."}, status=400)
        pairs = list(Category.objects.values_list("id", "parent_id"))
        ids = {int(category)}
        for _ in range(20):
            expanded = ids | {pk for pk, parent in pairs if parent in ids}
            if expanded == ids:
                break
            ids = expanded
        queryset = queryset.filter(category_id__in=ids)
    order = request.GET.get("sort", "")
    if order == "name":
        queryset = queryset.order_by("name", "id")
    elif order == "new":
        queryset = queryset.order_by("-id")
    else:
        queryset = queryset.order_by("-home_sort_order", "-category_sort_order", "sort_order", "name", "id")
    return Paginator(queryset, 36), None


@require_http_methods(["GET", "POST"])
def catalog_login(request):
    if request.user.is_authenticated:
        return redirect("public-catalog")
    error = ""
    if request.method == "POST":
        user = authenticate(request, username=request.POST.get("username", ""), password=request.POST.get("password", ""))
        if user and (user.is_superuser or Store.objects.filter(user_accesses__user=user, user_accesses__is_active=True, is_active=True).exists()):
            login(request, user)
            destination = request.POST.get("next", "")
            if not url_has_allowed_host_and_scheme(destination, {request.get_host()}, request.is_secure()):
                destination = reverse("public-catalog")
            return redirect(destination)
        error = "Login yoki parol noto‘g‘ri, yoki katalog ruxsati berilmagan."
    return render(request, "public_catalog/login.html", {"error": error, "next": request.GET.get("next", "")})


@require_POST
@catalog_access_required
def catalog_logout(request):
    logout(request)
    return redirect("public-catalog-login")


@require_GET
@catalog_access_required
def page(request, code=None):
    return render(request, "public_catalog/index.html", {"catalog_user": request.user})


@require_GET
@catalog_access_required
def listing(request):
    store = selected_store(request)
    paginator, error = paginate_products(request)
    if error:
        return error
    result = paginator.get_page(request.GET.get("page", "1"))
    page_products = list(result)
    stock_map = stock_map_for(page_products, store)
    return JsonResponse({"count": paginator.count, "page": result.number, "pages": paginator.num_pages,
                         "store": {"id": store.pk, "name": store.store_name, "code": store.store_code, "region": store.broadcast_region or store.region},
                         "items": [card(product, store, stock_map) for product in page_products]})


@require_GET
@catalog_access_required
def categories(request):
    rows = Category.objects.annotate(public_count=Count("products", filter=Q(products__is_active=True)))
    rows = rows.filter(Q(public_count__gt=0) | Q(is_active=True)).order_by("sort_order", "name")
    stores = permitted_stores(request.user)
    selected = selected_store(request)
    return JsonResponse({"total": products().count(), "is_superuser": request.user.is_superuser,
                         "stores": [{"id": store.pk, "name": store.store_name, "code": store.store_code, "region": store.broadcast_region or store.region} for store in stores],
                         "selected_store": selected.pk if selected else None,
                         "items": [{"id": category.pk, "name": category.name, "parent_id": category.parent_id, "count": category.public_count} for category in rows]})


@require_GET
@catalog_access_required
def detail(request, code):
    store = selected_store(request)
    product = get_object_or_404(products(), sap_id=code)
    data = card(product, store, stock_map_for([product], store))
    data["description"] = product.description
    from assortment.models import ProductConfig
    data["parameters"] = [{"name": "Artikul", "value": product.sap_id}, {"name": "Kategoriya", "value": product.category.name}]
    allowed_fields = {"Super fast", "Fast", "Shovqinni bekor qilish", "Pd Watt", "Brand", "Game mode", "Quloqchin zaryadi", "Avto play/pausa", "Simsiz zaryadlash", "Turbo", "Bluetooth versiyasi", "Mikrafonlar soni", "Ishlash masofasi", "Usb watt", "Gan", "Rang", "Material", "O‘lcham", "Quvvat", "Sig‘im"}
    for item in ProductConfig.objects.filter(product=product, field__name__in=allowed_fields).select_related("field").order_by("field__order", "id"):
        if str(item.value).strip():
            data["parameters"].append({"name": item.field.name, "value": str(item.value)})
    reverse = ProductVariant.objects.filter(variant=product, is_active=True, parent__is_active=True).first()
    parent_id = reverse.parent_id if reverse else product.pk
    links = list(ProductVariant.objects.filter(parent_id=parent_id, is_active=True, variant__is_active=True).select_related("variant", "variant__category").order_by("sort_order", "id"))
    variants = [link.variant for link in links]
    data["variant_label"] = product.variant_label
    variant_stock = stock_map_for(variants, store)
    data["variants"] = [{**card(link.variant, store, variant_stock), "label": link.color_name or link.variant.name} for link in links]
    related = list(products().filter(category_id=product.category_id).exclude(pk=product.pk).order_by("-category_sort_order", "name")[:4])
    related_stock = stock_map_for(related, store)
    data["related"] = [card(related_product, store, related_stock) for related_product in related]
    return JsonResponse(data)


@require_GET
@catalog_access_required
def optimized_image(request, code, width):
    if width not in (320, 640, 1400):
        raise Http404
    product = get_object_or_404(Product.objects.only("sap_id", "image"), sap_id=code, is_active=True)
    if not product.image:
        raise Http404
    source = Path(product.image.path)
    if not source.is_file():
        raise Http404
    CATALOG_CACHE_DIR.mkdir(parents=True, exist_ok=True)
    target = CATALOG_CACHE_DIR / f"{product.pk}-{width}-{source.stat().st_mtime_ns}.webp"
    if not target.exists():
        with Image.open(source) as image:
            image = ImageOps.exif_transpose(image).convert("RGB")
            image.thumbnail((width, width), Image.Resampling.LANCZOS)
            image.save(target, "WEBP", quality=82, method=6)
    response = FileResponse(target.open("rb"), content_type="image/webp")
    response["Cache-Control"] = "private, max-age=86400"
    return response


urlpatterns = [
    path("login/", catalog_login, name="public-catalog-login"),
    path("logout/", catalog_logout, name="public-catalog-logout"),
    path("", page, name="public-catalog"),
    path("data/products/", listing), path("data/categories/", categories),
    path("data/products/<str:code>/", detail),
    path("image/<str:code>/<int:width>/", optimized_image, name="public-catalog-image"),
    path("product/<str:code>/", page, name="public-catalog-product"),
]
