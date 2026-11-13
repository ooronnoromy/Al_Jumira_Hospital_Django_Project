from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.db.models import Sum

from .models import Admin, User, UserPermission, MedicinePurchase, MedicineSupplierPayment, MedicineTransaction, MedicineSale, MedicineSaleItem, MedicineReturn
from django.contrib.staticfiles import finders
from .navigation import MEDICINE_ITEMS


@override_settings(ROOT_URLCONF='pulse_hms.hospital_test_urls')
class MedicineWorkspaceTests(TestCase):
    def sign_in(self, account, role):
        session = self.client.session
        session['user_id'] = account.pk
        session['role'] = role
        session.save()

    def test_dashboard_and_all_six_destinations_render_for_admin(self):
        self.sign_in(Admin.objects.create(username='medicine-admin', password='unused'), 'admin')
        response = self.client.get(reverse('medicine_dashboard'))
        self.assertEqual(response.status_code, 200)
        for key, endpoint, label, icon, description in MEDICINE_ITEMS:
            with self.subTest(endpoint=endpoint):
                self.assertContains(response, 'href="' + reverse(endpoint) + '"')
                page = self.client.get(reverse(endpoint))
                self.assertEqual(page.status_code, 200)
                if endpoint == 'medicine_sales':
                    self.assertContains(page, 'class="sales-topbar"')
                    self.assertContains(page, 'medicine-sales-reference.css')
                else:
                    self.assertContains(page, 'class="ws-sidebar"')
                    self.assertContains(page, 'medicine-workspace.css')
        dashboard = self.client.get(reverse('dashboard'))
        self.assertContains(dashboard, 'href="' + reverse('medicine_dashboard') + '"')

    def test_staff_only_sees_assigned_medicine_pages(self):
        user = User.objects.create(username='pharmacy-staff', password='unused')
        UserPermission.objects.create(user=user, page_key='medicine_sales')
        self.sign_in(user, 'user')
        response = self.client.get(reverse('medicine_dashboard'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'href="' + reverse('medicine_sales') + '"')
        self.assertNotContains(response, 'href="' + reverse('medicine_payments') + '"')
        self.assertNotContains(response, 'href="' + reverse('medicine_stock_dashboard') + '"')
        self.assertEqual(self.client.get(reverse('medicine_payments')).status_code, 302)

    def test_landing_requires_login(self):
        response = self.client.get(reverse('medicine_dashboard'))
        self.assertRedirects(response, reverse('login'), fetch_redirect_response=False)

    def test_embedded_dashboard_provides_medicine_navigation(self):
        self.sign_in(Admin.objects.create(username='embedded-admin', password='unused'), 'admin')
        response = self.client.get(reverse('medicine_dashboard'), {'_workspace': 'content'})
        self.assertContains(response, 'data-workspace-navigation')
        self.assertContains(response, 'data-workspace-group="medicine"')
        self.assertNotContains(response, '<aside class="ws-sidebar"')

    def create_purchase(self):
        self.sign_in(Admin.objects.create(username='ledger-admin', password='unused'), 'admin')
        data = dict(medicine_name='Test medicine', supplier='Test supplier', batch_no='B1',
                    box_quantity='2', strip_quantity='1', strips_per_box='3', strip_price='20.00',
                    box_price='55.00', purchase_amount='100.00', transaction_date='2026-11-06')
        response = self.client.post(reverse('medicine_stock_dashboard'), data)
        self.assertEqual(response.status_code, 302)
        purchase = MedicinePurchase.objects.get()
        self.assertEqual(purchase.stock_entry.quantity, 7)
        self.assertEqual(self.client.get(reverse('medicine_stock_dashboard')).status_code, 200)
        self.assertEqual(self.client.get(reverse('medicine_stock_movements', args=['stock-in'])).status_code, 200)
        return purchase, data

    def test_partial_payment_discount_and_overpayment_rejection(self):
        self.create_purchase()
        payload = dict(supplier='TEST SUPPLIER', amount='40', discount_amount='10', payment_date='2026-11-06')
        self.client.post(reverse('medicine_payments'), payload)
        self.assertEqual(MedicineSupplierPayment.objects.count(), 1)
        response = self.client.get(reverse('medicine_payments'))
        self.assertEqual(response.status_code, 200)
        from .medicine_suppliers import balance
        self.assertEqual(balance(MedicinePurchase.objects.get().supplier), 50)
        self.assertContains(response, 'name="csrfmiddlewaretoken"')
        payload['amount'] = '51'
        payload['discount_amount'] = '0'
        response = self.client.post(reverse('medicine_payments'), payload, follow=True)
        self.assertContains(response, 'exceeds the supplier outstanding balance')
        self.assertEqual(MedicineSupplierPayment.objects.count(), 1)

    def test_payment_edit_and_invalid_amounts(self):
        self.create_purchase()
        payload = dict(supplier='Test supplier', amount='30', discount_amount='0', payment_date='2026-11-06')
        self.client.post(reverse('medicine_payments'), payload)
        payment = MedicineSupplierPayment.objects.get()
        payload['amount'] = '70'
        self.client.post(reverse('edit_supplier_payment', args=[payment.pk]), payload)
        payment.refresh_from_db()
        self.assertEqual(payment.amount, 70)
        for invalid in ('NaN', '-1', '0.001', 'Infinity'):
            payload['amount'] = invalid
            self.client.post(reverse('medicine_payments'), payload)
        self.assertEqual(MedicineSupplierPayment.objects.count(), 1)
        self.assertEqual(self.client.get(reverse('edit_supplier_payment', args=[payment.pk])).status_code, 405)

    def test_purchase_edits_keep_stock_and_payments_consistent(self):
        purchase, data = self.create_purchase()
        entry = purchase.stock_entry
        MedicineTransaction.objects.create(medicine_name=entry.medicine_name, batch_no=entry.batch_no,
            unit_type='strip', transaction_type='out', quantity=5, price=20,
            transaction_date='2026-11-06', created_at='2026-11-06 12:00:00')
        data.update(box_quantity='1', strip_quantity='0')
        response = self.client.post(reverse('edit_medicine_purchase', args=[entry.pk]), data, follow=True)
        self.assertContains(response, 'below stock already sold')
        entry.refresh_from_db()
        self.assertEqual(entry.quantity, 7)
        self.client.post(reverse('medicine_payments'), dict(supplier='Test supplier', amount='80',
            discount_amount='0', payment_date='2026-11-06'))
        data.update(box_quantity='2', strip_quantity='1', purchase_amount='70')
        response = self.client.post(reverse('edit_medicine_purchase', args=[entry.pk]), data, follow=True)
        self.assertContains(response, 'lower than payments')
        purchase.refresh_from_db()
        self.assertEqual(purchase.purchase_amount, 100)
        self.client.post(reverse('delete_medicine_transaction', args=[entry.pk]))
        self.assertTrue(MedicineTransaction.objects.filter(pk=entry.pk).exists())

    def test_sales_page_renders_populated_strip_and_box_stock(self):
        self.create_purchase()
        MedicineTransaction.objects.create(medicine_name='Legacy box medicine', batch_no='B2',
            unit_type='box', transaction_type='in', quantity=4, price=90,
            transaction_date='2026-11-06', created_at='2026-11-06 12:00:00')
        response = self.client.get(reverse('medicine_sales'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'data-strips-per-box="3"')
        self.assertContains(response, 'data-box-price="55.00"')
        self.assertRegex(response.content.decode(), r'data-can-sell-strip="0"\s+data-can-sell-box="1"')
        self.assertContains(response, 'id="salesCsrfToken"')

    def test_mixed_box_and_strip_sale_and_box_return_use_strip_stock(self):
        purchase, _ = self.create_purchase()
        response = self.client.post(reverse('save_medicine_sale'), {
            'items': [
                dict(product='Test medicine', batch='B1', unit='box', stockUnit='strip', quantity=1, price=55, discount=6),
                dict(product='Test medicine', batch='B1', unit='strip', stockUnit='strip', quantity=2, price=20, discount=4),
            ], 'receivedAmount': 100,
        }, content_type='application/json')
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(response.json()['sale']['grand_total'], 85)
        self.assertEqual(response.json()['sale']['change_amount'], 15)
        self.assertEqual(MedicineTransaction.objects.filter(transaction_type='out').aggregate(total=Sum('quantity'))['total'], 5)
        box_item = MedicineSaleItem.objects.get(unit_type='box')
        self.assertEqual(box_item.stock_units_per_item, 3)
        # Subsequent changes in packaging must not change an old invoice's return.
        purchase.strips_per_box = 4
        purchase.save()
        response = self.client.post(reverse('medicine_return'), {
            'sale_id': box_item.sale_id, 'sale_item_id': [str(box_item.pk)],
            'return_qty_' + str(box_item.pk): '1',
        })
        self.assertEqual(response.status_code, 302)
        returned = MedicineTransaction.objects.filter(transaction_type='in').exclude(pk=purchase.stock_entry_id).get()
        self.assertEqual((returned.unit_type, returned.quantity), ('strip', 3))
        response = self.client.get(reverse('medicine_sales'))
        self.assertContains(response, 'data-strip-price="20.00"')
        self.assertEqual(self.client.get(reverse('medicine_sales_print', args=[box_item.sale_id])).status_code, 200)

    def test_mixed_units_cannot_oversell_shared_stock(self):
        self.create_purchase()
        response = self.client.post(reverse('save_medicine_sale'), {
            'items': [
                dict(product='Test medicine', batch='B1', unit='box', stockUnit='strip', quantity=2, price=55),
                dict(product='Test medicine', batch='B1', unit='strip', stockUnit='strip', quantity=2, price=20),
            ],
        }, content_type='application/json')
        self.assertEqual(response.status_code, 400)
        self.assertEqual(MedicineSale.objects.count(), 0)
        self.assertEqual(MedicineTransaction.objects.filter(transaction_type='out').count(), 0)

    def test_sale_can_be_saved_with_csrf_protection_enabled(self):
        import re
        self.create_purchase()
        client = Client(enforce_csrf_checks=True)
        client.cookies = self.client.cookies.copy()
        page = client.get(reverse('medicine_sales'))
        token = re.search(r'name="csrfmiddlewaretoken" value="([^"]+)"', page.content.decode()).group(1)
        payload = {'items': [dict(product='Test medicine', batch='B1', unit='strip', quantity=1, price=20)]}
        rejected = client.post(reverse('save_medicine_sale'), payload, content_type='application/json')
        self.assertNotEqual(rejected.status_code, 200)
        accepted = client.post(reverse('save_medicine_sale'), payload, content_type='application/json', HTTP_X_CSRFTOKEN=token)
        self.assertEqual(accepted.status_code, 200, accepted.content)

    def create_returnable_sale(self):
        self.create_purchase()
        response = self.client.post(reverse('save_medicine_sale'), {
            'customerName': 'Lookup Customer', 'customerPhone': '01712345678',
            'items': [dict(product='Test medicine', batch='B1', unit='strip', quantity=2, price=20)],
            'receivedAmount': 10,
        }, content_type='application/json')
        self.assertEqual(response.status_code, 200)
        return MedicineSale.objects.get(), MedicineSaleItem.objects.get()

    def test_return_lookup_by_name_phone_and_partial_invoice(self):
        sale, item = self.create_returnable_sale()
        for query in ('lookup customer', '01712345678', sale.invoice_no, sale.invoice_no.lower()[:-1], str(sale.pk)):
            with self.subTest(query=query):
                response = self.client.get(reverse('medicine_return'), {'invoice': query})
                self.assertEqual(response.status_code, 200)
                self.assertContains(response, 'name="return_qty_' + str(item.pk) + '"')
                self.assertContains(response, 'data-refundable-balance="10.00"')
                self.assertContains(response, 'max="2"')

    def test_returns_cannot_refund_more_than_paid_or_restore_extra_stock(self):
        sale, item = self.create_returnable_sale()
        payload = {'sale_id': sale.pk, 'sale_item_id': [str(item.pk)], 'return_qty_' + str(item.pk): '1'}
        self.client.post(reverse('medicine_return'), payload)
        self.assertEqual(MedicineReturn.objects.get().refund_amount, 10)
        self.client.post(reverse('medicine_return'), payload)
        self.assertEqual(MedicineReturn.objects.aggregate(total=Sum('refund_amount'))['total'], 10)
        self.assertEqual(MedicineReturn.objects.count(), 2)
        response = self.client.post(reverse('medicine_return'), payload, follow=True)
        self.assertContains(response, 'Only 0 strip(s) can be returned')
        self.assertEqual(MedicineReturn.objects.count(), 2)

    def test_invalid_return_quantities_do_not_partially_save(self):
        sale, item = self.create_returnable_sale()
        for quantity in ('-1', '1.5', 'three'):
            payload = {'sale_id': sale.pk, 'sale_item_id': [str(item.pk)], 'return_qty_' + str(item.pk): quantity}
            response = self.client.post(reverse('medicine_return'), payload, follow=True)
            self.assertContains(response, 'Return quantities must be whole numbers')
        self.assertEqual(MedicineReturn.objects.count(), 0)

    def test_payment_styles_dialogs_and_decimal_balances(self):
        from decimal import Decimal
        purchase, _ = self.create_purchase()
        purchase.purchase_amount = Decimal('0.30')
        purchase.save()
        self.client.post(reverse('medicine_payments'), dict(supplier='Test supplier', amount='0.10',
            discount_amount='0', payment_date='2026-11-06'))
        response = self.client.get(reverse('medicine_payments'))
        self.assertEqual(response.status_code, 200)
        self.assertIsNotNone(finders.find('css/medicine_payments.css'))
        self.assertContains(response, '<dialog class="payment-modal"')
        from html import unescape
        self.assertIn('"due_amount": "0.20"', unescape(response.content.decode()))
        self.assertRegex(response.content.decode(), r'id="editPaymentSupplier"\s+readonly')
