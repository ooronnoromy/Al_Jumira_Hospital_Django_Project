import re
from html.parser import HTMLParser
from unittest.mock import patch

from django.test import TestCase, override_settings
from django.urls import reverse

from hospital.models import Admin, Patient, Service, TestBill, TestBillItem, TestBillReturn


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
                     'Selected Tests', 'Bill Summary',
                     'data-workspace-layout="standard"', 'Day Wise Pathology Bills'):
            self.assertContains(response, text)
        # Print Report was removed; New Patient and Due Collection are reached from the
        # pathology top bar only, not repeated in the page banner.
        self.assertNotContains(response, 'Print Report')
        banner = re.search(r'<header class="pathology-header ws-banner">.*?</header>',
                           response.content.decode(), re.S).group(0)
        self.assertNotIn('New Patient', banner)
        self.assertNotIn('Due Collection', banner)
        for label in ('New Patient', 'Due Collection'):
            self.assertContains(response, f'<span>{label}</span>')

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
        # Rendered only in ?view=bills; the script null-checks both before use.
        optional_targets = {'dayBillDetailsPanel', 'dayBillsPanel'}
        for target in re.findall(r'getElementById\("([^"]+)"\)', html):
            if target not in optional_targets:
                self.assertIn(target, parser.ids, f'Missing script target: {target}')
        for test in self.tests:
            self.assertRegex(html, rf'name="test_ids"\s+value="{test.pk}"')

    def test_catalog_and_manual_tests_save_with_authoritative_totals(self):
        response = self.client.post(reverse('test_billing'), {
            'patient_id': self.patient.pk, 'test_ids': [self.tests[0].pk, self.tests[1].pk],
            'custom_test_name[]': ['Manual investigation'], 'custom_test_price[]': ['300'],
            'discount_source': 'percentage', 'percentage_discount_amount': '10',
            'received_amount': '800', 'payment_method': 'Cash',
            'referred_by': 'Self',
        })
        self.assertEqual(response.status_code, 302)
        bill = TestBill.objects.get(patient=self.patient)
        self.assertEqual(bill.subtotal, 1000)
        self.assertEqual(bill.discount_amount, 100)
        self.assertEqual(bill.total_amount, 900)
        self.assertEqual(bill.due_amount, 100)
        self.assertEqual(TestBillItem.objects.filter(test_bill=bill).count(), 3)
        self.assertEqual(response.url, reverse('test_bill_print', args=[bill.pk]))

    def test_daily_patient_search_and_saved_bill_indicator_follow_bill_date(self):
        query = {'bill_date': '2026-10-30'}
        response = self.client.get(reverse('test_billing'), query)
        self.assertContains(response, 'id="dailyPatientSearch"')
        self.assertContains(response, 'data-bill-count="0"')
        self.assertContains(response, '| Not billed')
        saved = self.client.post(reverse('test_billing'), {
            'patient_id': self.patient.pk, 'test_ids': [self.tests[0].pk],
            'received_amount': '0',
            'referred_by': 'Self',
        })
        self.assertEqual(saved.status_code, 302)
        TestBill.objects.filter(patient=self.patient).update(created_at='2026-10-30 12:00:00')
        response = self.client.get(reverse('test_billing'), query)
        self.assertContains(response, 'data-bill-count="1"')
        self.assertContains(response, '| Billed')
        self.assertNotContains(response, '| Not billed')
        response = self.client.get(reverse('test_billing'), {'bill_date': '2026-10-31'})
        self.assertContains(response, 'data-bill-count="0"')

    def test_returned_bill_does_not_mark_patient_as_billed(self):
        bill = TestBill.objects.create(patient=self.patient, invoice_no='RETURNED-SEARCH',
            created_at='2026-10-30 11:00:00')
        TestBillReturn.objects.create(test_bill=bill, return_no='RETURNED-SEARCH-1',
            invoice_no=bill.invoice_no, patient_id=self.patient.pk, patient_name=self.patient.name,
            return_date='2026-10-30', created_at='2026-10-30 12:00:00')
        response = self.client.get(reverse('test_billing'), {'bill_date': '2026-10-30'})
        self.assertContains(response, 'data-bill-count="0"')
        self.assertContains(response, '| Not billed')

    def test_daily_patient_list_requires_a_daily_ticket_on_the_selected_date(self):
        Patient.objects.create(name='Profile only', age=25, gender='Male',
                               phone='01000000001', created_at='2026-10-31 09:00:00')

        class PatientOptions(HTMLParser):
            def __init__(self):
                super().__init__()
                self.options = []

            def handle_starttag(self, tag, attrs):
                attrs = dict(attrs)
                if tag == 'option' and 'data-daily' in attrs:
                    self.options.append(attrs)

        response = self.client.get(reverse('test_billing'), {'bill_date': '2026-10-31'})
        parsed = PatientOptions()
        parsed.feed(response.content.decode())
        self.assertEqual(len(parsed.options), 2)  # Global lookup still includes both records.
        self.assertFalse(any(option['data-daily'] == 'true' for option in parsed.options))

        daily = Patient.objects.create(name='Daily visit', age=25, gender='Male',
                                       phone='01000000002', daily_patient_id=1,
                                       created_at='2026-10-31 10:00:00')
        response = self.client.get(reverse('test_billing'), {'bill_date': '2026-10-31'})
        parsed = PatientOptions()
        parsed.feed(response.content.decode())
        self.assertEqual([option['value'] for option in parsed.options
                          if option['data-daily'] == 'true'], [str(daily.pk)])

    def test_day_wise_bills_show_patient_cards_and_inline_details_panel(self):
        bill = TestBill.objects.create(patient=self.patient, invoice_no='SPLIT-BILL',
                                       total_amount=600, due_amount=200,
                                       created_at='2026-10-30 12:00:00')
        TestBillItem.objects.create(test_bill=bill, test_name='CBC', price=600)
        params = {'view': 'bills', 'bill_date': '2026-10-30'}
        response = self.client.get(reverse('test_billing'), params)
        self.assertContains(response, 'id="dayBillDetailsPanel"')
        self.assertContains(response, 'class="day-bill-patient bill-details-btn"')
        self.assertContains(response, 'SPLIT-BILL')
        self.assertContains(response, 'Example Patient')
        self.assertContains(response, reverse('test_bill_details', args=[bill.pk]))
        self.assertNotContains(response, '<th>Invoice</th>')
        details = self.client.get(reverse('test_bill_details', args=[bill.pk])).json()
        self.assertTrue(details['success'])
        self.assertEqual(details['bill']['due'], 200)
        self.assertEqual(details['items'], [{'name': 'CBC', 'price': 600}])

        params.update(partial='day_bills', keyword='missing patient')
        response = self.client.get(reverse('test_billing'), params)
        self.assertContains(response, 'No pathology bills found for this date.')
        self.assertNotContains(response, 'class="day-bill-patient bill-details-btn"')

    def test_patient_due_includes_older_bills_and_clears_after_payment(self):
        older = TestBill.objects.create(patient=self.patient, invoice_no='OLDER-DUE',
            due_amount=100, created_at='2026-10-29 10:00:00')
        current = TestBill.objects.create(patient=self.patient, invoice_no='CURRENT-DUE',
            due_amount=50, created_at='2026-10-30 10:00:00')
        returned = TestBill.objects.create(patient=self.patient, invoice_no='RETURNED-DUE',
            due_amount=200, created_at='2026-10-30 11:00:00')
        TestBillReturn.objects.create(test_bill=returned, return_no='RETURNED-DUE-1',
            invoice_no=returned.invoice_no, patient_id=self.patient.pk,
            patient_name=self.patient.name, return_date='2026-10-30',
            created_at='2026-10-30 12:00:00')
        response = self.client.get(reverse('test_billing'), {'bill_date': '2026-10-30'})
        self.assertContains(response, 'data-due-amount="150.0"')
        # Day bills are patient cards: each shows its own due, paid or returned state.
        bills = self.client.get(reverse('test_billing'), {'view': 'bills', 'bill_date': '2026-10-30'})
        self.assertContains(bills, 'class="day-bill-status has-due">Due Tk 50.00</span>')
        self.assertContains(bills, 'class="day-bill-status returned">Returned</span>')
        TestBill.objects.filter(pk__in=[older.pk, current.pk]).update(due_amount=0)
        response = self.client.get(reverse('test_billing'), {'bill_date': '2026-10-30'})
        self.assertContains(response, 'data-due-amount="0.0"')
        bills = self.client.get(reverse('test_billing'), {'view': 'bills', 'bill_date': '2026-10-30'})
        self.assertContains(bills, 'class="day-bill-status paid">Paid</span>')
        self.assertNotContains(bills, 'Due Tk 50.00')

    def test_reference_is_editable_and_patient_references_are_suggested(self):
        self.patient.referer_name = 'Dr Patient Reference'
        self.patient.save(update_fields=['referer_name'])
        response = self.client.get(reverse('test_billing'))
        self.assertContains(response, 'id="billingReferenceHeading"')
        self.assertRegex(response.content.decode(), r'type="text"\s+name="referred_by"\s+id="referredBy"')
        self.assertContains(response, 'name="referred_by"', count=1)
        self.assertContains(response, '<option value="Dr Patient Reference"></option>')
        self.assertContains(response, '<option value="Self"></option>')
        for reference in ('Self', 'Dr. Jannatul Fardous', 'MD', 'Sabuj'):
            self.assertContains(response, f'data-billing-reference="{reference}"')
            self.assertContains(response, f'<option value="{reference}"></option>')
        self.assertContains(response, 'Otherwise choose a reference above or type any name.')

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

    def test_reference_is_required_before_creating_a_bill(self):
        for reference in (None, '', '   ', 'A' * 201):
            with self.subTest(reference=reference):
                values = {'patient_id': self.patient.pk, 'test_ids': [self.tests[0].pk]}
                if reference is not None:
                    values['referred_by'] = reference
                response = self.client.post(reverse('test_billing'), values)
                self.assertEqual(response.status_code, 302)
                self.assertIn('Reference+is+required', response.url)
                self.assertFalse(TestBill.objects.exists())

        class ReferenceParser(HTMLParser):
            reference = None

            def handle_starttag(self, tag, attrs):
                values = dict(attrs)
                if tag == 'input' and values.get('name') == 'referred_by':
                    self.reference = values

        response = self.client.get(reverse('test_billing'))
        parser = ReferenceParser()
        parser.feed(response.content.decode())
        self.assertIn('required', parser.reference)
        self.assertContains(response, 'class="reference-required"')

    def test_embedded_and_filtered_records_keep_navigation_and_date_controls(self):
        response = self.client.get(reverse('test_billing'), {'_workspace': 'content'})
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, 'id="ws-sidebar"')
        self.assertNotContains(response, 'data-workspace-layout="full-width"')
        response = self.client.get(reverse('test_billing'), {
            'partial': 'day_bills', 'bill_date': '2026-10-30',
        })
        self.assertContains(response, 'class="show-bills-btn"')
        self.assertContains(response, 'class="today-bills-link"')
        self.assertContains(response, 'value="2026-10-30"')
        self.assertNotContains(response, 'testBillingForm')
