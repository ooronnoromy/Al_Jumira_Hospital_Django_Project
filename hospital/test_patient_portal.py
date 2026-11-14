import time
from django.core.cache import cache
from django.test import Client, TestCase
from django.urls import reverse
from .models import (Patient, TestBill, TestBillItem, Admission, DischargeBill,
                     PatientVisitReturn, TestBillReturn, Service, PathologyPrintSettings)
from .patient_portal import SESSION_KEY


class PatientPortalTests(TestCase):
    def setUp(self):
        cache.clear()
        self.patient = Patient.objects.create(name='Portal Patient', age=30, gender='Female', phone='01712-345678')
        self.other = Patient.objects.create(name='Other Patient', age=40, gender='Male', phone='01812345678')
        self.visit = Patient.objects.create(name='Portal Patient', age=30, gender='Female', phone='01712345678', source_patient_id=self.patient.pk)
        self.item = self.make_report(self.patient, 'TB-PORTAL', 'Haemoglobin', '12.5')
        self.return_item = self.make_report(self.visit, 'TB-RETURN', 'Glucose', '5.4')
        self.pending = self.make_report(self.patient, 'TB-PENDING', 'Pending test', '  ')
        self.private = self.make_report(self.other, 'TB-PRIVATE', 'Private test', 'Secret result')

    def make_report(self, patient, invoice, name, result):
        bill = TestBill.objects.create(patient=patient, invoice_no=invoice, created_at='2026-11-14 12:00:00')
        return TestBillItem.objects.create(test_bill=bill, test_name=name, result_value=result)

    def login(self, **data):
        return self.client.post(reverse('patient_portal:login'), {'uhid': f'AJH{self.patient.uhid_number:06d}', 'phone': '+880 1712 345678', **data})

    def test_login_reports_and_return_visits(self):
        self.assertRedirects(self.login(), reverse('patient_portal:reports'))
        response = self.client.get(reverse('patient_portal:reports'))
        for text in ('Haemoglobin', 'Glucose', 'Pending test', 'Pending', 'Download PDF'):
            self.assertContains(response, text)
        self.assertNotContains(response, 'Private test')
        self.assertEqual(response.context['available_count'], 2)
        self.assertEqual(response.context['pending_count'], 1)
        self.assertIn('no-store', response['Cache-Control'])
        self.assertNotIn('user_id', self.client.session)

    def test_invalid_login_and_large_uhid(self):
        for data in ({'phone': '01812345678'}, {'uhid': '999999999999999999999999999'}, {'uhid': 'AJH'}, {'phone': ''}):
            self.assertContains(self.login(**data), 'did not match')
            self.assertNotIn(SESSION_KEY, self.client.session)

    def test_portal_uses_hospital_pathology_layout_and_signatories(self):
        service = Service.objects.create(name='Haemoglobin', type='test', price=100,
                                        test_category='Haematology', sample_type='Blood',
                                        unit='g/dL', reference_ranges='12.0 - 15.5')
        self.item.service = service
        self.item.result_note = 'Photometric method'
        self.item.save()
        self.item.test_bill.referred_by = 'Dr. Jannatul Fardous'
        self.item.test_bill.save()
        PathologyPrintSettings.objects.create(pk=1, left_name='Hospital Technologist',
                                              right_name='Hospital Pathologist')
        self.login()
        response = self.client.get(reverse('patient_portal:report', args=[self.item.pk]))
        for value in ('LABORATORY SERVICES', 'class="report-sheet"', 'class="patient-lab-box"',
                      'pathology_result_print.css', 'class="barcode"', 'Reference Ranges',
                      'Haematology', 'g/dL', '12.0 - 15.5', 'Photometric method',
                      'Dr. Jannatul Fardous', 'Hospital Technologist', 'Hospital Pathologist',
                      'Back to My Reports', 'Download PDF', 'class="hospital-band"'):
            self.assertContains(response, value)
        self.assertContains(response, f'AJH{self.patient.uhid_number:06d}')
        self.assertNotContains(response, 'async function recordPrint')
        self.assertNotContains(response, 'window.setTimeout')
        self.assertNotContains(response, 'id="printRecordForm"')

    def test_pdf_html_is_self_contained_and_uses_the_same_report_sheet(self):
        from .patient_report_pdf import report_html
        html = report_html(self.patient, self.item, for_pdf=True)
        self.assertIn('class="report-sheet"', html)
        self.assertIn('Content-Security-Policy', html)
        self.assertIn('data:text/css;base64,', html)
        self.assertIn('data:image/png;base64,', html)
        self.assertNotIn('<script', html)

    def test_guests_cannot_view_or_download(self):
        for target in (reverse('patient_portal:reports'), reverse('patient_portal:report', args=[self.item.pk])+'?download=1'):
            self.assertRedirects(self.client.get(target), reverse('patient_portal:login'))

    def test_ownership_pending_and_pdf_download(self):
        self.login()
        for item in (self.private, self.pending):
            for suffix in ('', '?download=1'):
                self.assertEqual(self.client.get(reverse('patient_portal:report', args=[item.pk])+suffix).status_code, 404)
        self.assertContains(self.client.get(reverse('patient_portal:report', args=[self.item.pk])), '12.5')
        response = self.client.get(reverse('patient_portal:report', args=[self.return_item.pk]), {'download': '1'})
        self.assertEqual(response['Content-Type'], 'application/pdf')
        self.assertTrue(response.content.startswith(b'%PDF-'))
        self.assertIn('attachment;', response['Content-Disposition'])
        self.assertIn('no-store', response['Cache-Control'])

    def test_expiry_phone_changes_and_logout_revoke_access(self):
        self.login()
        session = self.client.session
        identity = session[SESSION_KEY]
        identity['expires'] = time.time() - 1
        session[SESSION_KEY] = identity
        session.save()
        self.assertRedirects(self.client.get(reverse('patient_portal:reports')), reverse('patient_portal:login'))
        self.login()
        self.patient.phone = '01912345678'
        self.patient.save()
        self.assertRedirects(self.client.get(reverse('patient_portal:reports')), reverse('patient_portal:login'))
        self.login(phone='01912345678')
        self.assertEqual(self.client.get(reverse('patient_portal:logout')).status_code, 405)
        self.client.post(reverse('patient_portal:logout'))
        self.assertNotIn(SESSION_KEY, self.client.session)

    def test_login_throttles_new_sessions_and_csrf_is_required(self):
        for _ in range(10):
            self.login(phone='wrong')
        self.assertEqual(self.login().status_code, 429)
        self.assertEqual(Client(enforce_csrf_checks=True).post(reverse('patient_portal:login'), {}).status_code, 403)

    def test_public_home_has_download_button(self):
        self.assertContains(self.client.get('/'), 'href="/patient-portal/"')

    def test_due_hides_all_reports_and_blocks_direct_view_and_download(self):
        self.return_item.test_bill.due_amount = 450.50
        self.return_item.test_bill.save()
        self.login()
        response = self.client.get(reverse('patient_portal:reports'))
        self.assertContains(response, 'Payment required')
        self.assertContains(response, 'BDT 450.50')
        for hidden in ('Haemoglobin', 'Glucose', '12.5', 'Download PDF', 'View report'):
            self.assertNotContains(response, hidden)
        for suffix in ('', '?download=1'):
            response = self.client.get(reverse('patient_portal:report', args=[self.item.pk]) + suffix)
            self.assertContains(response, 'Please pay your outstanding due', status_code=403)
            self.assertNotContains(response, '12.5', status_code=403)
            self.assertIn('no-store', response['Cache-Control'])
        # Ownership checks still apply when the signed-in patient owes money.
        self.assertEqual(self.client.get(reverse('patient_portal:report', args=[self.private.pk])).status_code, 404)

    def test_reports_unlock_after_full_payment_without_another_login(self):
        self.login()
        bill = self.item.test_bill
        # Recheck the balance on every request, including an already-open report URL.
        bill.due_amount = 100
        bill.save()
        url = reverse('patient_portal:report', args=[self.item.pk])
        self.assertEqual(self.client.get(url).status_code, 403)
        bill.due_amount = 20
        bill.save()
        self.assertEqual(self.client.get(url + '?download=1').status_code, 403)
        bill.due_amount = 0
        bill.save()
        self.assertContains(self.client.get(reverse('patient_portal:reports')), 'Download PDF')
        self.assertContains(self.client.get(url), '12.5')
        self.assertEqual(self.client.get(url + '?download=1')['Content-Type'], 'application/pdf')

    def test_all_patient_dues_are_combined_across_visits(self):
        self.visit.doctor_due_amount = 25
        self.visit.save()
        self.item.test_bill.due_amount = 50
        self.item.test_bill.save()
        admission = Admission.objects.create(patient=self.visit, admission_date='2026-11-14',
                                              bed_number='1', guardian_name='Guardian',
                                              guardian_relation='Family', reason='Care', created_at='2026-11-14')
        DischargeBill.objects.create(patient=self.visit, admission=admission, bill_no='DB-PORTAL',
                                     due_amount=75, created_at='2026-11-14', updated_at='2026-11-14')
        # Another patient's balance must never be included.
        self.private.test_bill.due_amount = 999
        self.private.test_bill.save()
        self.login()
        self.assertContains(self.client.get(reverse('patient_portal:reports')), 'BDT 150.00')

    def test_refunded_charges_do_not_block_reports(self):
        self.visit.doctor_due_amount = 25
        self.visit.save()
        PatientVisitReturn.objects.create(patient=self.visit, return_no='VR-PORTAL',
                                          patient_name=self.visit.name, return_date='2026-11-14', created_at='2026-11-14')
        self.return_item.test_bill.due_amount = 50
        self.return_item.test_bill.save()
        TestBillReturn.objects.create(test_bill=self.return_item.test_bill, return_no='TR-PORTAL',
                                      invoice_no='TB-RETURN', patient_id=self.visit.pk,
                                      patient_name=self.visit.name, return_date='2026-11-14', created_at='2026-11-14')
        self.login()
        self.assertContains(self.client.get(reverse('patient_portal:reports')), 'Download PDF')
