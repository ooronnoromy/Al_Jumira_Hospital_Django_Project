from unittest.mock import patch

from django.http import HttpResponse
from django.test import TestCase, override_settings
from django.urls import reverse

from .models import Admin, Patient, Service, TestBill, TestBillItem, TestBillReturn


@override_settings(ROOT_URLCONF='pulse_hms.hospital_test_urls')
class PathologyReturnVisibilityTests(TestCase):
    def setUp(self):
        admin = Admin.objects.create(username='pathology-returns', password='unused')
        session = self.client.session
        session['user_id'], session['role'] = admin.pk, 'admin'
        session.save()
        self.patient = Patient.objects.create(name='Returned Patient', age=30)
        self.service = Service.objects.create(name='CBC', type='test', price=100)
        self.bill = self.make_bill(self.patient, 'RETURN-THIS', '09:00:00')
        self.item = self.bill.testbillitem_set.get()
        self.item.result_value = '12.4'
        self.item.save()
        self.other = Patient.objects.create(name='Active Patient', age=35)
        self.active = self.make_bill(self.other, 'KEEP-ACTIVE', '10:00:00')
        self.url = reverse('pathology_dashboard')
        self.filters = {'date': '2026-11-15'}

    def make_bill(self, patient, number, time):
        bill = TestBill.objects.create(patient=patient, invoice_no=number,
            created_at='2026-11-15 ' + time, sample_status='Collected',
            subtotal=100, total_amount=100, received_amount=100)
        TestBillItem.objects.create(test_bill=bill, service=self.service, test_name='CBC', price=100)
        return bill

    def dashboard_context(self):
        with patch('hospital.legacy_views.render_template', return_value=HttpResponse('')) as render:
            response = self.client.get(self.url, self.filters)
            self.assertEqual(response.status_code, 200)
        return render.call_args.kwargs

    def test_return_removes_bill_from_patients_tests_reports_and_summary(self):
        self.assertContains(self.client.get(self.url, self.filters), self.patient.name)
        response = self.client.post(reverse('test_return'), {
            'test_bill_id': self.bill.pk, 'refund_amount': '100', 'reason': 'Tests cancelled',
        })
        self.assertEqual(response.status_code, 302)
        self.assertTrue(TestBillReturn.objects.filter(test_bill=self.bill).exists())
        page = self.client.get(self.url, self.filters)
        self.assertNotContains(page, self.patient.name)
        self.assertNotContains(page, self.bill.invoice_no)
        self.assertContains(page, self.other.name)
        data = self.dashboard_context()
        self.assertEqual(data['total_bills'], 1)
        self.assertEqual(data['total_patients'], 1)
        self.assertEqual(data['total_test_items'], 1)
        self.assertEqual(data['resulted_items'], 0)
        self.assertEqual(data['recent_reports'], [])
        self.assertEqual([case['bill_id'] for case in data['patient_cases']], [self.active.pk])
        self.assertEqual(data['patient_cases'][0]['daily_serial'], 1)
        self.assertEqual(sum(point['invoices'] for point in data['trend_points']), 1)
        self.assertTrue(TestBillItem.objects.filter(pk=self.item.pk).exists())

    def test_other_active_bill_for_same_patient_stays_visible(self):
        self.bill.sample_status = 'Returned'
        self.bill.save()
        second = self.make_bill(self.patient, 'SAME-PATIENT-ACTIVE', '11:00:00')
        data = self.dashboard_context()
        self.assertEqual({case['bill_id'] for case in data['patient_cases']}, {self.active.pk, second.pk})
        self.assertEqual(data['total_patients'], 2)

    def test_return_record_hides_bill_even_if_its_status_was_later_changed(self):
        TestBillReturn.objects.create(test_bill=self.bill, return_no='LEGACY-RETURN',
            invoice_no=self.bill.invoice_no, patient_id=self.patient.pk,
            patient_name=self.patient.name, return_date='2026-11-15', created_at='2026-11-15 11:00:00')
        data = self.dashboard_context()
        self.assertEqual([case['bill_id'] for case in data['patient_cases']], [self.active.pk])
        self.assertEqual(data['total_test_items'], 1)
