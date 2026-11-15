from unittest.mock import patch

from django.http import HttpResponse
from django.test import TestCase, override_settings
from django.urls import reverse

from .models import Admin, Patient, TestBill, TestBillReturn, PatientVisitReturn


@override_settings(ROOT_URLCONF='pulse_hms.hospital_test_urls')
class PatientProfileReturnTests(TestCase):
    def setUp(self):
        admin = Admin.objects.create(username='profile-returns', password='unused')
        session = self.client.session
        session['user_id'], session['role'] = admin.pk, 'admin'
        session.save()
        self.patient = Patient.objects.create(name='Return Patient', age=30)
        self.visit = Patient.objects.create(name=self.patient.name, age=30,
            source_patient_id=self.patient.pk, doctor_fee=200,
            doctor_paid_amount=200, doctor_due_amount=0)
        self.other = Patient.objects.create(name='Other Patient', age=40)
        self.bill = TestBill.objects.create(patient=self.visit, invoice_no='PROFILE-RETURN',
            subtotal=500, total_amount=500, received_amount=400, due_amount=100,
            created_at='2026-11-15 09:00:00')

    def profile_records(self):
        with patch('hospital.legacy_views.render_template', return_value=HttpResponse('')) as render:
            self.assertEqual(self.client.get(reverse('patients_info')).status_code, 200)
        return {row['patient']['id']: row for row in render.call_args.kwargs['patient_records']}

    def test_pathology_return_is_saved_and_displayed_on_parent_profile(self):
        response = self.client.post(reverse('test_return'), {
            'test_bill_id': self.bill.pk, 'refund_amount': '350', 'reason': 'Tests cancelled',
        })
        self.assertEqual(response.status_code, 302)
        returned = TestBillReturn.objects.get(test_bill=self.bill)
        records = self.profile_records()
        transactions = records[self.patient.pk]['transactions']
        rows = [row for row in transactions if row['type'] == 'Return Bill']
        self.assertEqual(len(rows), 1)
        row = rows[0]
        self.assertEqual(row['number'], returned.return_no)
        self.assertEqual(row['total'], 500)
        self.assertEqual(row['paid'], -350)
        self.assertEqual(row['status'], 'Returned')
        self.assertIn(self.bill.invoice_no, row['detail'])
        self.assertIn('Tests cancelled', row['detail'])
        self.assertFalse(any(row['type'] == 'Pathology' for row in transactions))
        self.assertEqual(records[self.other.pk]['transactions'], [])
        self.assertTrue(any(row['title'] == 'Return Bill' for row in records[self.patient.pk]['timeline']))
        page = self.client.get(reverse('patients_info'))
        for text in ('Return Bill', returned.return_no, 'Refund Tk 350.00', 'Tests cancelled'):
            self.assertContains(page, text)
        self.assertContains(page, reverse('test_return') + f'?bill_id={self.bill.pk}')
        # Reloads use the saved return without creating duplicate transactions.
        self.assertEqual(len([row for row in self.profile_records()[self.patient.pk]['transactions']
                              if row['type'] == 'Return Bill']), 1)

    def test_consultation_return_is_displayed_even_with_no_current_fee(self):
        response = self.client.post(reverse('visit_return'), {
            'patient_id': self.visit.pk, 'refund_amount': '200', 'reason': 'Visit cancelled',
        })
        self.assertEqual(response.status_code, 302)
        returned = PatientVisitReturn.objects.get(patient=self.visit)
        self.visit.doctor_fee = 0
        self.visit.save()
        rows = self.profile_records()[self.patient.pk]['transactions']
        row = next(row for row in rows if row['type'] == 'Return Bill')
        self.assertEqual(row['number'], returned.return_no)
        self.assertEqual(row['total'], 200)
        self.assertEqual(row['paid'], -200)
        self.assertFalse(any(row['type'] == 'Consultation' for row in rows))
        self.assertContains(self.client.get(reverse('patients_info')), 'Visit cancelled')

    def test_active_bills_keep_their_existing_status(self):
        rows = self.profile_records()[self.patient.pk]['transactions']
        pathology = next(row for row in rows if row['type'] == 'Pathology')
        self.assertEqual(pathology['status'], 'Due')
        self.assertEqual(pathology['total'], 500)
        self.assertEqual(pathology['due'], 100)
        self.assertFalse(any(row['type'] == 'Return Bill' for row in rows))
