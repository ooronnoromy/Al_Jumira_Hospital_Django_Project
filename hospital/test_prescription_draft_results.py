import json
from unittest.mock import patch

from django.test import TestCase, override_settings
from django.urls import reverse

from hospital.models import (Admin, Doctor, DoctorPrescription, DoctorPrescriptionDraft,
                             Patient, Service, TestBill, TestBillItem)
from hospital.prescription_records import patient_investigation_results


@override_settings(ROOT_URLCONF='pulse_hms.hospital_test_urls')
class PrescriptionDraftResultsTests(TestCase):
    def setUp(self):
        self.date = self.enterContext(patch('hospital.legacy_views.current_calendar_date_text', return_value='2026-11-14'))
        admin = Admin.objects.create(username='draft-results-admin', password='unused')
        session = self.client.session
        session['user_id'], session['role'] = admin.pk, 'admin'
        session.save()
        self.doctor = Doctor.objects.create(name='Draft Results Doctor', experience=5)
        self.patient = Patient.objects.create(name='Draft Patient', age=35, gender='Female',
            phone='01700000000', doctor_name=self.doctor.name, created_at='2026-11-14 09:00:00')
        self.fields = {'prescriptionDate': '2026-11-14', 'complaints': 'Fever',
            'obstetricHistory': 'Para: 2', 'menstrualHistory': 'Regular',
            'findings': 'Stable', 'diagnosis': 'Under evaluation', 'investigations': 'Hb\nUrine R/E'}
        self.service = Service.objects.create(name='Hb', type='Test', price=100, unit='g/dL')

    def draft(self, patient=None, fields=None):
        return self.client.post(reverse('save_doctor_prescription_draft'),
            json.dumps({'patient_id': (patient or self.patient).pk, 'doctor_id': self.doctor.pk,
                        'fields': fields or self.fields, 'medicines': []}), content_type='application/json')

    def result(self, patient=None, day='2026-11-14', value='12.4', test='Hb'):
        bill = TestBill.objects.create(invoice_no=f'RESULT-{TestBill.objects.count()}',
            patient=patient or self.patient, created_at=f'{day} 12:00:00')
        return TestBillItem.objects.create(test_bill=bill, service=self.service,
            test_name=test, result_value=value, result_updated_at=f'{day} 14:00:00')

    def test_draft_does_not_finalize_and_resumes_across_visits(self):
        self.assertEqual(self.draft().status_code, 200)
        self.assertFalse(DoctorPrescription.objects.exists())
        returning = Patient.objects.create(name=self.patient.name, source_patient_id=self.patient.pk,
            age=35, gender='Female', doctor_name=self.doctor.name, created_at='2026-11-15 09:00:00')
        self.date.return_value = '2026-11-15'
        restored = self.client.get(reverse('get_doctor_prescription_draft', args=[returning.pk])).json()['draft']
        self.assertEqual(restored['fields'], self.fields)
        self.assertEqual(restored['started_at'], '2026-11-14')
        self.draft(returning, {**self.fields, 'advice': 'Rest'})
        self.assertEqual(DoctorPrescriptionDraft.objects.count(), 1)
        self.assertEqual(json.loads(DoctorPrescriptionDraft.objects.get().draft_json)['started_at'], '2026-11-14')
        self.result(returning, day='2026-11-15')
        response = self.client.post(reverse('save_doctor_prescription'), json.dumps({
            'patient_id': returning.pk, 'doctor_id': self.doctor.pk,
            'fields': {**self.fields, 'advice': 'Rest', 'followup': 'After 5 days'},
            'medicines': [{'name': 'Example medicine', 'dose': '1 daily'}],
        }), content_type='application/json')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(DoctorPrescription.objects.count(), 1)
        self.assertFalse(DoctorPrescriptionDraft.objects.exists())
        clinical = json.loads(DoctorPrescription.objects.get().clinical_json)
        self.assertEqual(clinical['obstetric_history'], 'Para: 2')
        self.assertEqual(clinical['advice'], 'Rest')
        self.assertEqual(clinical['investigation_results'][0]['result'], '12.4')
        printed = self.client.get(response.json()['view_url'])
        self.assertContains(printed, '12.4')
        self.assertContains(printed, 'g/dL')
        self.assertNotContains(printed, 'Pending result')
        self.assertContains(printed, '<li>Urine R/E</li>')
        TestBillItem.objects.update(result_value='CHANGED')
        self.assertNotContains(self.client.get(response.json()['view_url']), 'CHANGED')

    def test_results_match_names_and_exclude_old_or_other_patient_tests(self):
        self.draft()
        self.result(day='2026-11-13', value='OLD')
        other = Patient.objects.create(name='Other', age=40)
        self.result(other, value='OTHER PATIENT')
        self.result(value='12.4', test='  hB  ')
        results = patient_investigation_results(self.patient, ['Hb', 'Urine R/E'])
        self.assertEqual(results[0]['result'], '12.4')
        self.assertEqual(results[1]['result'], '')
        history = self.client.get(reverse('prescription_patient_history', args=[self.patient.pk])).json()
        self.assertEqual(len(history['investigation_results']), 1)
        self.result(value='', test='Hb')
        self.assertEqual(patient_investigation_results(self.patient, ['Hb'])[0]['result'], '')

    def test_reset_removes_draft_from_original_visit(self):
        self.draft()
        returning = Patient.objects.create(name=self.patient.name, age=35, source_patient_id=self.patient.pk)
        response = self.client.delete(reverse('get_doctor_prescription_draft', args=[returning.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertFalse(DoctorPrescriptionDraft.objects.exists())
