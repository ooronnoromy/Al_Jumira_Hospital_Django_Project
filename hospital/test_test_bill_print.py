from django.test import TestCase, override_settings
from django.urls import reverse

from hospital.models import Admin, Doctor, Patient, TestBill


@override_settings(ROOT_URLCONF='pulse_hms.hospital_test_urls')
class TestBillPrintLayoutTests(TestCase):
    def setUp(self):
        admin = Admin.objects.create(username='test-bill-print', password='unused')
        session = self.client.session
        session['user_id'], session['role'] = admin.pk, 'admin'
        session.save()
        Doctor.objects.create(name='Dr Synthetic Referrer', experience=3,
            designation='MBBS(DU), DMU(USG)')
        self.patient = Patient.objects.create(name='Synthetic bill patient', age=30,
            gender='Female', phone='01000000000')

    def bill(self, referred_by):
        bill = TestBill.objects.create(patient=self.patient, invoice_no='TB-LAYOUT-' + referred_by[:4],
            doctor_name='Dr Synthetic Consultant', referred_by=referred_by, subtotal=300,
            total_amount=300, received_amount=300, payment_method='Bkash',
            created_at='2026-11-24 03:46:00')
        return self.client.get(reverse('test_bill_print', args=[bill.pk]))

    def test_referred_by_prints_with_designation_and_without_a_doctor_row(self):
        response = self.bill('dr synthetic referrer')
        self.assertContains(response, '<strong>Referred By</strong>')
        self.assertContains(response, '<strong>Designation</strong>')
        self.assertContains(response, 'class="bill-qualification">DMU(USG)</span>')
        self.assertNotContains(response, '<strong>Doctor</strong>')
        self.assertNotContains(response, 'Dr Synthetic Consultant')
        self.assertContains(response, 'Paid via Bkash')

    def test_more_than_ten_tests_continue_on_a_new_page(self):
        from hospital.models import TestBillItem

        def printed(count):
            bill = TestBill.objects.create(patient=self.patient, invoice_no=f'TB-PAGES-{count}',
                referred_by='Self', subtotal=count * 100, total_amount=count * 100,
                received_amount=count * 100, created_at='2026-11-24 03:46:00')
            for number in range(1, count + 1):
                TestBillItem.objects.create(test_bill=bill, test_name=f'Synthetic test {number}', price=100)
            return self.client.get(reverse('test_bill_print', args=[bill.pk])).content.decode()

        for count, pages in ((10, 1), (11, 2), (25, 3)):
            with self.subTest(count=count):
                html = printed(count)
                self.assertEqual(html.count('class="bill-sheet'), pages)
                self.assertEqual(html.count('Continued on page'), pages - 1)
                # Every sheet has the footer; totals and signature only on the last one.
                self.assertEqual(html.count('class="bill-footer"'), pages)
                self.assertEqual(html.count('Authorised Signatory'), 1)
                self.assertEqual(html.count('class="amount-summary'), 1)
                self.assertEqual(html.count('id="printArea"'), 1)
                self.assertIn(f'<td>{count}</td>', html)
                for page in html.split('class="bill-sheet')[1:]:
                    self.assertLessEqual(page.count('Synthetic test '), 10)

    def test_bill_prints_the_same_barcode_as_the_lab_report(self):
        from hospital.report_barcodes import laboratory_barcode

        response = self.bill('Self')
        self.assertContains(response, 'class="bill-barcode-image"')
        self.assertContains(response, laboratory_barcode('TB-LAYOUT-Self')['src'])

    def test_self_referral_has_no_designation_line(self):
        response = self.bill('Self')
        self.assertContains(response, '<strong>Referred By</strong>')
        self.assertNotContains(response, '<strong>Designation</strong>')
