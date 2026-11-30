from collections import defaultdict
from decimal import Decimal

from assortment.services.segments import (
    build_category_segment_stats,
)


IMPORTANT_FIELDS = {
    "Bluetooth versiyasi",
    "Ishlash masofasi",
    "Quloqchin zaryadi",
    "Mikrafonlar soni",
    "Game mode",
    "Shovqinni bekor qilish",
    "Simsiz zaryadlash",
}


def normalize_value(value):
    return str(value or "").strip().lower().replace(" ", "")


def similarity_key(item):
    rows = item.get("config_rows") or []
    pairs = []

    for row in rows:
        name = row.get("name")
        value = row.get("value")

        if name in IMPORTANT_FIELDS:
            pairs.append((name, normalize_value(value)))

    return tuple(sorted(pairs))


def decision_score(item):
    units = Decimal(str(item.get("units") or 0))
    margin = Decimal(str(item.get("margin") or 0))
    score = Decimal(str(item.get("score") or 0))
    coverage = Decimal(str(item.get("coverage_months") or 0))

    coverage_score = Decimal("10")
    if coverage > 12:
        coverage_score = Decimal("1")
    elif coverage > 6:
        coverage_score = Decimal("3")
    elif coverage > 3:
        coverage_score = Decimal("6")
    elif coverage > 0:
        coverage_score = Decimal("9")

    return float(
        (units * Decimal("0.40")) +
        (margin * Decimal("0.25")) +
        (score * Decimal("3.0")) +
        (coverage_score * Decimal("2.0"))
    )


def build_similar_product_groups(category_settings, group=None, subgroup=None, status=None, min_score=None, sort="score_desc"):
    stats = build_category_segment_stats(
        category_settings=category_settings,
        group=group,
        subgroup=subgroup,
        status=status,
        min_score=min_score,
        sort=sort,
    )

    all_items = []
    for segment in stats:
        for item in segment.get("items", []):
            item["segment_label"] = str(segment["segment"])
            all_items.append(item)

    buckets = defaultdict(list)

    for item in all_items:
        key = similarity_key(item)
        if key:
            buckets[key].append(item)

    groups = []

    for key, items in buckets.items():
        if len(items) < 2:
            continue

        for item in items:
            item["decision_score"] = decision_score(item)

        items = sorted(items, key=lambda x: x["decision_score"], reverse=True)

        keep = items[0]
        alternatives = items[1:]

        groups.append({
            "key": key,
            "keep": keep,
            "alternatives": alternatives,
            "items": items,
            "count": len(items),
        })

    groups.sort(key=lambda g: g["keep"].get("units", 0), reverse=True)

    return groups
