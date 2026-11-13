import importlib
import json
from types import SimpleNamespace

from django.apps import apps
from django.db import connection
from django.test import Client, TestCase, override_settings
from django.urls import reverse

from hospital.models import (Admin, Doctor, DoctorPrescription, DoctorPrescriptionDraft,
    MedicineTransaction, Patient, PrescriptionMedicine, PrescriptionShortcut, User, UserPermission)
from hospital.prescription_medicines import import_existing_medicines


@override_settings(ROOT_URLCONF='pulse_hms.hospital_test_urls')
class PrescriptionMedicineTests(TestCase):
    def setUp(self):
        admin = Admin.objects.create(username='catalog-admin', password='unused')
        session = self.client.session
        session['user_id'], session['role'] = admin.pk, 'admin'
        session.save()
        self.url = reverse('prescription_medicines')
        self.save_url = reverse('save_prescription_medicine')
        self.options_url = reverse('prescription_medicine_options')

    def sources(self):
        MedicineTransaction.objects.create(medicine_name='  Napa   500 mg ', quantity=5, price=10,
            transaction_type='purchase', created_at='2026-11-12', transaction_date='2026-11-12')
        doctor = Doctor.objects.create(name='Catalog Doctor', experience=1)
        patient = Patient.objects.create(name='Catalog Patient', age=30, gender='Female')
        DoctorPrescription.objects.create(prescription_no='RX-CATALOG', prescription_date='2026-11-12',
            doctor=doctor, patient=patient, created_at='2026-11-12',
            medicines_json=json.dumps([{'name': 'napa 500 MG'}, {'name': 'Historical Medicine'}]))
        DoctorPrescriptionDraft.objects.create(patient=patient, doctor=doctor, updated_at='2026-11-12',
            draft_json=json.dumps({'medicines': [{'name': 'Draft Medicine'}]}))
        PrescriptionShortcut.objects.create(kind='template', name='Catalog template', owner_role='admin', owner_id=1,
            created_at='2026-11-12', updated_at='2026-11-12', data_json=json.dumps({'medicines': [{'name': 'Template Medicine'}]}))
        return doctor, patient

    def test_import_combines_database_sources_and_is_idempotent(self):
        self.sources()
        self.assertEqual(import_existing_medicines(), 4)
        self.assertEqual(import_existing_medicines(), 0)
        self.assertEqual(PrescriptionMedicine.objects.filter(name_key='napa 500 mg').count(), 1)
        self.assertEqual(PrescriptionMedicine.objects.count(), 4)
        self.assertContains(self.client.get(self.url), 'Historical Medicine')

    def test_data_migration_imports_existing_names_into_the_requested_table(self):
        self.sources()
        migration = importlib.import_module('hospital.migrations.0014_prescription_medicine_catalog')
        migration.import_names(apps, SimpleNamespace(connection=connection))
        migration.import_names(apps, SimpleNamespace(connection=connection))
        self.assertEqual(PrescriptionMedicine.objects.count(), 4)
        self.assertIn('Mediciens', connection.introspection.table_names())

    def test_create_edit_and_deactivate_updates_the_prescription_picker(self):
        response = self.client.post(self.save_url, {'name': 'Example 250 mg', 'generic_name': 'Example generic',
            'strength': '250 mg', 'dosage_form': 'Tablet', 'manufacturer': 'Example manufacturer', 'is_active': 'on'})
        self.assertEqual(response.status_code, 302)
        medicine = PrescriptionMedicine.objects.get()
        self.assertContains(self.client.get(reverse('doctor_prescription')), 'Example 250 mg')
        options = self.client.get(self.options_url).json()['medicines']
        self.assertEqual(options[0]['name'], 'Example 250 mg')
        self.assertContains(self.client.get(self.url, {'edit': medicine.pk}), 'Save changes')
        response = self.client.post(self.save_url, {'medicine_id': medicine.pk, 'name': 'Example 500 mg'})
        self.assertEqual(response.status_code, 302)
        self.assertEqual(self.client.get(self.options_url).json()['medicines'], [])
        medicine.refresh_from_db()
        self.assertFalse(medicine.is_active)
        self.assertEqual(medicine.name, 'Example 500 mg')

    def test_invalid_and_duplicate_names_are_rejected(self):
        PrescriptionMedicine.objects.create(name='Napa 500 mg')
        for name in ('', 'napa   500 MG'):
            response = self.client.post(self.save_url, {'name': name, 'is_active': 'on'})
            self.assertEqual(response.status_code, 400)
        self.assertEqual(PrescriptionMedicine.objects.count(), 1)

    def test_import_does_not_reactivate_or_overwrite_catalog_details(self):
        self.sources()
        entry = PrescriptionMedicine.objects.create(name='Napa 500 mg', generic_name='Paracetamol', is_active=False)
        import_existing_medicines()
        entry.refresh_from_db()
        self.assertFalse(entry.is_active)
        self.assertEqual(entry.generic_name, 'Paracetamol')
        self.assertEqual(self.client.post(reverse('import_prescription_medicines')).status_code, 302)

    def test_prescription_save_registers_a_new_medicine_without_changing_history(self):
        doctor, patient = self.sources()
        response = self.client.post(reverse('save_doctor_prescription'), data=json.dumps({
            'patient_id': patient.pk, 'doctor_id': doctor.pk, 'fields': {},
            'medicines': [{'name': 'New handwritten medicine', 'dose': 'Example dose'}],
        }), content_type='application/json')
        self.assertEqual(response.status_code, 200)
        self.assertTrue(PrescriptionMedicine.objects.filter(name_key='new handwritten medicine').exists())
        original = DoctorPrescription.objects.get(prescription_no='RX-CATALOG')
        self.assertIn('Historical Medicine', original.medicines_json)

    def test_search_and_pagination(self):
        for index in range(28):
            PrescriptionMedicine.objects.create(name=f'Medicine {index:02}', generic_name='Catalog generic')
        self.assertContains(self.client.get(self.url), 'Page 1 of 2')
        self.assertContains(self.client.get(self.url, {'page': 2}), 'Medicine 27')
        response = self.client.get(self.url, {'q': 'Medicine 03'})
        self.assertContains(response, 'Medicine 03')
        self.assertNotContains(response, '<strong>Medicine 04</strong>')

    def test_permissions_protect_management_and_options(self):
        user = User.objects.create(username='catalog-reader', password='unused')
        UserPermission.objects.create(user=user, page_key='doctor_prescription_list')
        session = self.client.session
        session['user_id'], session['role'] = user.pk, 'user'
        session.save()
        ajax = {'HTTP_X_REQUESTED_WITH': 'XMLHttpRequest'}
        self.assertEqual(self.client.get(self.url, **ajax).status_code, 403)
        self.assertEqual(self.client.get(self.options_url, **ajax).status_code, 403)
        self.assertEqual(self.client.post(self.save_url, {'name': 'Denied'}, **ajax).status_code, 403)
        self.assertEqual(self.client.post(reverse('import_prescription_medicines'), **ajax).status_code, 403)
        UserPermission.objects.create(user=user, page_key='doctor_prescription')
        self.assertEqual(self.client.get(self.url).status_code, 200)
        self.assertEqual(self.client.get(self.save_url).status_code, 405)
        self.assertEqual(self.client.get(reverse('import_prescription_medicines')).status_code, 405)
        self.assertEqual(Client().get(self.options_url).status_code, 401)

    def test_filters_by_form_letter_status_and_missing_details(self):
        PrescriptionMedicine.objects.create(name='Alpha Tab', generic_name='Alpha', strength='5 mg', dosage_form='Tablet')
        PrescriptionMedicine.objects.create(name='Beta Syrup', generic_name='Beta', strength='5 ml', dosage_form='syrup', is_active=False)
        PrescriptionMedicine.objects.create(name='Gamma Plain')
        for query, shown in (({'form': 'Tablet'}, 'Alpha Tab'), ({'letter': 'b'}, 'Beta Syrup'),
                             ({'details': 'missing'}, 'Gamma Plain'), ({'status': 'inactive'}, 'Beta Syrup')):
            response = self.client.get(self.url, query)
            names = [name for name in ('Alpha Tab', 'Beta Syrup', 'Gamma Plain') if f'<strong>{name}</strong>' in response.content.decode()]
            self.assertEqual(names, [shown], query)
        response = self.client.get(self.url, {'sort': 'name_desc', 'letter': '??', 'status': 'bogus'})
        body = response.content.decode()
        self.assertLess(body.index('<strong>Gamma Plain</strong>'), body.index('<strong>Alpha Tab</strong>'))
        self.assertContains(response, 'id="medicineEntry"')
        self.assertContains(response, 'role="switch"', count=3)

    def test_quick_switch_turns_a_medicine_off_and_on(self):
        medicine = PrescriptionMedicine.objects.create(name='Switch 10 mg')
        toggle_url = reverse('toggle_prescription_medicine')
        reply = self.client.post(toggle_url, {'medicine_id': medicine.pk}, HTTP_X_REQUESTED_WITH='XMLHttpRequest').json()
        self.assertEqual((reply['success'], reply['is_active'], reply['active'], reply['inactive']), (True, False, 0, 1))
        self.assertEqual(self.client.get(self.options_url).json()['medicines'], [])
        response = self.client.post(toggle_url, {'medicine_id': medicine.pk, 'back': 'status=active&page=1&evil=//x'})
        self.assertEqual(response.status_code, 302)
        self.assertIn('status=active', response['Location'])
        self.assertNotIn('evil', response['Location'])
        medicine.refresh_from_db()
        self.assertTrue(medicine.is_active)
        self.assertEqual(self.client.get(toggle_url).status_code, 405)
        self.assertEqual(self.client.post(toggle_url, {'medicine_id': '999999'}).status_code, 404)
