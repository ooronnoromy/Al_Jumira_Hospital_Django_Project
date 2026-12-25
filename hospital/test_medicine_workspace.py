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
        self.assertContains(response, 'id="paymentDialog"')
        from html import unescape
        self.assertIn('"due_amount": "0.20"', unescape(response.content.decode()))
        self.assertRegex(response.content.decode(), r'id="editPaymentSupplier"\s+readonly')

    def test_sales_list_and_print_open_on_a_day_with_a_return(self):
        sale, item = self.create_returnable_sale()
        self.client.post(reverse('medicine_return'), {
            'sale_id': sale.pk, 'sale_item_id': [str(item.pk)], 'return_qty_' + str(item.pk): '1', 'reason': 'Wrong strength'})
        self.assertEqual(MedicineReturn.objects.count(), 1)
        for endpoint in ('medicine_sales_list', 'medicine_sales_list_print'):
            with self.subTest(endpoint=endpoint):
                response = self.client.get(reverse(endpoint))
                self.assertEqual(response.status_code, 200)
                self.assertContains(response, 'Wrong strength')
        self.assertContains(self.client.get(reverse('medicine_sales_list')), 'Test medicine × 1 strip')

    def test_dashboard_figures_exclude_change_and_refunds(self):
        from .medicine_workspace import today_sales_summary
        day = '2026-11-06'
        sale = MedicineSale.objects.create(invoice_no='A1', customer_name='A', grand_total=338, received_amount=500,
                                           change_amount=162, sale_date=day, created_at=day)
        MedicineSale.objects.create(invoice_no='A2', customer_name='B', grand_total=100, received_amount=40,
                                    due_amount=60, sale_date=day, created_at=day)
        MedicineSale.objects.create(invoice_no='A3', customer_name='C', grand_total=999, received_amount=999,
                                    sale_date='2026-11-05', created_at='2026-11-05')
        MedicineReturn.objects.create(return_no='R1', sale=sale, invoice_no='A1', customer_name='A',
                                      refund_amount=38, return_date=day, created_at=day)
        summary = today_sales_summary(day)
        self.assertEqual([summary[key] for key in ('count', 'net_sales', 'received', 'due')], [2, 400, 340, 60])

    def test_dashboard_figures_follow_page_permissions(self):
        user = User.objects.create(username='counter-staff', password='unused')
        UserPermission.objects.create(user=user, page_key='medicine_sales')
        self.sign_in(user, 'user')
        response = self.client.get(reverse('medicine_dashboard'))
        self.assertNotContains(response, 'Net sales')
        self.assertNotContains(response, 'Low stock')
        UserPermission.objects.create(user=user, page_key='medicine_stock_dashboard')
        response = self.client.get(reverse('medicine_dashboard'))
        self.assertNotContains(response, 'Net sales')
        self.assertContains(response, 'Low stock')

    def test_stock_search_level_filter_and_paging(self):
        self.create_purchase()
        MedicineTransaction.objects.bulk_create([MedicineTransaction(
            medicine_name=f'Bulk {number:03d}', batch_no='X', unit_type='strip', transaction_type='in', quantity=100,
            price=5, transaction_date='2026-11-06', created_at='2026-11-06 12:00:00') for number in range(60)])
        url = reverse('medicine_stock_dashboard')
        self.assertContains(self.client.get(url), 'Page 1 of 2')
        self.assertContains(self.client.get(url, {'page': '2'}), 'Test medicine</strong>')
        low = self.client.get(url, {'status': 'low'})
        self.assertContains(low, 'Test medicine</strong>')
        self.assertNotContains(low, 'Bulk 001</strong>')
        found = self.client.get(url, {'q': 'bulk 05'})
        self.assertContains(found, 'Bulk 055</strong>')
        self.assertNotContains(found, 'Test medicine</strong>')

    def test_monthly_net_collection_excludes_change_and_refunds(self):
        self.sign_in(Admin.objects.create(username='report-admin', password='unused'), 'admin')
        day = '2026-11-06'
        sale = MedicineSale.objects.create(invoice_no='M1', customer_name='A', grand_total=338, received_amount=500,
                                           change_amount=162, sale_date=day, created_at=day)
        MedicineSale.objects.create(invoice_no='M2', customer_name='B', grand_total=100, received_amount=40,
                                    due_amount=60, sale_date=day, created_at=day)
        MedicineReturn.objects.create(return_no='MR1', sale=sale, invoice_no='M1', customer_name='A',
                                      refund_amount=38, return_date=day, created_at=day)
        response = self.client.get(reverse('medicine_monthly_report'), {'month': '2026-11'})
        # 338 + 40 - 38 in both the summary card and the daily table.
        self.assertContains(response, 'Tk 340.00', count=2)
        self.assertNotContains(response, 'Tk 502.00')

    def supplier_ledger(self):
        """Purchase 100 on 1 Nov, 50 on 5 Nov; paid 100 + 10 discount on 6 Nov: 40 due."""
        self.sign_in(Admin.objects.create(username='statement-admin', password='unused'), 'admin')
        for day, amount, batch in (('2026-11-01', '100', 'B1'), ('2026-11-05', '50', 'B2')):
            self.client.post(reverse('medicine_stock_dashboard'), dict(
                medicine_name='Test medicine', supplier='=Test supplier', batch_no=batch, box_quantity='2', strip_quantity='0',
                strips_per_box='3', strip_price='20', box_price='55', purchase_amount=amount, transaction_date=day))
        self.client.post(reverse('medicine_payments'), dict(
            supplier='=Test supplier', amount='100', discount_amount='10', payment_date='2026-11-06', note='bKash 77'))
        return MedicinePurchase.objects.first().supplier

    def test_supplier_account_shows_oldest_unpaid_purchase(self):
        from .medicine_suppliers import supplier_accounts
        self.supplier_ledger()
        account = supplier_accounts('2026-11-15')[0]
        self.assertEqual((account['due_amount'], account['unpaid_since'], account['unpaid_days'], account['settled_percent']),
                         (40, '2026-11-05', 10, 73))

    def test_supplier_statement_running_and_opening_balance(self):
        supplier = self.supplier_ledger()
        url = reverse('medicine_supplier_statement', args=[supplier.pk])
        page = self.client.get(url)
        for text in ('Tk 150.00', 'Tk 40.00', 'bKash 77'):
            self.assertContains(page, text)
        rows = self.client.get(url, {'from': '2026-11-05', 'export': 'csv'}).content.decode('utf-8-sig').splitlines()
        self.assertEqual(rows[1], ',Opening balance,,,,,100.00')
        self.assertEqual([row.rsplit(',', 1)[1] for row in rows[2:]], ['150.00', '40.00'])
        self.assertRedirects(self.client.get(reverse('medicine_supplier_statement', args=[9999])),
                             reverse('medicine_payments') + '?message=Supplier+not+found.', fetch_redirect_response=False)

    def test_payment_history_filters_and_exports(self):
        self.supplier_ledger()
        url = reverse('medicine_payments')
        self.assertContains(self.client.get(url, {'q': 'bkash'}), 'Payments (1)')
        self.assertContains(self.client.get(url, {'from': '2026-11-02', 'to': '2026-11-05'}), 'Payments (0)')
        self.assertContains(self.client.get(url, {'from': '2026-11-02', 'to': '2026-11-05'}), 'Purchases (1)')
        self.assertEqual(self.client.get(url, {'from': 'bad', 'pay': 'bad', 'payment_page': 'bad'}).status_code, 200)
        for name, expected in (('suppliers', '40.00'), ('payments', 'bKash 77'), ('purchases', 'Test medicine')):
            response = self.client.get(url, {'export': name})
            self.assertEqual(response['Content-Type'], 'text/csv; charset=utf-8')
            self.assertContains(response, expected)
            self.assertContains(response, "'=Test supplier")

    def test_supplier_statement_needs_payments_access(self):
        supplier = self.supplier_ledger()
        user = User.objects.create(username='sales-only', password='unused')
        UserPermission.objects.create(user=user, page_key='medicine_sales')
        self.sign_in(user, 'user')
        self.assertEqual(self.client.get(reverse('medicine_supplier_statement', args=[supplier.pk])).status_code, 302)
