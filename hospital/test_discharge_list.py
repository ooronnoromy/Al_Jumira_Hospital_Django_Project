"""Discharged Patients List: totals, bill-status filter, search, pages and the details dialog."""
import re
from unittest.mock import patch

from django.test import Client, TestCase, override_settings
from django.urls import reverse

from .models import Admin, Admission, DischargeBill, Doctor, Patient


@override_settings(ROOT_URLCONF='pulse_hms.hospital_test_urls')
class DischargePatientsListTests(TestCase):
    def setUp(self):
        admin = Admin.objects.create(username='list-admin', password='unused')
        session = self.client.session
        session['user_id'], session['role'] = admin.pk, 'admin'
        session.save()
        self.doctor = Doctor.objects.create(name='Dr List', department='Medicine', experience=4)
        self.url = reverse('discharge_patients_list')

    def discharge(self, name, day, bill=None, phone='01700000000'):
        patient = Patient.objects.create(name=name, age=40, phone=phone, created_at='2026-11-01 09:00:00')
        admission = Admission.objects.create(
            patient=patient, doctor=self.doctor, admission_date=f'2026-11-{day - 3:02d}', ward='Room', bed_number='',
            room_number='B-2', reason='Fever', status='Discharged', discharged_at=f'2026-11-{day:02d} 10:00:00',
            created_at='2026-11-01 09:00:00')
        if bill:
            net, paid = bill
            DischargeBill.objects.create(
                admission=admission, patient=patient, bill_no=f'DB-{day:03d}', admission_date=admission.admission_date,
                discharge_date=f'2026-11-{day:02d}', stay_days=4, bed_charge=500, doctor_fee=net - 2000,
                total_amount=net, gross_amount=net, paid_amount=paid, due_amount=net - paid,
                created_at='2026-11-20 10:00:00', updated_at='2026-11-20 10:00:00', payment_method='Bkash')
        return admission

    def rows(self, response):
        """Patient names of the table rows, in order."""
        return re.findall(r'<span class="dlx-patient-text"><strong>([^<]+)</strong>', response.content.decode())

    def test_totals_counts_and_rows(self):
        self.discharge('Due Patient', 20, bill=(5000, 3000))
        self.discharge('Paid Patient', 19, bill=(4000, 4000))
        self.discharge('No Bill Patient', 18)
        patient = Patient.objects.create(name='Still Admitted', age=30, created_at='2026-11-01 09:00:00')
        Admission.objects.create(patient=patient, doctor=self.doctor, admission_date='2026-11-20', ward='Room',
                                 bed_number='', room_number='C-1', reason='Fever', status='Admitted', created_at='2026-11-20 09:00:00')

        page = self.client.get(self.url)
        self.assertEqual(self.rows(page), ['Due Patient', 'Paid Patient', 'No Bill Patient'])  # newest discharge first
        html = page.content.decode()
        self.assertIn('Tk 9,000.00', html)   # billed (net)
        self.assertIn('Tk 7,000.00', html)   # collected
        self.assertIn('Tk 2,000.00', html)   # outstanding due
        self.assertIn('2 bills saved · 1 without bill', html)
        for label, count in (('All', 3), ('Due', 1), ('Paid', 1), ('No bill', 1)):
            self.assertRegex(html, rf'>{label} <span class="dlx-count">{count}</span>')
        self.assertContains(page, 'id="dlxDialog"')
        self.assertContains(page, reverse('saved_discharge_bill_print', args=[DischargeBill.objects.get(bill_no='DB-020').pk]))
        self.assertContains(page, 'No bill saved')  # the no-bill record's details

    def test_status_filter_and_search(self):
        self.discharge('Karim Due', 20, bill=(5000, 1000), phone='01811111111')
        self.discharge('Karim Paid', 19, bill=(4000, 4000))
        self.discharge('Rahim Missing', 18)
        self.assertEqual(self.rows(self.client.get(self.url, {'status': 'due'})), ['Karim Due'])
        self.assertEqual(self.rows(self.client.get(self.url, {'status': 'paid'})), ['Karim Paid'])
        self.assertEqual(self.rows(self.client.get(self.url, {'status': 'nobill'})), ['Rahim Missing'])
        self.assertEqual(self.rows(self.client.get(self.url, {'q': 'Karim'})), ['Karim Due', 'Karim Paid'])
        self.assertEqual(self.rows(self.client.get(self.url, {'q': '01811111111'})), ['Karim Due'])
        self.assertEqual(self.rows(self.client.get(self.url, {'q': 'DB-019'})), ['Karim Paid'])
        both = self.client.get(self.url, {'q': 'Karim', 'status': 'paid'})
        self.assertEqual(self.rows(both), ['Karim Paid'])
        self.assertContains(both, 'name="status" value="paid"')  # a new search keeps the filter
        self.assertRegex(both.content.decode(), r'>Due <span class="dlx-count">1</span>')  # counts follow the search
        empty = self.client.get(self.url, {'q': 'nobody here'})
        self.assertContains(empty, 'No discharged patients match')
        self.assertEqual(self.rows(self.client.get(self.url, {'status': 'bogus'})), ['Karim Due', 'Karim Paid', 'Rahim Missing'])

    def test_pages(self):
        for day in range(10, 15):
            self.discharge(f'Patient {day}', day, bill=(3000, 3000))
        with patch('hospital.discharge_list.PAGE_SIZE', 2):
            first = self.client.get(self.url)
            last = self.client.get(self.url, {'page': '3'})
            beyond = self.client.get(self.url, {'page': '99'})
            junk = self.client.get(self.url, {'page': 'x'})
        self.assertEqual(self.rows(first), ['Patient 14', 'Patient 13'])
        self.assertContains(first, 'Showing 1–2 of 5')
        self.assertContains(first, f'href="{self.url}?page=2" rel="next"')
        self.assertEqual(self.rows(last), ['Patient 10'])
        self.assertEqual(self.rows(beyond), ['Patient 10'])  # clamped to the last page
        self.assertEqual(self.rows(junk), ['Patient 14', 'Patient 13'])

    def test_requires_sign_in(self):
        self.discharge('Private Patient', 20, bill=(5000, 5000))
        response = Client().get(self.url)
        self.assertEqual(response.status_code, 302)
        self.assertNotIn('Private Patient', response.content.decode())
