import io
import uuid
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from threading import Barrier
from unittest import skipUnless
from unittest.mock import patch

from django.contrib.auth.models import Permission, User
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import IntegrityError, close_old_connections, connection, transaction
from django.test import Client, TestCase, TransactionTestCase
from django.urls import reverse
from PIL import Image

from customers.models import Customer
from orders.models import Order
from .adjustments import MAX_FILE, adjust_balance, prepare_evidence
from .models import AdjustmentEvidence, LoyaltyAccount, LoyaltyLedger, ManualAdjustment
from .services import cancellation_entries, post_entry, reverse_entry


def customer(number=1):
    return Customer.objects.create(telegram_id=900000 + number, sap_id='manual-test-' + str(number),
                                   full_name='Test customer', store_name='Test shop')


def user():
    operator = User.objects.create_user('adjustment-operator', is_staff=True)
    operator.user_permissions.add(*Permission.objects.filter(content_type__app_label='loyalty', codename__in=[
        'view_loyaltyaccount', 'view_manualadjustment', 'adjust_balance', 'reverse_adjustment']))
    return operator


def image_file():
    stream = io.BytesIO()
    Image.new('RGB', (2, 2), 'white').save(stream, format='PNG')
    return SimpleUploadedFile('proof.png', stream.getvalue(), content_type='image/png')


class AdjustmentTests(TestCase):
    def setUp(self):
        self.customer = customer()
        self.account = LoyaltyAccount.objects.get(customer=self.customer)
        self.operator = user()
        self.order = Order.objects.create(customer=self.customer, order_number='MANUAL-1')

    def apply(self, **changes):
        arguments = dict(account_id=self.account.pk, operator=self.operator, key=uuid.uuid4(),
                         amount='100.00', reason='goodwill', note='Support ticket #123')
        arguments.update(changes)
        return adjust_balance(**arguments)

    def balance(self):
        self.account.refresh_from_db()
        return self.account.balance

    def test_credit_debit_and_audit(self):
        credit = self.apply(order_id=self.order.pk, uploads=[image_file()])
        debit = self.apply(amount='-25.25', reason='other', note='Correct a mistake')
        self.assertEqual(self.balance(), Decimal('74.75'))
        self.assertEqual(credit.ledger.balance_before, Decimal('0'))
        self.assertEqual(debit.ledger.balance_before, Decimal('100'))
        self.assertEqual(debit.ledger.balance_after, Decimal('74.75'))
        self.assertEqual(credit.operator_id, self.operator.pk)
        self.assertEqual(credit.operator_name, self.operator.username)
        self.assertTrue(credit.created_at)
        self.assertEqual(credit.evidence.count(), 1)
        self.assertEqual(len(credit.evidence.get().sha256), 64)

    def test_idempotency_full_payload(self):
        key = uuid.uuid4()
        first = self.apply(key=key, uploads=[image_file()])
        self.assertEqual(first.pk, self.apply(key=key, uploads=[image_file()]).pk)
        for delta in ({'amount': '101'}, {'note': 'Different note'}, {'reason': 'other'},
                      {'order_id': self.order.pk}, {'uploads': []}):
            arguments = dict(key=key, uploads=[image_file()])
            arguments.update(delta)
            with self.subTest(delta=delta), self.assertRaises(ValidationError):
                self.apply(**arguments)
        self.assertEqual(self.balance(), Decimal('100'))
        self.assertEqual(ManualAdjustment.objects.count(), 1)

    def test_reversal_preserves_original_and_is_idempotent(self):
        credit = self.apply()
        key = uuid.uuid4()
        reversal = self.apply(key=key, reversal_id=credit.pk, note='Duplicate credit')
        self.assertEqual(reversal.ledger.reversal_of_id, credit.ledger_id)
        self.assertEqual(reversal.reverses_id, credit.pk)
        self.assertEqual(self.apply(key=key, reversal_id=credit.pk, note='Duplicate credit').pk, reversal.pk)
        with self.assertRaises(ValidationError):
            self.apply(reversal_id=credit.pk)
        with self.assertRaises(ValidationError):
            self.apply(reversal_id=reversal.pk)
        with self.assertRaises(ValueError):
            reverse_entry(credit.ledger)
        self.assertEqual(self.balance(), 0)
        self.assertEqual(ManualAdjustment.objects.count(), 2)

    def test_reversal_of_debit_credits_balance(self):
        self.apply()
        debit = self.apply(amount='-30')
        self.apply(reversal_id=debit.pk)
        self.assertEqual(self.balance(), 100)

    def test_insufficient_balance_and_reversal_are_rejected(self):
        with self.assertRaises(ValidationError):
            self.apply(amount='-1')
        credit = self.apply()
        post_entry(self.account, 'SPEND', -90, 'test:spend')
        with self.assertRaises(ValidationError):
            self.apply(reversal_id=credit.pk)
        self.assertEqual(self.balance(), 10)
        self.assertEqual(ManualAdjustment.objects.count(), 1)

    def test_frozen_blocks_new_postings_but_replay_is_safe(self):
        key = uuid.uuid4()
        first = self.apply(key=key)
        LoyaltyAccount.objects.filter(pk=self.account.pk).update(status='frozen')
        self.assertEqual(self.apply(key=key).pk, first.pk)
        with self.assertRaises(ValidationError):
            self.apply()
        with self.assertRaises(ValidationError):
            self.apply(reversal_id=first.pk)

    def test_validation(self):
        invalid = [dict(amount=v) for v in ('0', '-0', 'NaN', 'Infinity', '1.001', '1000000000000', 'bad')]
        invalid += [dict(note=' '), dict(note='x'*4001), dict(reason=''), dict(reason='unknown'),
                    dict(reason='reversal'), dict(reason='order_correction'), dict(reason='refund_correction'), dict(key='bad')]
        for changes in invalid:
            with self.subTest(changes=changes), self.assertRaises(ValidationError):
                self.apply(**changes)
        self.assertEqual(self.balance(), 0)
        self.assertFalse(LoyaltyLedger.objects.exists())

    def test_order_owner_and_required_order(self):
        other = customer(2)
        order = Order.objects.create(customer=other, order_number='MANUAL-2')
        with self.assertRaises(ValidationError):
            self.apply(order_id=order.pk)
        with self.assertRaises(ValidationError):
            self.apply(order_id=999999)
        change = self.apply(reason='order_correction', order_id=self.order.pk)
        self.assertEqual(change.ledger.order_id, self.order.pk)

    def test_rbac(self):
        unauthorized = User.objects.create_user('unauthorized', is_staff=True)
        for kwargs in ({}, {'reversal_id': 1}):
            with self.assertRaises(PermissionDenied):
                self.apply(operator=unauthorized, **kwargs)
        self.operator.is_active = False
        with self.assertRaises(PermissionDenied):
            self.apply()
        self.assertFalse(LoyaltyLedger.objects.exists())

    def test_atomic_rollback_includes_evidence_and_balance(self):
        original = AdjustmentEvidence.objects.create
        calls = []
        def fail_second(*args, **kwargs):
            calls.append(True)
            if len(calls) == 2:
                raise RuntimeError('simulated storage failure')
            return original(*args, **kwargs)
        with patch.object(AdjustmentEvidence.objects, 'create', side_effect=fail_second):
            with self.assertRaises(RuntimeError):
                self.apply(uploads=[image_file(), image_file()])
        self.assertEqual(self.balance(), 0)
        self.assertFalse(LoyaltyLedger.objects.exists())
        self.assertFalse(ManualAdjustment.objects.exists())
        self.assertFalse(AdjustmentEvidence.objects.exists())

    def test_files_reject_fake_oversized_and_too_many(self):
        invalid = [
            [SimpleUploadedFile('proof.html', b'<script>alert(1)</script>')],
            [SimpleUploadedFile('proof.png', b'not a png')],
            [SimpleUploadedFile('proof.pdf', b'not a pdf')],
            [SimpleUploadedFile('proof.pdf', b'%PDF-' + b'x' * MAX_FILE)],
            [image_file() for _ in range(6)],
        ]
        for files in invalid:
            with self.subTest(files=len(files)), self.assertRaises(ValidationError):
                self.apply(uploads=files)
        self.assertFalse(ManualAdjustment.objects.exists())

    def test_database_immutability_even_queryset_and_sql(self):
        change = self.apply(uploads=[image_file()])
        for model, pk, field, value in (
            (LoyaltyLedger, change.ledger_id, 'description', 'tamper'),
            (ManualAdjustment, change.pk, 'note', 'tamper'),
            (AdjustmentEvidence, change.evidence.get().pk, 'filename', 'tamper.pdf'),
        ):
            for operation in ('update', 'delete'):
                with self.subTest(model=model.__name__, operation=operation), self.assertRaises(IntegrityError):
                    with transaction.atomic():
                        if operation == 'update':
                            model.objects.filter(pk=pk).update(**{field: value})
                        else:
                            with connection.cursor() as cursor:
                                cursor.execute(f'DELETE FROM {model._meta.db_table} WHERE id = %s', [pk])
        change.refresh_from_db()
        self.assertEqual(change.note, 'Support ticket #123')

    def test_manual_order_adjustment_is_not_automatically_cancelled(self):
        manual = self.apply(order_id=self.order.pk)
        earn = post_entry(self.account, 'EARN', 5, 'test:earn', order=self.order)
        spend = post_entry(self.account, 'SPEND', -10, 'test:spend', order=self.order)
        self.assertEqual({entry.pk for entry in cancellation_entries(self.order)}, {earn.pk, spend.pk})
        reverse_entry(spend)
        reverse_entry(earn)
        self.assertEqual(self.balance(), manual.ledger.amount)
        self.assertEqual(LoyaltyLedger.objects.filter(reversal_of=manual.ledger).count(), 0)

    def test_admin_form_history_download_and_permissions(self):
        self.client.force_login(self.operator)
        url = reverse('admin:loyalty_account_adjust', args=[self.account.pk])
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        key = response.context['form'].initial['key']
        response = self.client.post(url, dict(key=str(key), direction='credit', amount='20', reason='goodwill',
                                             note='Support case', evidence=image_file()))
        self.assertEqual(response.status_code, 302)
        history_url = reverse('admin:loyalty_account_history', args=[self.account.pk])
        self.assertContains(self.client.get(history_url), 'Support case')
        evidence = AdjustmentEvidence.objects.get()
        download = reverse('admin:loyalty_adjustment_evidence', args=[self.account.pk, evidence.pk])
        response = self.client.get(download)
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response['Content-Disposition'].startswith('attachment'))
        self.assertEqual(response['X-Content-Type-Options'], 'nosniff')
        self.assertIn('no-store', response['Cache-Control'])
        self.operator.user_permissions.clear()
        self.assertEqual(self.client.get(download).status_code, 403)
        self.assertEqual(self.client.post(url, {}).status_code, 403)

    def test_csrf_and_get_do_not_mutate(self):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.operator)
        url = reverse('admin:loyalty_account_adjust', args=[self.account.pk])
        self.assertEqual(client.get(url).status_code, 200)
        self.assertFalse(ManualAdjustment.objects.exists())
        self.assertEqual(client.post(url, {}).status_code, 403)

    def test_admin_required_order_and_decimal_validation(self):
        self.client.force_login(self.operator)
        url = reverse('admin:loyalty_account_adjust', args=[self.account.pk])
        data = dict(key=str(uuid.uuid4()), direction='credit', amount='1.001', reason='goodwill', note='Ticket')
        response = self.client.post(url, data)
        self.assertEqual(response.status_code, 200)
        self.assertIn('amount', response.context['form'].errors)
        data.update(amount='1', reason='order_correction')
        response = self.client.post(url, data)
        self.assertIn('order', response.context['form'].errors)
        self.assertFalse(ManualAdjustment.objects.exists())


    def test_operator_note_stays_private_in_customer_history(self):
        change = self.apply(note='Private fraud investigation details')
        self.assertNotIn('Private', change.ledger.description)
        self.assertEqual(change.note, 'Private fraud investigation details')

    def test_status_edit_does_not_overwrite_concurrent_balance(self):
        from django.contrib import admin
        from django.test import RequestFactory
        from .admin import AccountAdmin
        stale = LoyaltyAccount.objects.get(pk=self.account.pk)
        self.apply()
        stale.status = 'frozen'
        request = RequestFactory().post('/')
        request.user = self.operator
        AccountAdmin(LoyaltyAccount, admin.site).save_model(request, stale, None, True)
        self.assertEqual(self.balance(), 100)
        self.assertEqual(self.account.status, 'frozen')

    def test_statistics_keep_adjustments_out_of_earned_and_spent(self):
        from .statistics import ledger_statistics
        original = self.apply(amount='200', order_id=self.order.pk)
        post_entry(self.account, 'EARN', 20, 'stats:earn', order=self.order)
        post_entry(self.account, 'SPEND', -10, 'stats:spend', order=self.order)
        self.apply(reversal_id=original.pk)
        totals = ledger_statistics(self.account)
        self.assertEqual(Decimal(totals['earned']), 20)
        self.assertEqual(Decimal(totals['spent']), 10)
        self.assertEqual(self.balance(), 10)

    def test_quote_uses_adjusted_balance_with_same_limit_and_earning(self):
        from types import SimpleNamespace
        from .models import LoyaltySettings
        from .services import quote
        self.apply(amount='100')
        LoyaltySettings.objects.update_or_create(pk=1, defaults={'redemption_limit': 50})
        item = SimpleNamespace(pk=1, product_id=1, product=SimpleNamespace(sap_id='TEST'),
            store_id=1, store=SimpleNamespace(store_code='1'), source_type='local', quantity=1)
        rows = [{'line_total': '200.00', 'pricing': {'final_price': '200.00'}}]
        with patch('loyalty.services.policy_map', return_value={(1, None): SimpleNamespace(pk=1, percent=Decimal('10'))}):
            result = quote(self.customer, [item], rows, use_cashback=True)
        self.assertEqual(Decimal(result['cashback_spent']), 50)
        self.assertEqual(Decimal(result['cashback_to_earn']), 15)
        self.assertEqual(Decimal(result['final_payable']), 150)
        self.assertEqual(self.balance(), 100)

    def test_reversal_form_requires_note_and_preserves_order(self):
        original = self.apply(order_id=self.order.pk)
        self.client.force_login(self.operator)
        url = reverse('admin:loyalty_account_reverse', args=[self.account.pk, original.pk])
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertFalse('amount' in response.context['form'].fields)
        data = dict(key=str(response.context['form'].initial['key']), note=' ')
        response = self.client.post(url, data)
        self.assertIn('note', response.context['form'].errors)
        data['note'] = 'Undo incorrect credit'
        response = self.client.post(url, data)
        self.assertEqual(response.status_code, 302)
        reversal = ManualAdjustment.objects.get(reverses=original)
        self.assertEqual(reversal.ledger.order_id, self.order.pk)
        self.assertEqual(self.balance(), 0)

    def test_total_evidence_limit(self):
        raw = b'%PDF-1.4\n' + b'0' * (4 * 1024 * 1024) + b'\n%%EOF'
        files = [SimpleUploadedFile(f'proof{i}.pdf', raw) for i in range(3)]
        with self.assertRaises(ValidationError):
            self.apply(uploads=files)
        self.assertFalse(ManualAdjustment.objects.exists())



@skipUnless(connection.vendor == 'postgresql', 'PostgreSQL row locking required')
class ConcurrentAdjustmentTests(TransactionTestCase):
    def setUp(self):
        self.customer = customer()
        self.account = LoyaltyAccount.objects.get(customer=self.customer)
        self.operator = user()
        post_entry(self.account, 'EARN', 100, 'test:opening')

    def run_pair(self, first, second):
        barrier = Barrier(2)
        def run(function):
            close_old_connections()
            try:
                barrier.wait(timeout=10)
                return function()
            finally:
                close_old_connections()
        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(run, function) for function in (first, second)]
            return [future.result(timeout=20) for future in futures]

    def apply(self, **changes):
        arguments = dict(account_id=self.account.pk, operator=User.objects.get(pk=self.operator.pk),
                         key=uuid.uuid4(), amount='10', reason='goodwill', note='Concurrency test')
        arguments.update(changes)
        return adjust_balance(**arguments)

    def test_same_key_posts_once(self):
        key = uuid.uuid4()
        values = self.run_pair(lambda: self.apply(key=key).pk, lambda: self.apply(key=key).pk)
        self.assertEqual(values[0], values[1])
        self.account.refresh_from_db()
        self.assertEqual(self.account.balance, 110)
        self.assertEqual(ManualAdjustment.objects.count(), 1)

    def test_two_debits_cannot_overdraw(self):
        def debit():
            try:
                self.apply(amount='-80')
                return 'posted'
            except ValidationError:
                return 'rejected'
        self.assertCountEqual(self.run_pair(debit, debit), ['posted', 'rejected'])
        self.account.refresh_from_db()
        self.assertEqual(self.account.balance, 20)

    def test_automatic_and_manual_posting_preserve_both(self):
        def automatic():
            return post_entry(LoyaltyAccount.objects.get(pk=self.account.pk), 'EARN', 7, 'test:auto').pk
        self.run_pair(automatic, lambda: self.apply(amount='-20').pk)
        self.account.refresh_from_db()
        self.assertEqual(self.account.balance, 87)
        entries = list(LoyaltyLedger.objects.filter(account=self.account).order_by('pk'))
        for previous, current in zip(entries, entries[1:]):
            self.assertEqual(previous.balance_after, current.balance_before)

    def test_concurrent_reversal_posts_once(self):
        original = self.apply()
        def undo():
            try:
                self.apply(reversal_id=original.pk)
                return 'posted'
            except ValidationError:
                return 'rejected'
        self.assertCountEqual(self.run_pair(undo, undo), ['posted', 'rejected'])
        self.account.refresh_from_db()
        self.assertEqual(self.account.balance, 100)
