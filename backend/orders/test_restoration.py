from decimal import Decimal
from uuid import uuid4
from unittest.mock import patch
from django.contrib.auth import get_user_model
from django.contrib.admin.models import LogEntry
from django.core.exceptions import PermissionDenied
from django.test import TestCase, Client
from django.urls import reverse
from customers.models import Customer
from products.models import Product, Category
from stores.models import Store, ProductStock
from loyalty.models import OrderCashback
from orders.models import Order, OrderItem, SmartupOrderSync
from orders.services import cancel_order
from orders.restoration import restore_order, RestoreConflict
from orders.restoration_models import OrderRestoration, StockImportEvidence, RestoredStockReservation


class RestorationTests(TestCase):
    def setUp(self):
        from pricing.models import CurrencyConfiguration
        CurrencyConfiguration.objects.create(pk=1, base_currency="USD")
        self.admin = get_user_model().objects.create_superuser('admin', 'test@example.test', 'test')
        self.staff = get_user_model().objects.create_user('staff', is_staff=True)
        self.customer = Customer.objects.create(telegram_id=987654321, sap_id='test-customer', full_name='Test', store_name='Test')
        self.store = Store.objects.create(store_code='t', store_name='Test')
        self.product = Product.objects.create(sap_id='test-product', name='Test', category=Category.objects.create(name='Test', slug='test'))
        self.stock = ProductStock.objects.create(store=self.store, product=self.product, quantity=8)
        self.order = Order.objects.create(customer=self.customer, order_number='TEST-RESTORE', total_amount=20, total_qty=2)
        OrderItem.objects.create(order=self.order, product_sap_id=self.product.sap_id, product_name='Frozen name',
            source_type='local', store_code='t', stock_store_code='t', quantity=2, final_price=10, line_total=20)
        self.order = cancel_order(self.order)
        self.version = self.order.updated_at.isoformat()
        self.key = uuid4()

    def restore(self, **kwargs):
        return restore_order(**dict(dict(order_id=self.order.pk, actor=self.admin, reason='Mijoz so‘rovi',
            request_id=self.key, expected_version=self.version), **kwargs))

    def assert_cancelled(self):
        self.order.refresh_from_db(); self.stock.refresh_from_db()
        self.assertEqual(self.order.status, 'cancelled')
        self.assertEqual(self.stock.quantity, 10)
        self.assertFalse(self.order.smartup_restore_hold)
        self.assertFalse(OrderRestoration.objects.exists())

    def test_restore_frozen_order_and_stock_with_audit(self):
        before = list(self.order.items.values())
        OrderCashback.objects.create(order=self.order, snapshot={'cashback_spent': '0', 'earned_state': 'cancelled'})
        sync = SmartupOrderSync.objects.create(order=self.order, status='success', smartup_deal_id='existing-123', attempts=7)
        order, replay = self.restore()
        self.stock.refresh_from_db(); sync.refresh_from_db()
        self.assertFalse(replay); self.assertEqual(order.status, 'new')
        self.assertEqual(self.stock.quantity, 8); self.assertTrue(order.smartup_restore_hold)
        self.assertEqual(order.customer_id, self.customer.pk); self.assertEqual(order.total_amount, Decimal(20))
        self.assertEqual(list(order.items.values()), before)
        self.assertEqual(sync.smartup_deal_id, 'existing-123'); self.assertEqual(sync.attempts, 7)
        self.assertEqual(sync.status, 'success'); self.assertEqual(SmartupOrderSync.objects.count(), 1)
        self.assertEqual(OrderRestoration.objects.count(), 1)
        self.assertIn('Mijoz so‘rovi', LogEntry.objects.get().change_message)

    def test_replay_only_reserves_once(self):
        self.restore(); _, replay = self.restore()
        self.stock.refresh_from_db()
        self.assertTrue(replay); self.assertEqual(self.stock.quantity, 8)
        self.assertEqual(OrderRestoration.objects.count(), 1); self.assertEqual(LogEntry.objects.count(), 1)

    def test_same_key_different_payload_conflicts(self):
        self.restore()
        with self.assertRaises(RestoreConflict): self.restore(reason='Boshqa sabab')

    def test_second_request_new_key_conflicts(self):
        self.restore()
        with self.assertRaises(RestoreConflict): self.restore(request_id=uuid4())

    def test_staff_direct_service_denied(self):
        with self.assertRaises(PermissionDenied): self.restore(actor=self.staff)
        self.assert_cancelled()

    def test_revoked_admin_denied(self):
        get_user_model().objects.filter(pk=self.admin.pk).update(is_superuser=False)
        with self.assertRaises(PermissionDenied): self.restore()
        self.assert_cancelled()

    def test_blank_reason(self):
        with self.assertRaises(RestoreConflict): self.restore(reason='   ')
        self.assert_cancelled()

    def test_stale_revision(self):
        with self.assertRaises(RestoreConflict): self.restore(expected_version='old')
        self.assert_cancelled()

    def test_historical_unknown_inventory_refused(self):
        self.order.ordercancellationreceipt_set.all().delete()
        with self.assertRaisesMessage(RestoreConflict, 'INVENTORY_REVIEW_REQUIRED'): self.restore()
        self.assert_cancelled()

    def test_changed_item_refused(self):
        self.order.items.update(final_price=99)
        with self.assertRaisesMessage(RestoreConflict, 'INVENTORY_REVIEW_REQUIRED'): self.restore()
        self.assert_cancelled()

    def test_stock_shortage_rolls_back(self):
        ProductStock.objects.filter(pk=self.stock.pk).update(quantity=1)
        with self.assertRaisesMessage(RestoreConflict, 'INSUFFICIENT_STOCK'): self.restore()
        self.assertFalse(OrderRestoration.objects.exists())
        self.order.refresh_from_db(); self.assertEqual(self.order.status, 'cancelled')

    def test_spent_cashback_refused(self):
        OrderCashback.objects.create(order=self.order, snapshot={'cashback_spent': '1'})
        with self.assertRaisesMessage(RestoreConflict, 'CASHBACK_REVIEW_REQUIRED'): self.restore()
        self.assert_cancelled()

    def test_active_sync_refused(self):
        SmartupOrderSync.objects.create(order=self.order, status='processing')
        with self.assertRaisesMessage(RestoreConflict, 'SMARTUP_BUSY'): self.restore()
        self.assert_cancelled()

    def test_audit_failure_rolls_everything_back(self):
        with patch('orders.restoration.LogEntry.objects.log_actions', side_effect=RuntimeError('audit failed')):
            with self.assertRaises(RuntimeError): self.restore()
        self.assert_cancelled()

    def test_generic_model_reopen_forbidden(self):
        self.order.status = 'new'
        with self.assertRaises(ValueError): self.order.save(update_fields=['status'])
        self.assert_cancelled()

    def test_restore_page_get_does_not_mutate(self):
        self.client.force_login(self.admin)
        response = self.client.get(reverse('admin:orders_order_restore', args=[self.order.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'dialog'); self.assertContains(response, 'Tiklash sababi')
        self.assert_cancelled()

    def test_staff_endpoint_denied(self):
        self.client.force_login(self.staff)
        response = self.client.post(reverse('admin:orders_order_restore', args=[self.order.pk]), {})
        self.assertEqual(response.status_code, 403); self.assert_cancelled()

    def test_missing_confirm_and_reason_rejected(self):
        self.client.force_login(self.admin)
        response = self.client.post(reverse('admin:orders_order_restore', args=[self.order.pk]),
            {'request_id': self.key, 'expected_version': self.version})
        self.assertEqual(response.status_code, 400); self.assert_cancelled()

    def test_csrf_enforced(self):
        client = Client(enforce_csrf_checks=True); client.force_login(self.admin)
        response = client.post(reverse('admin:orders_order_restore', args=[self.order.pk]),
            {'reason': 'Valid sabab', 'confirmed': 'on', 'request_id': self.key, 'expected_version': self.version})
        self.assertEqual(response.status_code, 403); self.assert_cancelled()

    def test_admin_post_restores(self):
        self.client.force_login(self.admin)
        response = self.client.post(reverse('admin:orders_order_restore', args=[self.order.pk]),
            {'reason': 'Valid sabab', 'confirmed': 'on', 'request_id': self.key, 'expected_version': self.version})
        self.assertEqual(response.status_code, 302)
        self.order.refresh_from_db(); self.assertEqual(self.order.status, 'new')

    def test_old_retry_after_second_cancellation_refused(self):
        order, _ = self.restore()
        cancel_order(order)
        with self.assertRaises(RestoreConflict): self.restore()

    def test_archived_order_restores_and_unarchives(self):
        Order.objects.filter(pk=self.order.pk).update(archived_at=timezone.now())
        order, _ = self.restore()
        self.assertEqual(order.status, 'new'); self.assertIsNone(order.archived_at)
        self.assertIsNotNone(OrderRestoration.objects.get().financial_evidence['archived_at_before'])

    def test_active_order_refused(self):
        self.restore()
        with self.assertRaises(RestoreConflict): self.restore(request_id=uuid4())

    def test_invalid_request_id_refused(self):
        with self.assertRaises(RestoreConflict): self.restore(request_id='bad')
        self.assert_cancelled()

    def test_button_only_for_cancelled_admin(self):
        self.client.force_login(self.admin)
        url = reverse('admin:orders_order_change', args=[self.order.pk])
        self.assertContains(self.client.get(url), 'Buyurtmani tiklash')
        self.restore()
        self.assertNotContains(self.client.get(url), 'id="restore-order-button"')

    def test_released_first_purchase_reserves_original_benefit(self):
        from customers.models import FirstPurchaseProgress, FirstPurchaseUsage
        progress, _ = FirstPurchaseProgress.objects.get_or_create(customer=self.customer)
        FirstPurchaseUsage.objects.create(progress=progress, order=self.order, state='released', discount_amount=1)
        self.restore()
        usage = FirstPurchaseUsage.objects.get(order=self.order)
        progress.refresh_from_db()
        self.assertEqual(usage.state, 'reserved'); self.assertEqual(progress.reserved_count, 1)

    def test_transferred_original_refused(self):
        from orders.models import OrderTransfer
        replacement = Order.objects.create(customer=self.customer, order_number='REPLACEMENT')
        OrderTransfer.objects.create(original=self.order, replacement=replacement, actor=self.customer,
            from_customer_id_snapshot=self.customer.pk, to_customer_id_snapshot=self.customer.pk,
            destination_store_code='t', note='Test transfer')
        with self.assertRaisesMessage(RestoreConflict, 'TRANSFER_REVIEW_REQUIRED'): self.restore()
        self.assert_cancelled()

    def test_internal_status_cancellation_records_inventory_proof(self):
        from orders.services import update_order_status
        order, _ = self.restore()
        order = update_order_status(order, 'cancelled')
        self.assertTrue(order.ordercancellationreceipt_set.filter(cancelled_version=order.updated_at).exists())
        self.stock.refresh_from_db(); self.assertEqual(self.stock.quantity, 10)

    def imported_legacy(self):
        from imports.models import ExcelImportLog
        self.order.ordercancellationreceipt_set.all().delete()
        self.stock.refresh_from_db()
        self.stock.save(update_fields=['quantity','updated_at'])
        log = ExcelImportLog.objects.create(import_type='stocks', status='success', filename='verified.xlsx')
        return StockImportEvidence.objects.create(stock=self.stock, import_log=log,
            imported_quantity=self.stock.quantity, stock_updated_at=self.stock.updated_at, file_sha256='a'*64)

    def test_historical_inventory_uses_verified_new_import(self):
        evidence = self.imported_legacy()
        self.restore()
        event = OrderRestoration.objects.get()
        self.assertEqual(event.inventory_evidence['mode'], 'absolute_import_baseline')
        self.assertEqual(event.inventory_evidence['sources'][0]['import_log_id'], evidence.import_log_id)
        self.stock.refresh_from_db(); self.assertEqual(self.stock.quantity, 8)

    def test_old_import_cannot_authorize_legacy_restore(self):
        evidence = self.imported_legacy()
        StockImportEvidence.objects.filter(pk=evidence.pk).update(stock_updated_at=self.order.updated_at-timezone.timedelta(seconds=1))
        with self.assertRaisesMessage(RestoreConflict, 'INVENTORY_REVIEW_REQUIRED'): self.restore()
        self.assert_cancelled()

    def test_failed_import_cannot_authorize_restore(self):
        evidence = self.imported_legacy()
        evidence.import_log.status='failed'; evidence.import_log.save()
        with self.assertRaisesMessage(RestoreConflict, 'INVENTORY_REVIEW_REQUIRED'): self.restore()
        self.assert_cancelled()

    def test_unrelated_manual_adjustment_is_preserved(self):
        from loyalty.models import LoyaltyAccount, LoyaltyLedger
        from loyalty.services import post_entry
        account=LoyaltyAccount.objects.get(customer=self.customer)
        entry=post_entry(account,'ADJUSTMENT', Decimal('10'), 'manual:test', order=self.order)
        self.restore()
        account.refresh_from_db(); entry.refresh_from_db()
        self.assertEqual(account.balance, Decimal('10'))
        self.assertEqual(entry.amount, Decimal('10')); self.assertEqual(LoyaltyLedger.objects.count(),1)

    def test_first_purchase_full_quota_rolls_back_stock(self):
        from customers.models import FirstPurchaseProgress, FirstPurchaseUsage
        progress,_=FirstPurchaseProgress.objects.get_or_create(customer=self.customer)
        progress.used_count=3; progress.initial_used_count=3; progress.save()
        FirstPurchaseUsage.objects.create(progress=progress, order=self.order, state='released', discount_amount=1)
        with self.assertRaisesMessage(RestoreConflict, 'FIRST_PURCHASE_LIMIT'): self.restore()
        self.assert_cancelled()

    def test_pre_reset_first_purchase_stays_in_original_cycle(self):
        from customers.models import FirstPurchaseProgress, FirstPurchaseUsage
        progress,_=FirstPurchaseProgress.objects.get_or_create(customer=self.customer)
        progress.cycle_after_order_id=self.order.pk; progress.used_count=3; progress.save()
        usage=FirstPurchaseUsage.objects.create(progress=progress,order=self.order,state='released',discount_amount=1)
        order,_=self.restore()
        progress.refresh_from_db(); usage.refresh_from_db()
        self.assertEqual(usage.state,'reserved'); self.assertEqual(progress.reserved_count,0)
        cancel_order(order)
        usage.refresh_from_db();progress.refresh_from_db()
        self.assertEqual(usage.state,'released');self.assertEqual(progress.reserved_count,0)

    def promo_usage(self, *, limit=1):
        from sales.models import PromoCode,PromoUsage
        promo=PromoCode.objects.create(code='TEST', name='Test',discount_type='fixed',value=1,
            valid_from=timezone.now()-timezone.timedelta(days=10), valid_until=timezone.now()-timezone.timedelta(days=1), global_usage_limit=limit)
        return PromoUsage.objects.create(promo=promo,customer=self.customer,order=self.order,
            discount_amount=1,status='released')

    def test_original_expired_promocode_contract_reinstated_without_repricing(self):
        usage=self.promo_usage()
        self.restore();usage.refresh_from_db()
        self.assertEqual(usage.status,'used');self.assertEqual(usage.discount_amount,1)

    def test_promocode_quota_exhaustion_refuses_atomically(self):
        from sales.models import PromoUsage
        usage=self.promo_usage()
        other=Order.objects.create(customer=self.customer,order_number='OTHER')
        PromoUsage.objects.create(promo=usage.promo,customer=self.customer,order=other,discount_amount=1)
        with self.assertRaisesMessage(RestoreConflict,'PROMO_LIMIT'):self.restore()
        self.assert_cancelled()

    def test_old_smartup_origin_status_cannot_confirm_restored_order(self):
        from orders.services import update_order_status
        order,_=self.restore()
        with self.assertRaisesMessage(ValueError,'ORDER_RESTORE_HOLD'):
            update_order_status(order,'confirmed',smartup_origin=True)
        order.refresh_from_db();self.assertEqual(order.status,'new')

    def test_old_smartup_earn_cannot_change_wallet(self):
        from loyalty.services import post_entry
        from loyalty.models import LoyaltyAccount
        self.restore();account=LoyaltyAccount.objects.get(customer=self.customer)
        with self.assertRaisesMessage(ValueError,'ORDER_RESTORE_HOLD'):
            post_entry(account,'EARN',1,'smartup-earn:old',order=self.order)
        account.refresh_from_db();self.assertEqual(account.balance,0)

    def test_stock_import_writes_absolute_provenance_with_file_hash(self):
        from tempfile import TemporaryDirectory
        from pathlib import Path
        from openpyxl import Workbook
        from imports.services.stock_excel_importer import import_stocks_from_excel
        with TemporaryDirectory() as tmp:
            file=Path(tmp)/'stocks.xlsx';book=Workbook();ws=book.active
            ws.append(['sap_id','t']);ws.append([self.product.sap_id,15]);book.save(file)
            result=import_stocks_from_excel(str(file))
        self.assertTrue(result['ok'])
        evidence=StockImportEvidence.objects.get(stock=self.stock)
        self.assertEqual(evidence.imported_quantity,15);self.assertEqual(len(evidence.file_sha256),64)
        self.assertEqual(evidence.import_log.status,'success')

    def test_reimport_preserves_restored_reservation_without_remote_send(self):
        from tempfile import TemporaryDirectory
        from pathlib import Path
        from openpyxl import Workbook
        from imports.services.stock_excel_importer import import_stocks_from_excel
        self.restore()
        with TemporaryDirectory() as tmp:
            file=Path(tmp)/'stocks.xlsx';book=Workbook();ws=book.active
            ws.append(['sap_id','t']);ws.append([self.product.sap_id,15]);book.save(file)
            self.assertTrue(import_stocks_from_excel(str(file))['ok'])
            self.stock.refresh_from_db();self.assertEqual(self.stock.quantity,13)
            cancel_order(Order.objects.get(pk=self.order.pk))
            self.stock.refresh_from_db();self.assertEqual(self.stock.quantity,15)
            self.assertTrue(import_stocks_from_excel(str(file))['ok'])
            self.stock.refresh_from_db();self.assertEqual(self.stock.quantity,15)


    def test_transfer_and_restore_admin_extensions_remain_composable(self):
        order=Order.objects.create(customer=self.customer,order_number='NORMAL-TRANSFER')
        self.client.force_login(self.admin)
        with patch('orders.transfer_admin.can_transfer',return_value=True):
            response=self.client.get(reverse('admin:orders_order_change',args=[order.pk]))
        self.assertEqual(response.status_code,200)
        self.assertContains(response,reverse('admin:orders_order_transfer',args=[order.pk]))
        self.assertNotContains(response,'id="restore-order-button"')


    def test_restored_order_cannot_be_reassigned_without_reservation_reconciliation(self):
        from orders.transfer_api import perform,TransferError
        self.restore()
        with self.assertRaisesMessage(TransferError,'Tiklangan buyurtmaning'):
            perform(self.customer,self.order.pk,self.customer.pk,self.store.store_code,'Move')
        self.order.refresh_from_db();self.stock.refresh_from_db()
        self.assertEqual(self.order.customer_id,self.customer.pk);self.assertEqual(self.stock.quantity,8)
        self.assertEqual(RestoredStockReservation.objects.get().quantity,2)

    def test_transfer_button_hidden_for_restored_reservation(self):
        order,_=self.restore();self.client.force_login(self.admin)
        with patch('orders.transfer_admin.can_transfer',return_value=True):
            response=self.client.get(reverse('admin:orders_order_change',args=[order.pk]))
        self.assertEqual(response.status_code,200)
        self.assertNotContains(response,reverse('admin:orders_order_transfer',args=[order.pk]))


from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from django.db import connections, connection
from django.test import TransactionTestCase, skipUnlessDBFeature
from django.utils import timezone


@skipUnlessDBFeature('has_select_for_update')
class RestorationConcurrencyTests(TransactionTestCase):
    setUp = RestorationTests.setUp
    restore = RestorationTests.restore

    def race(self, same_key):
        barrier = Barrier(2)
        def run(index):
            connections.close_all()
            actor = get_user_model().objects.get(pk=self.admin.pk)
            barrier.wait(timeout=5)
            try:
                return restore_order(order_id=self.order.pk, actor=actor, reason='Mijoz so‘rovi',
                    request_id=self.key if same_key or index == 0 else uuid4(), expected_version=self.version)[1]
            except RestoreConflict:
                return 'conflict'
            finally:
                connections.close_all()
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(run, [0, 1]))
        self.stock.refresh_from_db()
        self.assertEqual(self.stock.quantity, 8)
        self.assertEqual(OrderRestoration.objects.count(), 1)
        self.assertEqual(LogEntry.objects.count(), 1)
        return results

    def test_parallel_identical_requests_are_idempotent(self):
        self.assertCountEqual(self.race(True), [False, True])

    def test_parallel_different_requests_transition_once(self):
        self.assertCountEqual(self.race(False), [False, 'conflict'])

    def test_restore_racing_absolute_import_reserves_exactly_once(self):
        from tempfile import TemporaryDirectory
        from pathlib import Path
        from openpyxl import Workbook
        from imports.services.stock_excel_importer import import_stocks_from_excel
        barrier=Barrier(2)
        with TemporaryDirectory() as tmp:
            file=Path(tmp)/'stock.xlsx';book=Workbook();ws=book.active
            ws.append(['sap_id','t']);ws.append([self.product.sap_id,15]);book.save(file)
            def restore_task():
                connections.close_all();barrier.wait(timeout=5)
                try:return self.restore()
                finally:connections.close_all()
            def import_task():
                connections.close_all();barrier.wait(timeout=5)
                try:return import_stocks_from_excel(str(file))
                finally:connections.close_all()
            with ThreadPoolExecutor(max_workers=2) as pool:
                first=pool.submit(restore_task);second=pool.submit(import_task)
                first.result(timeout=15);self.assertTrue(second.result(timeout=15)['ok'])
        self.stock.refresh_from_db();self.assertEqual(self.stock.quantity,13)
        self.assertEqual(RestoredStockReservation.objects.count(),1)


@skipUnlessDBFeature('has_select_for_update')
class ConnectorRestorationTests(TestCase):
    setUp = RestorationTests.setUp
    restore = RestorationTests.restore

    def test_discovery_cannot_enqueue_restored_order(self):
        from smartup.discovery import discover_orders
        from smartup.models import SmartupOrderSync as Delivery
        self.restore()
        with patch('smartup.discovery.discovery_boundary', return_value=self.order.created_at-timezone.timedelta(days=1)):
            self.assertEqual(discover_orders(), 0)
        self.assertFalse(Delivery.objects.exists())

    def test_held_existing_root_and_child_cannot_be_claimed(self):
        from smartup.queue import claim_job
        from smartup.models import SmartupOrderSync as Delivery
        root = Delivery.objects.create(order=self.order, mini_app_order_number=self.order.order_number)
        child = Delivery.objects.create(parent=root, mini_app_order_number=self.order.order_number, store_code='t')
        self.restore()
        with patch('smartup.queue.integration_boundary', return_value=self.order.created_at-timezone.timedelta(days=1)):
            self.assertIsNone(claim_job())
        child.refresh_from_db(); self.assertEqual(child.attempt_count, 0)
        self.assertEqual(child.status, 'pending')

    def test_stale_job_cannot_pass_write_ahead_guard(self):
        from smartup.queue import reserve_future_write
        from smartup.models import SmartupOrderSync as Delivery
        job = Delivery.objects.create(order=self.order, mini_app_order_number=self.order.order_number)
        _ = job.source_order  # Cache pre-restore version deliberately.
        self.restore()
        job.status='processing'; job.lock_token=uuid4(); job.locked_until=timezone.now()+timezone.timedelta(minutes=5); job.save()
        self.assertFalse(reserve_future_write(job))
        job.refresh_from_db(); self.assertIsNone(job.write_started_at)

    def test_existing_ids_are_captured_and_unchanged(self):
        from smartup.models import SmartupOrderSync as Delivery
        job = Delivery.objects.create(order=self.order, mini_app_order_number=self.order.order_number,
            status='synced', smartup_order_id='remote-existing', write_started_at=timezone.now())
        self.restore()
        job.refresh_from_db(); self.assertEqual(job.smartup_order_id, 'remote-existing')
        self.assertIsNotNone(job.write_started_at); self.assertEqual(job.status, 'synced')
        self.assertEqual(OrderRestoration.objects.get().sync_evidence['connector'][0]['smartup_order_id'], 'remote-existing')

    def reconciliation(self):
        from smartup.models import SmartupOrderSync as Delivery, SmartupReconciliation
        job=Delivery.objects.create(order=self.order,mini_app_order_number=self.order.order_number,
            status='synced',smartup_order_id='old-deal')
        return SmartupReconciliation.objects.create(sync=job,deal_id='old-deal',
            contract={'order_id':self.order.pk,'order_number':self.order.order_number,'cashback_spent':'0'},
            next_check_at=timezone.now()-timezone.timedelta(minutes=1))

    def test_old_correction_is_quarantined_without_money_adapter(self):
        from unittest.mock import Mock
        from smartup.models import SmartupCorrection
        from smartup.corrections import consume_correction_once
        rec=self.reconciliation()
        correction=SmartupCorrection.objects.create(reconciliation=rec,order=self.order,customer=self.customer,
            idempotency_key='old-correction',correction_type='ORDER_CANCELLED',refund_amount=1)
        self.restore();adapter=Mock()
        self.assertTrue(consume_correction_once(adapter=adapter))
        adapter.assert_not_called();correction.refresh_from_db()
        self.assertEqual(correction.status,'MANUAL_REVIEW');self.assertEqual(correction.failure_code,'order_restore_hold')

    def test_archive_worker_skips_held_order_without_remote_reads(self):
        from unittest.mock import Mock
        from smartup.archive_worker import run_archive_once
        self.reconciliation();self.restore();client=Mock()
        self.assertFalse(run_archive_once(client))
        self.assertEqual(client.mock_calls,[])

    def test_inflight_archive_read_is_fenced_after_restore(self):
        from unittest.mock import Mock
        from smartup.archive_worker import run_archive_once
        rec=self.reconciliation();client=Mock()
        def restore_during_read(*args):
            self.restore();return None
        client.find_archive_order_by_id.side_effect=restore_during_read
        self.assertTrue(run_archive_once(client))
        rec.refresh_from_db();self.assertEqual(rec.last_error,'order_restore_hold')
        self.order.refresh_from_db();self.assertEqual(self.order.status,'new')

    def test_preparation_guard_reloads_cached_order_hold(self):
        from unittest.mock import Mock
        from smartup.models import SmartupOrderSync as Delivery
        from smartup.preparation import prepare_snapshot
        from smartup.errors import ValidationIssue
        job=Delivery.objects.create(order=self.order,mini_app_order_number=self.order.order_number)
        _=job.source_order
        self.restore();client=Mock()
        with self.assertRaises(ValidationIssue):prepare_snapshot(job,None,client)
        self.assertEqual(client.mock_calls,[])

@skipUnlessDBFeature('has_select_for_update')
class RestorationMigrationTests(TransactionTestCase):
    setUp = RestorationTests.setUp

    def test_0014_applies_to_existing_schema_without_changing_orders(self):
        from importlib import import_module
        from django.db.migrations.loader import MigrationLoader
        from django.test import override_settings
        from orders.restoration_models import OrderCancellationReceipt
        before_order = (self.order.pk, self.order.customer_id, self.order.total_amount, self.order.status)
        # Build the actual predecessor migration state, without running unrelated
        # legacy data seeds that require specific production customer identities.
        with override_settings(MIGRATION_MODULES={}):
            migration = import_module('orders.migrations.0014_order_restoration').Migration('0014_order_restoration', 'orders')
            loader = MigrationLoader(connection)
            state = loader.project_state([loader.check_key(dep, 'orders') for dep in migration.dependencies])
        with connection.schema_editor() as editor:
            editor.delete_model(RestoredStockReservation)
            editor.delete_model(StockImportEvidence)
            editor.delete_model(OrderRestoration)
            editor.delete_model(OrderCancellationReceipt)
            editor.remove_field(Order, Order._meta.get_field('smartup_restore_hold'))
        migration = import_module('orders.migrations.0014_order_restoration').Migration('0014_order_restoration', 'orders')
        with connection.schema_editor() as editor:
            migration.apply(state, editor)
        self.order.refresh_from_db()
        self.assertEqual((self.order.pk, self.order.customer_id, self.order.total_amount, self.order.status), before_order)
        self.assertFalse(self.order.smartup_restore_hold)
        self.assertEqual(OrderRestoration.objects.count(), 0)
