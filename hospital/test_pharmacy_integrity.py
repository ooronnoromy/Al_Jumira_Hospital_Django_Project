from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest import skipUnless
from unittest.mock import patch

from django.db import IntegrityError, connection, connections
from django.test import Client, TestCase, TransactionTestCase, override_settings
from django.urls import reverse

from hospital.compat import db
from hospital.models import (Admin, MedicineSale, MedicineSaleItem, MedicineTransaction,
                             MedicineReturn, MedicineReturnItem)


@override_settings(ROOT_URLCONF='pulse_hms.hospital_test_urls')
class PharmacyIntegrityTests(TestCase):
    def setUp(self):
        admin = Admin.objects.create(username='pharmacy-audit', password='unused')
        session = self.client.session
        session['user_id'], session['role'] = admin.pk, 'admin'
        session.save()
        MedicineTransaction.objects.create(
            medicine_name='Paracetamol', batch_no='A', unit_type='strip',
            transaction_type='in', quantity=10, price=20,
            transaction_date='2026-11-02', created_at='2026-11-02 10:00:00')
        self.item = dict(product='Paracetamol', batch='A', unit='strip', quantity=2, price=20)

    def sell(self, **payload):
        return self.client.post(reverse('save_medicine_sale'),
                                {'items': [self.item], **payload}, content_type='application/json')

    def assert_no_sale(self):
        self.assertFalse(MedicineSale.objects.exists())
        self.assertFalse(MedicineSaleItem.objects.exists())
        self.assertEqual(MedicineTransaction.objects.count(), 1)

    def test_repeated_product_lines_cannot_exceed_combined_stock(self):
        response = self.sell(items=[{**self.item, 'quantity': 6}] * 2)
        self.assertEqual(response.status_code, 400)
        self.assert_no_sale()

    def test_malformed_json_shapes_are_rejected(self):
        for payload in ([], ['invalid'], {'items': 'invalid'}, {'items': [None]}):
            with self.subTest(payload=payload):
                response = self.client.post(reverse('save_medicine_sale'), payload,
                                            content_type='application/json')
                self.assertEqual(response.status_code, 400)
        self.assert_no_sale()

    def test_nonfinite_and_fractional_values_are_rejected(self):
        for field, value in (('price', 'nan'), ('price', 'inf'), ('discount', 'inf'),
                             ('quantity', 1.5), ('quantity', True), ('quantity', 'Infinity')):
            with self.subTest(field=field, value=value):
                self.assertEqual(self.sell(items=[{**self.item, field: value}]).status_code, 400)
        for field in ('discountValue', 'taxValue', 'deliveryCost', 'receivedAmount'):
            with self.subTest(field=field):
                self.assertEqual(self.sell(**{field: 'inf'}).status_code, 400)
        self.assert_no_sale()

    def test_failed_item_write_rolls_back_sale_and_stock(self):
        original = db.execute

        def fail_item(sql, params=()):
            if 'INSERT INTO medicine_sale_items' in sql:
                raise IntegrityError('simulated item failure')
            return original(sql, params)

        with patch.object(db, 'execute', side_effect=fail_item):
            self.assertEqual(self.sell().status_code, 500)
        self.assert_no_sale()

    def test_invoice_generation_handles_gaps_after_deleted_sales(self):
        first = self.sell().json()['sale']['id']
        self.assertEqual(self.sell().status_code, 200)
        # Reproduce a removed earlier sale without retaining its dependent rows.
        MedicineSaleItem.objects.filter(sale_id=first).delete()
        MedicineSale.objects.filter(pk=first).delete()
        response = self.sell()
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()['sale']['invoice_no'].endswith('-003'))

    def test_successful_sale_records_matching_stock_and_totals(self):
        response = self.sell(receivedAmount=50)
        self.assertEqual(response.status_code, 200)
        sale = MedicineSale.objects.get()
        self.assertEqual((sale.grand_total, sale.due_amount, sale.change_amount), (40, 0, 10))
        self.assertEqual(MedicineSaleItem.objects.get().quantity, 2)
        self.assertEqual(MedicineTransaction.objects.get(transaction_type='out').quantity, 2)

    def test_duplicate_return_item_ids_do_not_duplicate_refund_or_stock(self):
        self.sell(receivedAmount=40)
        item = MedicineSaleItem.objects.get()
        response = self.client.post(reverse('medicine_return'), {
            'sale_id': item.sale_id, 'sale_item_id': [item.pk, item.pk],
            f'return_qty_{item.pk}': 2})
        self.assertEqual(response.status_code, 302)
        self.assertEqual(MedicineReturn.objects.get().refund_amount, 40)
        self.assertEqual(MedicineReturnItem.objects.get().quantity, 2)
        self.assertEqual(MedicineTransaction.objects.filter(transaction_type='in').count(), 2)

    def test_failed_return_item_write_rolls_back_refund_and_stock(self):
        self.sell(receivedAmount=40)
        item = MedicineSaleItem.objects.get()
        original = db.execute

        def fail_item(sql, params=()):
            if 'INSERT INTO medicine_return_items' in sql:
                raise IntegrityError('simulated return item failure')
            return original(sql, params)

        with patch.object(db, 'execute', side_effect=fail_item):
            response = self.client.post(reverse('medicine_return'), {
                'sale_id': item.sale_id, 'sale_item_id': [item.pk], f'return_qty_{item.pk}': 2})
        self.assertEqual(response.status_code, 302)
        self.assertFalse(MedicineReturn.objects.exists())
        self.assertFalse(MedicineReturnItem.objects.exists())
        self.assertEqual(MedicineTransaction.objects.count(), 2)

    def test_return_refund_respects_invoice_discount_and_actual_payment(self):
        for received, expected in ((0, 0), (10, 10), (100, 30)):
            with self.subTest(received=received):
                sale_id = self.sell(discountValue=10, receivedAmount=received).json()['sale']['id']
                item = MedicineSaleItem.objects.get(sale_id=sale_id)
                page = self.client.get(reverse('medicine_return'), {'invoice': item.sale.invoice_no})
                self.assertContains(page, f'data-refundable-balance="{float(expected):.2f}"')
                self.assertContains(page, 'data-refund="15.00000000"')
                self.client.post(reverse('medicine_return'), {'sale_id': sale_id,
                    'sale_item_id': [item.pk], f'return_qty_{item.pk}': 2})
                self.assertEqual(MedicineReturn.objects.get(sale_id=sale_id).refund_amount, expected)


@skipUnless(connection.vendor == 'postgresql', 'Requires PostgreSQL table locking')
@override_settings(ROOT_URLCONF='pulse_hms.hospital_test_urls')
class PharmacyConcurrencyTests(TransactionTestCase):
    def test_two_cashiers_cannot_sell_the_same_remaining_stock(self):
        admin = Admin.objects.create(username='concurrent-cashier', password='unused')
        MedicineTransaction.objects.create(medicine_name='Paracetamol', batch_no='A', unit_type='strip',
            transaction_type='in', quantity=10, price=20, transaction_date='2026-11-02',
            created_at='2026-11-02 10:00:00')
        clients = [Client(), Client()]
        for client in clients:
            session = client.session
            session['user_id'], session['role'] = admin.pk, 'admin'
            session.save()
        barrier = Barrier(2)

        def sell(client):
            try:
                barrier.wait(timeout=10)
                return client.post(reverse('save_medicine_sale'), {'items': [dict(
                    product='Paracetamol', batch='A', unit='strip', quantity=6, price=20)]},
                    content_type='application/json').status_code
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as workers:
            results = list(workers.map(sell, clients))
        self.assertEqual(sorted(results), [200, 400])
        self.assertEqual(MedicineSale.objects.count(), 1)
        self.assertEqual(MedicineTransaction.objects.get(transaction_type='out').quantity, 6)
