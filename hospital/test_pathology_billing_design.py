import re
from html.parser import HTMLParser
from unittest.mock import patch

from django.test import TestCase, override_settings
from django.urls import reverse

from hospital.models import Admin, Patient, Service, TestBill, TestBillItem


@override_settings(ROOT_URLCONF='pulse_hms.hospital_test_urls')
class PathologyBillingDesignTests(TestCase):
    def setUp(self):
        admin = Admin.objects.create(username='pathology-design', password='unused')
        session = self.client.session
        session['user_id'], session['role'] = admin.pk, 'admin'
        session.save()
        self.patient = Patient.objects.create(
            name='Example Patient', age=30, gender='Female', phone='01000000000',
            daily_patient_id=1, created_at='2026-10-30 10:00:00',
        )
        self.tests = [Service.objects.create(name=name, type='test', price=price)
                      for name, price in [('ABO', 100), ('CBC', 600), ('RBS', 200)]]

    @patch('hospital.legacy_views.current_calendar_date_text', return_value='2026-10-30')
    def test_reference_layout_keeps_patient_and_billing_controls(self, _date):
        response = self.client.get(reverse('test_billing'))
        self.assertEqual(response.status_code, 200)
        for text in ('Pathology Test Billing', 'css/test-billing-reference.css',
                     'SELECTED TESTS', 'BILLING SUMMARY', 'Print Report',
                     'data-workspace-layout="full-width"', 'Day Wise Pathology Bills'):
            self.assertContains(response, text)

        class IdParser(HTMLParser):
            def __init__(self):
                super().__init__()
                self.ids = []

            def handle_starttag(self, tag, attrs):
                self.ids.extend(value for name, value in attrs if name == 'id')

        html = response.content.decode()
        parser = IdParser()
        parser.feed(html)
        self.assertEqual(len(parser.ids), len(set(parser.ids)), 'Duplicate control IDs')
        for target in re.findall(r'getElementById\("([^"]+)"\)', html):
            self.assertIn(target, parser.ids, f'Missing script target: {target}')
        for test in self.tests:
            self.assertContains(response, f'name="test_ids" value="{test.pk}"')

    def test_catalog_and_manual_tests_save_with_authoritative_totals(self):
        response = self.client.post(reverse('test_billing'), {
            'patient_id': self.patient.pk, 'test_ids': [self.tests[0].pk, self.tests[1].pk],
            'custom_test_name[]': ['Manual investigation'], 'custom_test_price[]': ['300'],
            'discount_source': 'percentage', 'percentage_discount_amount': '10',
            'received_amount': '800', 'payment_method': 'Cash',
        })
        self.assertEqual(response.status_code, 302)
        bill = TestBill.objects.get(patient=self.patient)
        self.assertEqual(bill.subtotal, 1000)
        self.assertEqual(bill.discount_amount, 100)
        self.assertEqual(bill.total_amount, 900)
        self.assertEqual(bill.due_amount, 100)
        self.assertEqual(TestBillItem.objects.filter(test_bill=bill).count(), 3)
        self.assertEqual(response.url, reverse('test_bill_print', args=[bill.pk]))

    def test_reference_is_editable_and_patient_references_are_suggested(self):
        self.patient.referer_name = 'Dr Patient Reference'
        self.patient.save(update_fields=['referer_name'])
        response = self.client.get(reverse('test_billing'))
        self.assertContains(response, 'id="billingReferenceHeading"')
        self.assertContains(response, 'type="text" name="referred_by" id="referredBy"')
        self.assertContains(response, 'name="referred_by"', count=1)
        self.assertContains(response, '<option value="Dr Patient Reference"></option>')
        self.assertContains(response, '<option value="Self"></option>')

    def test_new_reference_is_saved_printed_and_available_for_later_bills(self):
        response = self.client.post(reverse('test_billing'), {
            'patient_id': self.patient.pk, 'test_ids': [self.tests[0].pk],
            'referred_by': '  Dr New Reference  ', 'received_amount': '100',
        })
        self.assertEqual(response.status_code, 302)
        bill = TestBill.objects.get(patient=self.patient)
        self.assertEqual(bill.referred_by, 'Dr New Reference')
        self.assertContains(self.client.get(response.url), 'Dr New Reference')
        self.assertContains(self.client.get(reverse('test_billing')), '<option value="Dr New Reference"></option>')

    def test_embedded_and_filtered_records_keep_navigation_and_date_controls(self):
        response = self.client.get(reverse('test_billing'), {'_workspace': 'content'})
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, 'id="ws-sidebar"')
        self.assertContains(response, 'data-workspace-layout="full-width"')
        response = self.client.get(reverse('test_billing'), {
            'partial': 'day_bills', 'bill_date': '2026-10-30',
        })
        self.assertContains(response, 'class="show-bills-btn"')
        self.assertContains(response, 'class="today-bills-link"')
        self.assertContains(response, 'value="2026-10-30"')
        self.assertNotContains(response, 'testBillingForm')
