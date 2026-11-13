from django.test import TestCase, override_settings
from django.urls import reverse

from hospital.models import Admin, Patient


@override_settings(ROOT_URLCONF='pulse_hms.hospital_test_urls')
class PatientProfilePopupTests(TestCase):
    def setUp(self):
        admin = Admin.objects.create(username='profile-popup-admin', password='unused')
        session = self.client.session
        session['user_id'], session['role'] = admin.pk, 'admin'
        session.save()
        self.patient = Patient.objects.create(
            name='Original Patient', age=30, gender='Female', phone='01700000000',
            blood_group='O+', address='Dhaka', patient_status='NEW',
        )
        self.visit = Patient.objects.create(
            name=self.patient.name, age=30, source_patient_id=self.patient.pk,
        )
        self.url = reverse('edit_patient_profile', args=[self.patient.pk])
        self.fields = dict(
            name='Updated Patient', age='31', age_unit='Y', gender='Female',
            phone='01800000000', blood_group='A+', address='Updated address',
            patient_status='OLD', medical_history='Penicillin allergy',
            emergency_contact_name='Family member', emergency_contact_phone='01900000000',
            email='patient@example.com', dob='1995-01-01',
        )

    def test_profile_contains_prefilled_editor_and_popup_triggers(self):
        response = self.client.get(reverse('patients_info'))
        self.assertContains(response, 'data-open-edit-patient', count=2)
        self.assertContains(response, f'id="profile-edit-{self.patient.pk}"')
        self.assertContains(response, 'value="Original Patient"')
        self.assertContains(response, 'name="medical_history"')

    def test_ajax_save_updates_profile_and_linked_visits(self):
        response = self.client.post(self.url, self.fields, HTTP_X_REQUESTED_WITH='XMLHttpRequest')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {'success': True, 'patient_id': self.patient.pk})
        for patient in (self.patient, self.visit):
            patient.refresh_from_db()
            self.assertEqual(patient.name, 'Updated Patient')
            self.assertEqual(patient.medical_history, 'Penicillin allergy')
            self.assertEqual(patient.phone, '01800000000')

    def test_validation_errors_are_json_and_do_not_change_patient(self):
        for field, value in [('name', ''), ('age', '-1'), ('phone', 'bad'), ('emergency_contact_phone', '123')]:
            with self.subTest(field=field):
                response = self.client.post(self.url, {**self.fields, field: value}, HTTP_X_REQUESTED_WITH='XMLHttpRequest')
                self.assertEqual(response.status_code, 400)
                self.assertFalse(response.json()['success'])
                self.patient.refresh_from_db()
                self.assertEqual(self.patient.name, 'Original Patient')

    def test_regular_editor_remains_available(self):
        self.assertContains(self.client.get(self.url), 'Identity Information')
        response = self.client.post(self.url, self.fields)
        self.assertEqual(response.status_code, 302)

    def test_logged_out_cannot_save(self):
        self.client.logout()
        self.client.post(self.url, self.fields, HTTP_X_REQUESTED_WITH='XMLHttpRequest')
        self.patient.refresh_from_db()
        self.assertEqual(self.patient.name, 'Original Patient')
