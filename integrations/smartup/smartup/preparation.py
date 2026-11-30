from .errors import ValidationIssue
from .customers import resolve_customer
from .payload import build_order_payload


def prepare_order(job, client):
    from .models import SmartupStoreMapping
    from .legacy_guard import check_legacy_order
    check_legacy_order(job.source_order.pk)
    from orders.models import Order
    if Order.objects.filter(pk=job.source_order.pk, smartup_restore_hold=True).exists():
        raise ValidationIssue('order_restore_hold')
    if job.source_order.status == 'cancelled':
        raise ValidationIssue('order_cancelled')
    from .financial_source import refresh_retry_source
    refresh_retry_source(job)
    from .branch_review import apply_source
    apply_source(job)
    codes = ({i.store_code for i in job._fresh_items} if hasattr(job, '_fresh_items')
             else set(job.original_items.values_list("store_code", flat=True)))
    if len(codes) != 1:
        raise ValidationIssue("multi_store_unsupported")
    code = codes.pop()
    if str(job.source_order.customer.store_code) != str(code) and all(i.source_type=='local' for i in (getattr(job,'_fresh_items',None) or job.original_items.all())):
        raise ValidationIssue('store_customer_mismatch',{'mini_store':str(job.source_order.customer.store_code),
            'order_stores':[str(code)],'reason':'customer_store_changed_since_order'})
    from .store_coverage import require_store
    require_store(code)
    mapping = SmartupStoreMapping.objects.filter(store_id=code, is_active=True).first()
    if mapping is None:
        raise ValidationIssue("store_mapping_missing")
    return prepare_snapshot(job, mapping, client)


def prepare_snapshot(job, mapping, client, *, persist_customer=True):
    """Shared real resolver pipeline; explicit mapping permits an isolated READ smoke."""
    from orders.models import Order
    if Order.objects.filter(pk=job.source_order.pk, smartup_restore_hold=True).exists():
        raise ValidationIssue('order_restore_hold')
    if job.source_order.status == "cancelled":
        raise ValidationIssue("order_cancelled")
    from .financial_source import refresh_retry_source
    refresh_retry_source(job)
    from .branch_review import apply_source
    apply_source(job)
    codes = ({i.store_code for i in job._fresh_items} if hasattr(job, '_fresh_items')
             else set(job.original_items.values_list("store_code", flat=True)))
    if codes != {str(mapping.store_id)}:
        raise ValidationIssue('store_customer_mismatch',{'mini_app_stores':sorted(codes),
            'smartup_store':str(mapping.store_id),'smartup_room_name':mapping.smartup_workplace_name})
    client.validate_automation_identity(room_id=mapping.smartup_workplace_code)
    person_id = resolve_customer(job.source_order.customer, mapping.smartup_workplace_code, client,
                                 persist=persist_customer)
    for result, field, expected in (
        (client.search_workplace(mapping.smartup_workplace_code), "room_id", mapping.smartup_workplace_code),
        (client.search_representative(mapping.smartup_representative_code, mapping.smartup_workplace_code),
         "user_id", mapping.smartup_representative_code),
    ):
        if (result["count"] != 1 or len(result["rows"]) != 1
                or str(result["rows"][0][field]) != expected):
            raise ValidationIssue("store_mapping_missing")
    metadata, model = client.get_add_model()
    validate_session_access(model, mapping)
    price_types = client.get_price_types(room_id=mapping.smartup_workplace_code,
                                        person_id=person_id,
                                        warehouse_id=mapping.smartup_warehouse_code)
    matches = [p for p in price_types if str(p["id"]) == mapping.price_type_id]
    if len(matches) != 1:
        raise ValidationIssue("price_type_missing")
    price_type = matches[0]
    products = client.get_products(deal_id=None, room_id=mapping.smartup_workplace_code,
                                   person_id=person_id, warehouse_id=mapping.smartup_warehouse_code,
                                   price_type_id=mapping.price_type_id, similar_product_id=None, inn_product_type_id=None,
                                   delivery_date=model.get("delivery_date"), split_card="N", ignore_ids=[], ignore_balance="Y")
    ids = [client.resolve_product_by_code(products, item.product_sap_id)["product_id"]
           for item in (getattr(job, "_fresh_items", None) or job.original_items.order_by("source_order_item_id"))]
    context = client.get_next_step({"room_id": mapping.smartup_workplace_code,
                                   "user_id": mapping.smartup_representative_code,
                                   "person_id": person_id, "deal_date": model.get("deal_date"),
                                   "delivery_date": model.get("delivery_date"), "delivery_number": None,
                                   "product_ids": list(dict.fromkeys(ids)), "warehouse_ids": [mapping.smartup_warehouse_code]})
    if context.get('room_id') and str(context['room_id'])!=mapping.smartup_workplace_code:
        observed=client.search_workplace(str(context['room_id']))
        observed_name=observed['rows'][0]['name'] if observed['count']==1 else str(context['room_id'])
        raise ValidationIssue('store_customer_mismatch',{'mini_app_stores':sorted(codes),
            'smartup_room_id':str(context['room_id']),'smartup_room_name':observed_name})
    if "balance" in context:
        from .protocol import rows
        from .payload import number
        balance = rows(context["balance"], ["warehouse_id", "product_id", "card_id", "exp_date_id", "quant"])
        for product in products:
            matches = [b for b in balance if str(b["warehouse_id"]) == mapping.smartup_warehouse_code
                       and str(b["product_id"]) == str(product["product_id"])
                       and (not product.get("card_id") or b["card_id"] == product["card_id"])
                       and (not product.get("exp_date_id") or b["exp_date_id"] == product["exp_date_id"])]
            product["quant"] = str(sum((number(b["quant"]) for b in matches), 0))
    if "mml_products" in context:
        for product in products:
            product["mml"] = "Y" if str(product["product_id"]) in map(str, context["mml_products"]) else "N"
    payload, report = build_order_payload(job, mapping, person_id, model, context, products, price_type)
    # The captured setFinalData adds actions/overloads, so never ignore them.
    extra = client.find_extra_data(payload)
    if extra["actions"] or extra["overloads"]:
        raise ValidationIssue("promotion_review_required", report)
    report["promotions_checked"] = True
    # Resolve the captured action without invoking any save/write method.
    client.resolve_save_action(metadata)
    return payload, report


def validate_session_access(model, mapping):
    # Frontend room_param filters allowed rooms; dis_user locks a preset user.
    # Lookup visibility alone does not authorize creating in that room/user.
    if "room_ids" in model and mapping.smartup_workplace_code not in map(str, model["room_ids"]):
        raise ValidationIssue("session_room_not_allowed")
    if model.get("user_id") and str(model["user_id"]) != mapping.smartup_representative_code:
        raise ValidationIssue("session_representative_locked")
