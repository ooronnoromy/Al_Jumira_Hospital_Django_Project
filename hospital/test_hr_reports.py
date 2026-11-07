from datetime import date
from decimal import Decimal
from django.test import TestCase, override_settings
from django.urls import reverse
from .models import Admin, User, UserPermission, Patient, Doctor, TestBill, TestBillReturn, Admission, DischargeBill
from .hr_reports import build_report


@override_settings(ROOT_URLCONF='pulse_hms.hospital_test_urls')
class HRReportTests(TestCase):
    def setUp(self):
        admin = Admin.objects.create(username='reports-admin', password='unused')
        session = self.client.session
        session['user_id'], session['role'] = admin.pk, 'admin'
        session.save()
        Doctor.objects.create(name='Dr One', department='Medicine', experience=5)
        self.patient = Patient.objects.create(name='Report patient', age=30, gender='Female', phone='01700000000',
            doctor_name='Dr One', doctor_fee=1000, doctor_paid_amount=500, doctor_due_amount=500, created_at='2026-10-10 10:00:00')
        self.bill = TestBill.objects.create(patient=self.patient, invoice_no='HR-1', doctor_name='Dr One',
            total_amount=500, received_amount=300, due_amount=200, payment_method='Cash', created_at='2026-10-11 10:00:00')
        Patient.objects.create(name='Outside period', age=20, doctor_fee=9000, doctor_paid_amount=9000, created_at='2026-09-30 10:00:00')
        self.params = {'from_date': '2026-10-01', 'to_date': '2026-10-27'}

    def test_totals_date_filters_department_and_doctor_filters(self):
        data = build_report(self.params, date(2026, 10, 29))
        self.assertEqual(data['totals'], dict(billed=Decimal('1500'), collected=Decimal('800'), due=Decimal('700')))
        self.assertAlmostEqual(data['rate'], 800 / 1500 * 100)
        self.assertEqual(sum(r['value'] for r in data['method_chart']), Decimal('800'))
        self.assertEqual(sum(r['value'] for r in data['department_chart']), Decimal('800'))
        self.assertEqual(sum(r['value'] for r in data['trend']), 800)
        data = build_report({**self.params, 'department': 'Pathology'})
        self.assertEqual(data['totals']['billed'], 500)
        data = build_report({**self.params, 'department': 'Medicine', 'doctor': 'Dr One', 'report_type': 'due'})
        self.assertEqual(data['totals']['due'], 500)
        self.assertEqual(sum(r['value'] for r in data['trend']), 500)
        self.assertEqual(build_report({**self.params, 'doctor': 'Missing doctor'})['rows'], [])

    def test_discharge_date_and_assigned_doctor_are_used(self):
        doctor = Doctor.objects.get(name='Dr One')
        admission = Admission.objects.create(patient=self.patient, doctor=doctor, admission_date='2026-09-30', created_at='2026-09-30 10:00:00')
        DischargeBill.objects.create(admission=admission, patient=self.patient, bill_no='HR-DIS-1',
            gross_amount=2000, paid_amount=1500, due_amount=500, payment_method='Card',
            discharge_date='2026-10-12', created_at='2026-09-30 10:00:00', updated_at='2026-10-12 10:00:00')
        data = build_report({**self.params, 'doctor': 'Dr One', 'department': 'Medicine'})
        self.assertEqual(data['totals']['billed'], 3000)
        self.assertEqual(data['totals']['collected'], 2000)
        self.assertEqual(data['totals']['due'], 1000)

    def test_returned_pathology_bills_are_excluded(self):
        TestBillReturn.objects.create(test_bill=self.bill, patient_id=self.patient.pk, invoice_no='HR-1',
            return_no='HR-RET-1', original_total_amount=500, return_date='2026-10-12', created_at='2026-10-12 10:00:00')
        self.assertEqual(build_report(self.params)['totals']['billed'], 1000)

    def test_page_export_and_invalid_dates(self):
        response = self.client.get(reverse('hr_reports'), self.params)
        self.assertEqual(response.status_code, 200)
        for marker in ('HR Reports', 'Monthly Collection Trend', 'Collection by Department', 'Collection by Payment Method', 'Generate Report', 'Tk 1,500.00'):
            self.assertContains(response, marker)
        response = self.client.get(reverse('hr_reports'), {**self.params, 'export': 'csv'})
        self.assertEqual(response['Content-Type'], 'text/csv; charset=utf-8')
        self.assertContains(response, 'Medicine,Dr One,1000.00,500.00,500.00,Unspecified')
        response = self.client.get(reverse('hr_reports'), {'from_date': 'wrong', 'export': 'csv'})
        self.assertEqual(response.status_code, 400)
        self.assertTrue(build_report({'from_date': '2026-10-30', 'to_date': '2026-10-01'})['error'])
        self.assertTrue(build_report({'from_date': '2020-01-01', 'to_date': '2026-10-01'})['error'])

    def test_financial_permissions_and_embedded_navigation(self):
        staff = User.objects.create(username='report-clerk', password='unused')
        UserPermission.objects.create(user=staff, page_key='dashboard')
        session = self.client.session
        session['user_id'], session['role'] = staff.pk, 'user'
        session.save()
        self.assertEqual(self.client.get(reverse('hr_reports')).status_code, 302)
        UserPermission.objects.create(user=staff, page_key='hr_reports')
        response = self.client.get(reverse('hr_reports'), {**self.params, '_workspace': 'content'})
        self.assertContains(response, 'data-workspace-navigation')
        self.assertNotContains(response, 'id="ws-sidebar"')
        self.assertContains(response, 'aria-current="page"')
        self.assertNotContains(response, '<span>All Transactions</span>')

    def test_all_transactions_does_not_grant_hr_reports(self):
        staff = User.objects.create(username='transactions-clerk', password='unused')
        UserPermission.objects.create(user=staff, page_key='all_transation')
        session = self.client.session
        session['user_id'], session['role'] = staff.pk, 'user'
        session.save()
        url = reverse('hr_reports')
        headers = {'HTTP_X_REQUESTED_WITH': 'XMLHttpRequest'}
        for params in ({}, {'export': 'csv'}):
            self.assertEqual(self.client.get(url, params, **headers).status_code, 403)
        self.assertNotContains(self.client.get(reverse('accounts_dashboard')), 'HR Reports')
        grant = UserPermission.objects.create(user=staff, page_key='hr_reports')
        self.assertEqual(self.client.get(url).status_code, 200)
        self.assertContains(self.client.get(reverse('accounts_dashboard')), 'HR Reports')
        grant.delete()
        self.assertEqual(self.client.get(url, **headers).status_code, 403)
        self.assertNotContains(self.client.get(reverse('accounts_dashboard')), 'HR Reports')
