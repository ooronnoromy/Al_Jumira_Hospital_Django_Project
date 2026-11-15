from unittest.mock import patch

from django.http import HttpResponse
from django.test import TestCase, override_settings
from django.urls import reverse

from .models import Admin, Patient, Service, TestBill, TestBillItem, TestBillReturn, TestOrder


@override_settings(ROOT_URLCONF='pulse_hms.hospital_test_urls')
class AdditionalTestBillingTests(TestCase):
    def setUp(self):
        admin = Admin.objects.create(username='additional-tests', password='unused')
        session = self.client.session
        session['user_id'], session['role'] = admin.pk, 'admin'
        session.save()
        self.patient = Patient.objects.create(name='Sultana', age=30, created_at='2026-11-15 08:00:00')
        self.services = [Service.objects.create(name=name, type='test', price=price)
                         for name, price in [('AMH', 2000), ('CBC', 600), ('RBS', 200), ('S.Creatinine', 300), ('ABO', 150)]]
        self.original = TestBill.objects.create(patient=self.patient, invoice_no='TB-261115-002',
            subtotal=3100, total_amount=3100, received_amount=3000, due_amount=100,
            sample_status='Collected', doctor_name='Doctor', referred_by='Self', created_at='2026-11-15 09:00:00')
        for service in self.services[:4]:
            TestBillItem.objects.create(test_bill=self.original, service=service, test_name=service.name,
                                       price=service.price, result_value='Saved result' if service.name == 'CBC' else '')
        self.url = reverse('test_billing')

    def add_tests(self, **overrides):
        data = {'add_to_bill': self.original.pk, 'patient_id': '999999',
                'test_ids': [self.services[4].pk], 'discount_amount': '10',
                'received_amount': '100', 'payment_method': 'Cash'}
        return self.client.post(self.url, {**data, **overrides})

    def context(self, name, **filters):
        with patch('hospital.legacy_views.render_template', return_value=HttpResponse('')) as render:
            self.assertEqual(self.client.get(reverse(name), filters).status_code, 200)
        return render.call_args.kwargs

    def test_extra_invoice_only_charges_new_tests_and_preserves_original(self):
        response = self.add_tests()
        self.assertEqual(response.status_code, 302)
        bill = TestBill.objects.get(parent_bill=self.original)
        self.assertEqual(response.url, reverse('test_bill_print', args=[bill.pk]))
        self.assertEqual(bill.patient_id, self.patient.pk)
        self.assertEqual(bill.referred_by, 'Self')
        self.assertEqual((bill.subtotal, bill.discount_amount, bill.total_amount, bill.received_amount, bill.due_amount),
                         (150, 10, 140, 100, 40))
        self.assertEqual(bill.sample_status, 'Pending')
        self.assertEqual(list(bill.testbillitem_set.values_list('test_name', flat=True)), ['ABO'])
        self.assertTrue(TestOrder.objects.filter(patient=self.patient, service=self.services[4]).exists())
        self.original.refresh_from_db()
        self.assertEqual((self.original.total_amount, self.original.received_amount, self.original.due_amount), (3100, 3000, 100))
        self.assertEqual(self.original.sample_status, 'Collected')
        self.assertEqual(self.original.testbillitem_set.get(test_name='CBC').result_value, 'Saved result')
        receipt = self.client.get(response.url)
        for text in ('ADDITIONAL TEST BILL', 'Original Bill', self.original.invoice_no, 'ABO', '140.00'):
            self.assertContains(receipt, text)
        self.assertNotContains(receipt, '<td>AMH</td>')
        details = self.client.get(reverse('test_bill_details', args=[bill.pk])).json()
        self.assertEqual(details['bill']['parent_invoice_no'], self.original.invoice_no)
        profile = self.context('patients_info')['patient_records'][0]
        transaction = next(row for row in profile['transactions'] if row['number'] == bill.invoice_no)
        self.assertIn(self.original.invoice_no, transaction['detail'])
        self.assertEqual(profile['due_total'], 140)

    def test_form_disables_existing_tests_and_prefills_patient(self):
        page = self.client.get(self.url, {'add_to_bill': self.original.pk})
        self.assertContains(page, 'Sultana')
        self.assertContains(page, 'Already ordered', count=5)  # Help text plus four tests.
        self.assertContains(page, f'name="add_to_bill" value="{self.original.pk}"')
        self.assertContains(self.client.get(reverse('test_bill_print', args=[self.original.pk])), 'Add Tests')
        self.assertContains(self.client.get(self.url, {'bill_date': '2026-11-15'}), 'Add Tests')

    def test_duplicates_and_repeated_submissions_do_not_create_another_bill(self):
        self.assertContains(self.add_tests(test_ids=[self.services[1].pk]), 'Already ordered or duplicate')
        self.assertEqual(TestBill.objects.count(), 1)
        self.add_tests()
        self.assertContains(self.add_tests(), 'Already ordered or duplicate')
        self.assertEqual(TestBill.objects.count(), 2)
        duplicate_name = Service.objects.create(name='  cBc  ', type='test', price=100)
        self.assertContains(self.add_tests(test_ids=[duplicate_name.pk]), 'Already ordered or duplicate')
        self.assertEqual(TestBill.objects.count(), 2)

    def test_invalid_amounts_and_tests_create_nothing(self):
        for overrides in ({'received_amount': 'nan'}, {'received_amount': '-1'},
                          {'discount_amount': '151'}, {'test_ids': ['999999']}, {'test_ids': []}):
            with self.subTest(overrides=overrides):
                self.assertEqual(self.add_tests(**overrides).status_code, 200)
                self.assertEqual(TestBill.objects.count(), 1)

    def test_returned_bills_cannot_receive_tests(self):
        TestBillReturn.objects.create(test_bill=self.original, return_no='TR-ORIGINAL',
            patient_id=self.patient.pk, patient_name=self.patient.name,
            invoice_no=self.original.invoice_no, return_date='2026-11-15', created_at='2026-11-15 10:00:00')
        self.assertEqual(self.add_tests().status_code, 302)
        self.assertEqual(TestBill.objects.count(), 1)

    def test_pathology_combines_linked_invoices_across_dates_and_keeps_results(self):
        self.add_tests()
        bill = TestBill.objects.get(parent_bill=self.original)
        TestBill.objects.filter(pk=bill.pk).update(created_at='2026-11-16 09:00:00')
        data = self.context('pathology_dashboard', date='2026-11-16')
        self.assertEqual(len(data['patient_cases']), 1)
        case = data['patient_cases'][0]
        self.assertEqual(case['test_count'], 5)
        self.assertEqual(case['completed_count'], 1)
        self.assertEqual(case['due_amount'], 140)
        self.assertEqual(len(data['pathology_orders']), 5)
        abo = next(order for order in data['pathology_orders'] if order['test_name'] == 'ABO')
        self.assertEqual(abo['invoice_no'], bill.invoice_no)
        self.assertEqual(abo['group_invoice'], self.original.invoice_no)
        self.assertTrue(abo['is_additional'])
        self.assertEqual(abo['sample_status'], 'Pending')
        page = self.client.get(reverse('pathology_dashboard'), {'date': '2026-11-16'})
        for text in ('Newly added', 'Sample required', 'Confirm existing sample suitable'):
            self.assertContains(page, text)
        # Daily money stats continue to reflect the additional invoice's own day.
        self.assertEqual(data['total_revenue'], 140)
        reports = self.context('patient_reports', date='2026-11-16')
        self.assertEqual(len(reports['pathology_cases']), 1)
        self.assertEqual(len(reports['pathology_orders']), 5)

    def test_separate_unlinked_bill_for_patient_remains_separate(self):
        self.add_tests()
        other_visit = TestBill.objects.create(patient=self.patient, invoice_no='OTHER-VISIT', created_at='2026-11-15 12:00:00')
        TestBillItem.objects.create(test_bill=other_visit, test_name='Repeat CBC', price=600)
        data = self.context('pathology_dashboard', date='2026-11-15')
        self.assertEqual(len(data['patient_cases']), 2)

    def test_sample_reuse_is_explicit_and_does_not_change_original(self):
        self.add_tests()
        bill = TestBill.objects.get(parent_bill=self.original)
        url = reverse('update_pathology_status', args=[bill.pk])
        self.client.post(url, {'sample_status': 'Collected', 'sample_action': 'reuse'})
        bill.refresh_from_db()
        self.assertEqual(bill.sample_status, 'Collected')
        self.assertIn('Existing sample confirmed suitable', bill.remarks)
        self.original.refresh_from_db()
        self.assertEqual(self.original.sample_status, 'Collected')
        previous_note = bill.remarks
        self.client.post(url, {'sample_status': 'Collected', 'sample_action': 'reuse'})
        bill.refresh_from_db()
        self.assertEqual(bill.remarks, previous_note)

    def test_add_from_child_links_to_original_and_cash_change_is_preserved(self):
        self.add_tests()
        child = TestBill.objects.get(parent_bill=self.original)
        extra = Service.objects.create(name='TSH', type='test', price=200)
        self.add_tests(add_to_bill=child.pk, test_ids=[extra.pk], discount_amount='0', received_amount='500')
        newest = TestBill.objects.latest('pk')
        self.assertEqual(newest.parent_bill_id, self.original.pk)
        self.assertEqual((newest.received_amount, newest.change_amount, newest.due_amount), (200, 300, 0))

    def test_logged_out_cannot_create_additional_bill(self):
        self.client.logout()
        self.assertEqual(self.add_tests().status_code, 302)
        self.assertEqual(TestBill.objects.count(), 1)

    def test_return_of_additional_bill_only_removes_its_tests(self):
        self.add_tests()
        bill = TestBill.objects.get(parent_bill=self.original)
        response = self.client.post(reverse('test_return'), {'test_bill_id': bill.pk, 'refund_amount': '100'})
        self.assertEqual(response.status_code, 302)
        data = self.context('pathology_dashboard', date='2026-11-15')
        self.assertEqual(len(data['patient_cases']), 1)
        self.assertEqual(data['patient_cases'][0]['test_count'], 4)
        self.assertFalse(any(order['test_name'] == 'ABO' for order in data['pathology_orders']))
        self.original.refresh_from_db()
        self.assertEqual(self.original.total_amount, 3100)
        self.assertEqual(self.original.testbillitem_set.get(test_name='CBC').result_value, 'Saved result')
        self.assertEqual(self.add_tests().status_code, 302)
        self.assertEqual(self.original.additional_bills.count(), 2)

    def test_due_collection_only_settles_additional_invoice(self):
        self.add_tests()
        bill = TestBill.objects.get(parent_bill=self.original)
        response = self.client.post(reverse('collect_test_due', args=[bill.pk]), {
            'collection_amount': '40', 'payment_method': 'Cash',
        })
        self.assertEqual(response.status_code, 302)
        bill.refresh_from_db()
        self.original.refresh_from_db()
        self.assertEqual(bill.due_amount, 0)
        self.assertEqual(self.original.due_amount, 100)

    def test_popup_loads_fragment_and_saves_without_redirect(self):
        page = self.client.get(self.url, {'add_to_bill': self.original.pk, 'popup': '1'})
        self.assertContains(page, 'id="additionalTestsForm"')
        self.assertNotContains(page, '<!DOCTYPE html>')
        self.assertNotContains(page, 'workspace_start')
        response = self.add_tests(popup='1')
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertTrue(data['success'])
        bill = TestBill.objects.get(parent_bill=self.original)
        self.assertEqual(data['print_url'], reverse('test_bill_print', args=[bill.pk]))
        self.assertEqual(data['invoice_no'], bill.invoice_no)

    def test_popup_validation_and_returned_bill_errors_are_json(self):
        response = self.add_tests(popup='1', test_ids=[self.services[1].pk])
        self.assertEqual(response.status_code, 400)
        self.assertIn('Already ordered', response.json()['error'])
        self.assertEqual(TestBill.objects.count(), 1)
        TestBill.objects.filter(pk=self.original.pk).update(sample_status='Returned')
        response = self.add_tests(popup='1')
        self.assertEqual(response.status_code, 409)
        self.assertFalse(response.json()['success'])
