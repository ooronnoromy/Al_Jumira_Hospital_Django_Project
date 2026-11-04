from django.test import TestCase, override_settings
from django.urls import reverse

from hospital.models import Admin, Doctor, Patient


@override_settings(ROOT_URLCONF='pulse_hms.hospital_test_urls')
class RegistrationPrintTests(TestCase):
    def setUp(self):
        admin = Admin.objects.create(username='registration-print', password='unused')
        session = self.client.session
        session['user_id'], session['role'] = admin.pk, 'admin'
        session.save()
        self.doctor = Doctor.objects.create(name='Dr Receipt', experience=5,
            designation='MBBS', consultation_fee=500)
        self.values = {
            'name': 'Receipt Patient', 'age': '28', 'age_unit': 'Y',
            'gender': 'Female', 'phone': '01712345678', 'blood_group': 'A+',
            'address': 'Receipt address', 'patient_status': 'NEW',
            'doctor_name': self.doctor.name, 'doctor_paid_amount': '300',
            'referer_name': 'Self', 'save_action': 'save_print',
        }

    def test_background_save_returns_receipt_without_redirecting_registration(self):
        for paper in ('a5', 'thermal'):
            with self.subTest(paper=paper):
                response = self.client.post(reverse('add_patient'),
                    {**self.values, 'print_format': paper},
                    HTTP_X_REQUESTED_WITH='XMLHttpRequest')
                self.assertEqual(response.status_code, 200)
                self.assertNotIn('Location', response)
                data = response.json()
                self.assertTrue(data['success'])
                self.assertIn(f'print_format={paper}', data['print_url'])
                patient = Patient.objects.get(pk=data['patient_id'])
                self.assertEqual(patient.doctor_fee, 500)
                self.assertEqual(patient.doctor_due_amount, 200)
                receipt = self.client.get(data['print_url'] + '&registration_print=1')
                self.assertContains(receipt, 'Receipt Patient')
                self.assertContains(receipt, 'window.close()')

    def test_invalid_background_save_returns_message_without_creating_patient(self):
        response = self.client.post(reverse('add_patient'), {**self.values, 'phone': 'invalid'},
            HTTP_X_REQUESTED_WITH='XMLHttpRequest')
        self.assertEqual(response.status_code, 400)
        self.assertFalse(response.json()['success'])
        self.assertEqual(response.json()['error'], 'Please enter a valid phone number.')
        self.assertFalse(Patient.objects.exists())
