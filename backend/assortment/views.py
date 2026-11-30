from django.shortcuts import render

from products.models import Product
from assortment.models import CategoryAssortmentSettings, ProductAssortmentProfile
from assortment.services.segments import get_category_name, build_category_segment_stats


def price_map_view(request):
    category = request.GET.get("category", "Bluetooth")
    group = request.GET.get("group", "")
    subgroup = request.GET.get("subgroup", "")
    status = request.GET.get("status", "")
    min_score = request.GET.get("min_score", "")
    sort = request.GET.get("sort", "price_asc")

    category_names = sorted(
        set(
            str(get_category_name(p)).strip()
            for p in Product.objects.all().select_related("category")
            if str(get_category_name(p)).strip()
        )
    )

    product_ids = []
    for p in Product.objects.all().select_related("category"):
        if str(get_category_name(p)).strip() == str(category).strip():
            product_ids.append(p.id)

    group_names = sorted(
        set(
            ProductAssortmentProfile.objects
            .filter(product_id__in=product_ids)
            .exclude(product_group="")
            .values_list("product_group", flat=True)
        )
    )

    subgroup_qs = ProductAssortmentProfile.objects.filter(product_id__in=product_ids).exclude(product_subgroup="")
    if group:
        subgroup_qs = subgroup_qs.filter(product_group=group)

    subgroup_names = sorted(set(subgroup_qs.values_list("product_subgroup", flat=True)))

    cat = CategoryAssortmentSettings.objects.filter(category_name=category).first()

    stats = []
    if cat:
        stats = build_category_segment_stats(
            cat,
            group=group if group else None,
            subgroup=subgroup if subgroup else None,
            status=status if status else None,
            min_score=min_score if min_score else None,
            sort=sort,
        )

    total_sku = sum(row["sku_count"] for row in stats)
    total_units = sum(row["units"] for row in stats)

    context = {
        "category": category,
        "group": group,
        "subgroup": subgroup,
        "status": status,
        "min_score": min_score,
        "sort": sort,
        "stats": stats,
        "total_sku": total_sku,
        "total_units": total_units,
        "category_names": category_names,
        "group_names": group_names,
        "subgroup_names": subgroup_names,
    }

    return render(request, "assortment/price_map.html", context)

from django.http import JsonResponse
from assortment.models import ProductAssortmentProfile


def config_choices_api(request):
    category = request.GET.get("category", "").strip()
    group = request.GET.get("group", "").strip()

    product_ids = []

    if category:
        product_ids = list(
            Product.objects
            .filter(category__name=category)
            .values_list("id", flat=True)
        )

    groups_qs = ProductAssortmentProfile.objects.exclude(product_group="")
    if product_ids:
        groups_qs = groups_qs.filter(product_id__in=product_ids)
    else:
        groups_qs = groups_qs.none()

    groups = sorted(set(groups_qs.values_list("product_group", flat=True)))

    subgroups_qs = ProductAssortmentProfile.objects.exclude(product_subgroup="")
    if product_ids:
        subgroups_qs = subgroups_qs.filter(product_id__in=product_ids)
    else:
        subgroups_qs = subgroups_qs.none()

    if group:
        subgroups_qs = subgroups_qs.filter(product_group=group)

    subgroups = sorted(set(subgroups_qs.values_list("product_subgroup", flat=True)))

    return JsonResponse({
        "groups": groups,
        "subgroups": subgroups,
    })

from django.contrib.admin.views.decorators import staff_member_required
from django.shortcuts import redirect
from django.contrib import messages
from assortment.models import ConfigTemplate, ProductConfig, ConfigField


@staff_member_required
def product_config_bulk_view(request):
    q = request.GET.get("q", "").strip()
    product_id = request.GET.get("product", "").strip()

    search_results = Product.objects.none()
    selected_product = Product.objects.filter(id=product_id).first() if product_id else None

    if q:
        search_results = Product.objects.filter(name__icontains=q).order_by("name")[:80]

    profile = None
    category = ""
    group = ""
    subgroup = ""
    template = None
    fields = []
    existing = {}

    if selected_product:
        profile, _ = ProductAssortmentProfile.objects.get_or_create(product=selected_product)
        category = get_category_name(selected_product)
        group = profile.product_group or ""
        subgroup = profile.product_subgroup or ""

        template = ConfigTemplate.objects.filter(
            category_name=category,
            product_group=group,
            product_subgroup=subgroup,
            is_active=True,
        ).first()

        if template:
            fields = list(template.fields.all().order_by("order", "id"))
            configs = ProductConfig.objects.filter(product=selected_product, field__in=fields)
            existing = {c.field_id: c for c in configs}

    if request.method == "POST":
        selected_product = Product.objects.filter(id=request.POST.get("product_id")).first()
        if not selected_product:
            messages.error(request, "Mahsulot tanlanmagan.")
            return redirect(request.path)

        for field_id in request.POST.getlist("field_id"):
            field = ConfigField.objects.filter(id=field_id).first()
            if not field:
                continue

            obj, _ = ProductConfig.objects.get_or_create(
                product=selected_product,
                field=field,
            )
            obj.value = request.POST.get(f"value_{field_id}", "").strip()
            obj.score = request.POST.get(f"score_{field_id}", "0").strip() or "0"
            obj.save()

        profile, _ = ProductAssortmentProfile.objects.get_or_create(product=selected_product)

        config_data = {}
        for cfg in ProductConfig.objects.filter(product=selected_product, field__include_in_score=True):
            config_data[cfg.field.name] = float(cfg.score or 0)

        profile.config_data = config_data
        profile.save()

        from assortment.services.scoring import recalculate_profile
        recalculate_profile(profile)

        messages.success(request, "Mahsulot konfiguratsiyasi saqlandi va score qayta hisoblandi.")
        return redirect(f"{request.path}?product={selected_product.id}")

    rows = []
    for field in fields:
        cfg = existing.get(field.id)
        rows.append({
            "field": field,
            "value": cfg.value if cfg else "",
            "score": cfg.score if cfg else 0,
            "include_in_score": field.include_in_score,
        })

    return render(request, "admin/assortment/product_config_bulk.html", {
        "q": q,
        "search_results": search_results,
        "selected_product": selected_product,
        "profile": profile,
        "category": category,
        "group": group,
        "subgroup": subgroup,
        "template": template,
        "rows": rows,
    })

def similar_products_view(request):
    from assortment.models import CategoryAssortmentSettings
    from assortment.services.similar_products import build_similar_product_groups

    category = request.GET.get("category") or ""
    group = request.GET.get("group") or ""
    subgroup = request.GET.get("subgroup") or ""
    status = request.GET.get("status") or ""
    min_score = request.GET.get("min_score") or ""
    sort = request.GET.get("sort") or "score_desc"

    settings = CategoryAssortmentSettings.objects.filter(category_name=category).first()
    if not settings:
        settings = CategoryAssortmentSettings.objects.filter(is_active=True).first()

    groups = []
    if settings:
        groups = build_similar_product_groups(
            settings,
            group=group or None,
            subgroup=subgroup or None,
            status=status or None,
            min_score=min_score or None,
            sort=sort,
        )

    return render(request, "assortment/similar_products.html", {
        "settings": settings,
        "groups": groups,
        "selected_category": category,
        "selected_group": group,
        "selected_subgroup": subgroup,
        "selected_status": status,
        "selected_min_score": min_score,
        "selected_sort": sort,
    })
