from datetime import timedelta

from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from care.models import Account, Appointment, AppointmentDetail, Doctor as CareDoctor, Schedule
from .models import Admin, Doctor, Patient, User, UserPermission


@override_settings(ROOT_URLCONF='pulse_hms.hospital_test_urls')
class CareAppointmentLookupTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = Admin.objects.create(username='lookup-admin', password='unused', email='lookup-admin@example.test')
        cls.doctor = Doctor.objects.create(name='Dr Linked', designation='Consultant', consultation_fee=900, experience=0)
        account = Account.objects.create(name='Dr Care', email='lookup-doctor@example.test', password_hash='unused', role='doctor')
        doctor = CareDoctor.objects.create(user=account, hms_doctor=cls.doctor, specialty='Obstetrics', qualification='MBBS', fee=900)
        cls.day = timezone.localdate()
        cls.schedule = Schedule.objects.create(doctor=doctor, date=cls.day, start_time='10:00', end_time='12:00', interval=9, capacity=12, location='Room 2')
        cls.appointment = Appointment.objects.create(token='private-token', guest_key='private-guest', schedule=cls.schedule,
            serial=3, slot=2, patient_name='Care Patient', phone='01712345678', age=28, patient_address='Dhaka',
            fee=900, doctor_name='Dr Care', specialty='Obstetrics', location='Room 2')
        AppointmentDetail.objects.create(appointment=cls.appointment, patient_type='pregnant', patient_status='new', gender='female', blood_group='B+')

    def setUp(self):
        session = self.client.session
        session['user_id'] = self.admin.pk
        session['role'] = 'admin'
        session.save()
        self.url = reverse('search_care_appointments')

    def test_returns_registration_fields_without_private_receipt_credentials(self):
        response = self.client.get(self.url, {'date': self.day.isoformat()})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response['Cache-Control'], 'no-store')
        patient = response.json()['patients'][0]
        self.assertEqual((patient['name'], patient['gender'], patient['blood_group']), ('Care Patient', 'Female', 'B+'))
        self.assertEqual((patient['doctor_name'], patient['time'], patient['serial']), ('Dr Linked', '10:18 AM', 3))
        self.assertEqual(patient['patient_status'], 'NEW')
        self.assertIsNone(patient['id'])
        self.assertNotContains(response, 'private-token')
        self.assertNotContains(response, 'private-guest')

    def test_filters_by_date_and_search_and_excludes_cancelled(self):
        for keyword in ('Care Patient', '01712345678', 'Dr Care', 'Dr Linked', '3'):
            with self.subTest(keyword=keyword):
                self.assertEqual(self.client.get(self.url, {'keyword': keyword}).json()['total'], 1)
        self.assertEqual(self.client.get(self.url, {'date': (self.day + timedelta(days=1)).isoformat()}).json()['total'], 0)
        self.assertEqual(self.client.get(self.url, {'keyword': 'missing-person'}).json()['total'], 0)
        Appointment.objects.filter(pk=self.appointment.pk).update(status='cancelled')
        self.assertEqual(self.client.get(self.url).json()['total'], 0)
        self.assertEqual(self.client.get(self.url, {'date': 'invalid'}).status_code, 400)

    def test_reuses_existing_master_only_when_name_and_phone_match(self):
        Patient.objects.create(name='Different Patient', phone=self.appointment.phone, age=30, gender='Other')
        self.assertIsNone(self.client.get(self.url).json()['patients'][0]['id'])
        master = Patient.objects.create(name='care patient', phone=self.appointment.phone, age=28, gender='Female')
        record = self.client.get(self.url).json()['patients'][0]
        self.assertEqual(record['id'], master.pk)
        self.assertEqual(record['patient_status'], 'OLD')

    def test_patient_data_requires_registration_permission(self):
        self.assertEqual(Client().get(self.url).status_code, 401)
        user = User.objects.create(username='lookup-staff', password='unused', email='lookup-staff@example.test')
        staff = Client()
        session = staff.session
        session['user_id'] = user.pk
        session['role'] = 'user'
        session.save()
        self.assertEqual(staff.get(self.url, HTTP_X_REQUESTED_WITH='XMLHttpRequest').status_code, 403)
        UserPermission.objects.create(user=user, page_key='patients_registration')
        self.assertEqual(staff.get(self.url, HTTP_X_REQUESTED_WITH='XMLHttpRequest').status_code, 200)

    def test_registration_has_separate_care_picker_and_original_old_patient_search(self):
        response = self.client.get(reverse('patients_registration'))
        self.assertContains(response, 'id="careAppointmentToggle"')
        self.assertContains(response, '<dialog id="careAppointmentDialog"')
        self.assertContains(response, 'id="oldPatientSearchToggle"')
        self.assertContains(response, self.url)
