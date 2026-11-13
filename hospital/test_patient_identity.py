import importlib
import json
from types import SimpleNamespace
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

from django.apps import apps
from django.db import connection, transaction
from django.test import TestCase, TransactionTestCase, override_settings, skipUnlessDBFeature
from django.urls import reverse

from hospital.models import Admin, Doctor, Patient, PatientUhidCounter, TestBill
from hospital.patient_identity import invalidate_identity_map


@override_settings(ROOT_URLCONF='pulse_hms.hospital_test_urls')
class PatientIdentityTests(TestCase):
    def setUp(self):
        admin = Admin.objects.create(username='patient-identity-admin', password='unused')
        session = self.client.session
        session['user_id'], session['role'] = admin.pk, 'admin'
        session.save()
        self.doctor = Doctor.objects.create(name='Identity Doctor', experience=5, consultation_fee=500)

    def patient(self, name='First', **kwargs):
        return Patient.objects.create(name=name, age=30, gender='Female', phone='01712345678',
                                      doctor_name=self.doctor.name, created_at='2026-11-14 09:00:00', **kwargs)

    def test_return_visits_do_not_consume_permanent_numbers(self):
        first = self.patient()
        for _ in range(3):
            visit = self.patient(source_patient_id=first.pk)
            self.assertIsNone(visit.uhid_number)
        second = self.patient('Second')
        third = self.patient('Third')
        self.assertEqual([first.uhid_number, second.uhid_number, third.uhid_number], [1, 2, 3])
        self.assertGreater(second.pk, first.pk + 1)
        from hospital.legacy_views import format_uhid
        self.assertEqual(format_uhid(second.pk), 'AJH2')
        self.assertEqual(format_uhid(visit.pk), 'AJH1')
        self.assertContains(self.client.get(reverse('patients_registration'), {'view': 'all'}), 'AJH2')

    def test_failed_transaction_and_deleted_patient_do_not_reuse_issued_numbers(self):
        first = self.patient()
        try:
            with transaction.atomic():
                self.patient('Rolled back')
                raise ValueError('Rollback registration')
        except ValueError:
            pass
        second = self.patient('Second')
        self.assertEqual(second.uhid_number, first.uhid_number + 1)
        second.delete()
        third = self.patient('Third')
        self.assertEqual(third.uhid_number, second.uhid_number + 1)

    def test_registration_and_direct_prescription_share_one_counter(self):
        first = self.patient()
        self.patient(source_patient_id=first.pk)
        direct = self.client.post(reverse('create_prescription_patient'), json.dumps({
            'name': 'Direct patient', 'age': '40', 'gender': 'Male', 'doctor_id': self.doctor.pk,
        }), content_type='application/json')
        self.assertEqual(direct.status_code, 201)
        self.assertEqual(direct.json()['patient']['uhid_display'], 'AJH2')
        registration = self.client.post(reverse('add_patient'), {
            'name': 'Registration patient', 'age': '31', 'age_unit': 'Y', 'gender': 'Female',
            'phone': '01812345678', 'blood_group': 'O+', 'address': 'Dhaka',
            'patient_status': 'NEW', 'save_action': 'register',
            'doctor_name': self.doctor.name,
        }, HTTP_X_REQUESTED_WITH='XMLHttpRequest')
        self.assertEqual(registration.status_code, 200, registration.content[:300])
        new = Patient.objects.get(pk=registration.json()['patient_id'])
        self.assertEqual(new.uhid_number, 3)

    def test_uhid_search_and_print_use_public_number_not_visit_id(self):
        first = self.patient()
        self.patient(source_patient_id=first.pk)
        target = self.patient('Second')
        public = f'AJH{target.uhid_number}'
        self.assertNotEqual(target.pk, target.uhid_number)
        for query in (public, str(target.uhid_number)):
            result = self.client.get(reverse('search_registered_patient'), {'keyword': query}).json()
            self.assertEqual(result['patients'][0]['id'], target.pk)
            self.assertEqual(result['patients'][0]['uhid_display'], public)
        result = self.client.get(reverse('search_prescription_patients'), {'q': public}).json()
        self.assertEqual(result['patients'][0]['id'], target.pk)
        self.assertEqual(result['patients'][0]['uhid_display'], public)
        self.assertContains(self.client.get(reverse('patients_info'), {'keyword': public}), 'Second')
        self.assertNotContains(self.client.get(reverse('patients_info'), {'keyword': public}), '<h2>First</h2>')
        self.assertContains(self.client.get(reverse('ticket_print', args=[target.pk])), public)

    def test_existing_patient_renumbering_preserves_all_record_links(self):
        first = self.patient(id=54)
        visit = self.patient(source_patient_id=first.pk, id=55)
        second = self.patient('Second', id=58)
        bill = TestBill.objects.create(patient=visit, invoice_no='IDENTITY-TEST', created_at='2026-11-14')
        # The data migration sees a new, empty nullable column on existing records.
        Patient.objects.update(uhid_number=None)
        migration = importlib.import_module('hospital.migrations.0015_patient_uhid_number')
        migration.number_existing_patients(apps, SimpleNamespace(connection=connection))
        first.refresh_from_db(); second.refresh_from_db(); visit.refresh_from_db(); bill.refresh_from_db()
        self.assertEqual((first.uhid_number, second.uhid_number), (1, 2))
        self.assertIsNone(visit.uhid_number)
        self.assertEqual(visit.source_patient_id, 54)
        self.assertEqual(bill.patient_id, 55)
        self.assertEqual(PatientUhidCounter.objects.get(pk=1).last_number, 2)
        invalidate_identity_map()


class ConcurrentPatientIdentityTests(TransactionTestCase):
    @skipUnlessDBFeature('has_select_for_update')
    def test_simultaneous_registrations_receive_distinct_consecutive_uhids(self):
        from care.models import WriteLock
        from django.db import close_old_connections, connections
        WriteLock.objects.get_or_create(pk=1)
        PatientUhidCounter.objects.get_or_create(pk=1)
        barrier = Barrier(2)

        def register(index):
            close_old_connections()
            try:
                barrier.wait(timeout=10)
                patient = Patient.objects.create(name=f'Concurrent {index}', age=30)
                return patient.uhid_number
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as pool:
            numbers = list(pool.map(register, (1, 2)))
        self.assertEqual(sorted(numbers), [1, 2])
