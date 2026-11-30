"""Explicit, audited cancelled -> new transition; never calls checkout or sync."""
import hashlib
import json
from decimal import Decimal
from uuid import UUID
from django.contrib.auth import get_user_model
from django.contrib.admin.models import LogEntry, CHANGE
from django.core.exceptions import PermissionDenied
from django.db import connection, transaction, IntegrityError
from django.utils import timezone
from customers.models import Customer, FirstPurchaseUsage
from loyalty.models import OrderCashback, LoyaltyLedger
from sales.promo_models import PromoUsage
from stores.models import ProductStock
from .models import Order, SmartupOrderSync, OrderTransfer
from .restoration_models import OrderCancellationReceipt, OrderRestoration, StockImportEvidence, RestoredStockReservation


class RestoreConflict(ValueError):
    pass


def is_restore_admin(user):
    # Existing deployment has no role groups; Kanban Admin is Django superuser.
    return bool(user and user.is_authenticated and user.is_active and user.is_staff and user.is_superuser)


def fingerprint(order):
    body = {'customer': order.customer_id, 'currency': order.currency,
            'amount': str(order.total_amount), 'qty': order.total_qty,
            'discount': order.discount_breakdown,
            'items': list(order.items.order_by('pk').values())}
    return hashlib.sha256(json.dumps(body, sort_keys=True, default=str).encode()).hexdigest()


def record_cancellation(order, stocks):
    OrderCancellationReceipt.objects.create(order=order, cancelled_version=order.updated_at,
        fingerprint=fingerprint(order), stocks=[{'stock_id': row.pk,
        'product_id': row.product_id, 'store_id': row.store_id, 'quantity': qty}
        for row, qty in stocks if qty])


def sync_evidence(order):
    legacy = list(SmartupOrderSync.objects.select_for_update().filter(order=order).values())
    for row in legacy:
        if row['status'] == 'processing':
            raise RestoreConflict('SMARTUP_BUSY: Sinxronlash tugashini kuting.')
    # Connector is a separate Django application sharing this database. Never
    # import its worker/settings into the web process or clear any identifiers.
    table = 'smartup_smartupordersync'
    connector = []
    if table in connection.introspection.table_names():
        suffix = ' FOR UPDATE' if connection.features.has_select_for_update else ''
        with connection.cursor() as cursor:
            cursor.execute('SELECT id, status, smartup_order_id, write_started_at, lock_token, locked_until '
                'FROM smartup_smartupordersync WHERE order_id = %s OR parent_id IN '
                '(SELECT id FROM smartup_smartupordersync WHERE order_id = %s) ORDER BY id' + suffix,
                [order.pk, order.pk])
            connector = [dict(zip([c[0] for c in cursor.description], row)) for row in cursor.fetchall()]
        for row in connector:
            if row['status'] == 'processing' or row['lock_token'] or (
                    row['locked_until'] and row['locked_until'] > timezone.now()):
                raise RestoreConflict('SMARTUP_BUSY: Sinxronlash tugashini kuting.')
    return json.loads(json.dumps({'legacy': legacy, 'connector': connector}, default=str))


@transaction.atomic
def restore_order(*, order_id, actor, reason, request_id, expected_version):
    if not is_restore_admin(actor) or not get_user_model().objects.filter(
            pk=actor.pk, is_active=True, is_staff=True, is_superuser=True).exists():
        raise PermissionDenied
    if not isinstance(reason, str) or not 3 <= len(reason.strip()) <= 1000:
        raise RestoreConflict('Sabab 3–1000 belgidan iborat bo‘lishi kerak.')
    reason = reason.strip()
    try:
        request_id = UUID(str(request_id))
    except (ValueError, TypeError, AttributeError):
        raise RestoreConflict('Tasdiqlash belgisi noto‘g‘ri.')
    initial = Order.objects.only('customer_id').get(pk=order_id)
    Customer.objects.select_for_update().get(pk=initial.customer_id)
    order = Order.objects.select_for_update().get(pk=order_id)
    if initial.customer_id != order.customer_id:
        raise RestoreConflict('Buyurtma o‘zgargan. Sahifani yangilang.')
    prior = OrderRestoration.objects.filter(request_id=request_id).first()
    if prior:
        if prior.order_id != order.pk or prior.actor_id != actor.pk or prior.reason != reason or str(expected_version) != prior.cancelled_version.isoformat():
            raise RestoreConflict('IDEMPOTENCY_CONFLICT')
        if order.status == Order.STATUS_CANCELLED:
            raise RestoreConflict('Buyurtma qayta bekor qilingan. Sahifani yangilang.')
        return order, True
    if order.status != Order.STATUS_CANCELLED or order.updated_at.isoformat() != str(expected_version):
        raise RestoreConflict('Buyurtma holati o‘zgargan. Sahifani yangilang.')
    if OrderTransfer.objects.filter(original_id=order.pk).exists():
        raise RestoreConflict('TRANSFER_REVIEW_REQUIRED: Buyurtma boshqa buyurtmaga o‘tkazilgan. Takroriy aktivlashtirish bloklangan.')
    evidence = sync_evidence(order)
    receipt = OrderCancellationReceipt.objects.filter(order=order, cancelled_version=order.updated_at).first()
    inventory = reserve_inventory(order, receipt)
    from .restoration_finance import restore_finance
    finance = restore_finance(order)
    finance['archived_at_before'] = order.archived_at
    cancelled_version = order.updated_at
    # Sole explicit bypass of generic reopen prohibition: all guards and stock
    # reservation above are in this transaction. No save signals or sync enqueue.
    changed = Order.objects.filter(pk=order.pk, status=Order.STATUS_CANCELLED,
        updated_at=cancelled_version).update(status=Order.STATUS_NEW,
        smartup_restore_hold=True, archived_at=None, updated_at=timezone.now())
    if changed != 1:
        raise RestoreConflict('Buyurtma o‘zgargan. Sahifani yangilang.')
    try:
        with transaction.atomic():
            event = OrderRestoration.objects.create(request_id=request_id, order=order,
                actor=actor, reason=reason, cancelled_version=cancelled_version, sync_evidence=evidence,
                financial_evidence=json.loads(json.dumps(finance, default=str)), inventory_evidence=inventory)
    except IntegrityError as exc:
        raise RestoreConflict('IDEMPOTENCY_CONFLICT: Tasdiqlash belgisi allaqachon ishlatilgan.') from exc
    LogEntry.objects.log_actions(user_id=actor.pk,
        queryset=[order], action_flag=CHANGE, change_message=json.dumps({
            'action': 'restore_order', 'from': 'cancelled', 'to': 'new',
            'reason': reason, 'request_id': str(event.pk), 'smartup_hold': True}, ensure_ascii=False))
    order.refresh_from_db()
    return order, False


def reserve_inventory(order, receipt):
    from products.models import Product
    from stores.models import Store
    if receipt:
        if receipt.fingerprint != fingerprint(order):
            raise RestoreConflict('INVENTORY_REVIEW_REQUIRED: Buyurtma tarkibi bekor qilinganidan keyin o‘zgargan.')
        plan = receipt.stocks
        mode = 'cancellation_receipt'
    else:
        needs = {}
        for item in order.items.order_by('pk'):
            code = item.stock_store_code or item.store_code
            product = Product.objects.filter(sap_id=item.product_sap_id).first()
            store = Store.objects.filter(store_code=code, is_active=True).first()
            if not product or not store or item.quantity <= 0:
                raise RestoreConflict('STOCK_SOURCE_MISSING: Tarixiy mahsulot yoki ombor topilmadi.')
            key = product.pk, store.pk
            needs[key] = needs.get(key, 0) + item.quantity
        # Read exact origin pairs, never substitute a current customer store.
        available = {(r.product_id, r.store_id): r for r in ProductStock.objects.filter(
            product_id__in=[k[0] for k in needs], store_id__in=[k[1] for k in needs])}
        if any(k not in available for k in needs):
            raise RestoreConflict('STOCK_SOURCE_MISSING: Tarixiy ombor qoldig‘i yozuvi yo‘q.')
        plan = [dict(stock_id=available[k].pk, product_id=k[0], store_id=k[1], quantity=q) for k,q in needs.items()]
        mode = 'absolute_import_baseline'
    if not plan:
        raise RestoreConflict('INVENTORY_REVIEW_REQUIRED: Buyurtma tarkibi bo‘sh.')
    stocks = {r.pk:r for r in ProductStock.objects.select_for_update().filter(
        pk__in=[r['stock_id'] for r in plan]).order_by('pk')}
    sources = []
    changes = []
    for row in plan:
        stock = stocks.get(row['stock_id'])
        if not stock or stock.product_id != row['product_id'] or stock.store_id != row['store_id'] or row['quantity'] <= 0:
            raise RestoreConflict('STOCK_SOURCE_MISSING: Ombor manbasi o‘zgargan.')
        if mode == 'absolute_import_baseline':
            baseline = StockImportEvidence.objects.select_for_update().select_related('import_log').filter(stock=stock).first()
            if (not baseline or baseline.import_log.status != 'success' or not baseline.file_sha256
                or baseline.stock_updated_at <= order.updated_at or baseline.stock_updated_at > stock.updated_at):
                raise RestoreConflict('INVENTORY_REVIEW_REQUIRED: Bekor qilishdan keyingi tasdiqlangan qoldiq importini kuting.')
            sources.append({'stock_id':stock.pk,'import_log_id':baseline.import_log_id,
                'file_sha256':baseline.file_sha256,'imported_quantity':baseline.imported_quantity,
                'imported_at':baseline.stock_updated_at.isoformat()})
        if stock.quantity < row['quantity']:
            raise RestoreConflict('INSUFFICIENT_STOCK: '+str(stock.product.sap_id)+' / '+str(stock.store.store_code)+' — qoldiq '+str(stock.quantity)+', kerak '+str(row['quantity']))
        row = dict(row, quantity_before=stock.quantity, quantity_after=stock.quantity-row['quantity'])
        changes.append(row)
        stock.quantity = row['quantity_after']
        stock.save(update_fields=['quantity','updated_at'])
        RestoredStockReservation.objects.update_or_create(order=order, stock=stock, defaults={'quantity':row['quantity']})
    return {'mode':mode,'plan':changes,'sources':sources}
