import json

from django.test import Client, TestCase, override_settings
from django.urls import reverse

from hospital.models import Admin, Doctor, DoctorPrescription, Patient, User, UserPermission


@override_settings(ROOT_URLCONF='pulse_hms.hospital_test_urls')
class PrescriptionPatientEntryTests(TestCase):
    def setUp(self):
        user = User.objects.create(username='entry-doctor', password='unused', staff_role='doctor')
        UserPermission.objects.create(user=user, page_key='doctor_prescription')
        session = self.client.session
        session['user_id'], session['role'] = user.pk, 'user'
        session.save()
        self.doctor = Doctor.objects.create(name='Dr. Entry', experience=2, department='Medicine',
            specialization='Medicine', license_number='ENTRY-1', room_number='12', is_active=1)
        self.url = reverse('create_prescription_patient')
        self.details = {'name': 'New Patient', 'age': '24', 'age_unit': 'Y', 'gender': 'Female',
                        'doctor_id': str(self.doctor.pk)}

    def post(self, **overrides):
        return self.client.post(self.url, data=json.dumps({**self.details, **overrides}), content_type='application/json')

    def test_doctor_can_create_patient_and_save_their_prescription_without_registration_permission(self):
        response = self.post()
        self.assertEqual(response.status_code, 201)
        patient = response.json()['patient']
        self.assertEqual(patient['name'], 'New Patient')
        self.assertEqual(patient['doctor_id'], self.doctor.pk)
        saved_patient = Patient.objects.get(pk=patient['id'])
        self.assertEqual(saved_patient.gender, 'Female')
        self.assertEqual(saved_patient.age, 24)
        self.assertIsNone(saved_patient.daily_patient_id)
        self.assertEqual(saved_patient.doctor_fee, 0)
        saved = self.client.post(reverse('save_doctor_prescription'), data=json.dumps({
            'patient_id': str(saved_patient.pk), 'doctor_id': str(self.doctor.pk),
            'fields': {'complaints': 'Example complaint'}, 'medicines': [],
        }), content_type='application/json')
        self.assertEqual(saved.status_code, 200)
        self.assertTrue(saved.json()['success'])
        self.assertEqual(DoctorPrescription.objects.get().patient_id, saved_patient.pk)
        self.assertContains(self.client.get(saved.json()['view_url']), 'New Patient')
        self.assertContains(self.client.get(reverse('patient_prescription_page', args=[saved_patient.pk])), 'New Patient')

    def test_infant_age_units_and_optional_details(self):
        response = self.post(age='6', age_unit='M', gender='Male', phone='01700000000', address='Example address')
        self.assertEqual(response.status_code, 201)
        patient = response.json()['patient']
        self.assertEqual((patient['age'], patient['age_unit']), (6, 'M'))
        self.assertEqual(patient['phone'], '01700000000')
        self.assertEqual(patient['address'], 'Example address')

    def test_invalid_details_do_not_create_patients(self):
        for values in ({'name': ' '}, {'name': 'x' * 151}, {'age': '-1'}, {'age': '1.5'},
                       {'age': '151'}, {'age_unit': 'invalid'}, {'gender': ''}, {'doctor_id': '999999999'},
                       {'doctor_id': 'not-a-doctor'}):
            with self.subTest(values=values):
                self.assertEqual(self.post(**values).status_code, 400)
        self.assertFalse(Patient.objects.exists())
        self.doctor.is_active = 0
        self.doctor.save()
        self.assertEqual(self.post().status_code, 400)

    def test_only_prescription_accounts_can_create_and_get_is_not_allowed(self):
        self.assertEqual(self.client.get(self.url).status_code, 405)
        self.assertEqual(Client().post(self.url, data=json.dumps(self.details), content_type='application/json').status_code, 401)
        clerk = User.objects.create(username='entry-clerk', password='unused')
        UserPermission.objects.create(user=clerk, page_key='dashboard')
        session = self.client.session
        session['user_id'], session['role'] = clerk.pk, 'user'
        session.save()
        response = self.client.post(self.url, data=json.dumps(self.details), content_type='application/json')
        self.assertEqual(response.status_code, 403)
        self.assertFalse(Patient.objects.exists())

    def test_csrf_is_required(self):
        admin = Admin.objects.create(username='entry-admin', password='unused')
        client = Client(enforce_csrf_checks=True)
        session = client.session
        session['user_id'], session['role'] = admin.pk, 'admin'
        session.save()
        response = client.post(self.url, data=json.dumps(self.details), content_type='application/json')
        self.assertEqual(response.status_code, 403)
        self.assertFalse(Patient.objects.exists())

    def test_popup_and_entry_button_render_for_prescribers(self):
        response = self.client.get(reverse('doctor_prescription'))
        self.assertContains(response, 'id="openPrescriptionPatient"')
        self.assertContains(response, 'id="prescriptionPatientDialog"')
        self.assertContains(response, 'prescription-patient-entry.js')
        self.assertContains(response, 'data-create-url="' + self.url + '"')
