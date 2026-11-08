import json
import re
from html.parser import HTMLParser
from unittest.mock import patch

from django.test import TestCase, override_settings
from django.urls import reverse

from hospital.models import Admin, Doctor, DoctorPrescription, DoctorPrescriptionDraft, Patient


@override_settings(ROOT_URLCONF='pulse_hms.hospital_test_urls')
class PrescriptionWorkspaceTests(TestCase):
    def setUp(self):
        admin = Admin.objects.create(username='prescription-design', password='unused')
        session = self.client.session
        session['user_id'], session['role'] = admin.pk, 'admin'
        session.save()
        self.doctor = Doctor.objects.create(
            name='Dr. Test Consultant', experience=5, department='Medicine',
            specialization='Medicine', license_number='TEST-123', room_number='101',
        )
        self.patient = Patient.objects.create(
            name='Example Patient', age=30, gender='Female', phone='01000000000',
            daily_patient_id=1, patient_status='OLD', doctor_name=self.doctor.name,
            blood_group='B+', medical_history='Recorded history',
            created_at='2026-10-30 10:00:00',
        )

    @patch('hospital.legacy_views.current_calendar_date_text', return_value='2026-10-30')
    def test_reference_workspace_renders_real_data_and_all_script_targets(self, _date):
        response = self.client.get(reverse('doctor_prescription'))
        self.assertEqual(response.status_code, 200)
        html = response.content.decode()
        self.assertContains(response, 'css/prescription-reference.css')
        self.assertContains(response, 'Patient Lookup')
        self.assertContains(response, 'prescription-reference.js')
        self.assertContains(response, 'data-workspace-layout="full-width"')
        patient_data = json.loads(re.search(r'<script id="patientsData"[^>]*>(.*?)</script>', html, re.S).group(1))
        mine = next(p for p in patient_data if p['id'] == self.patient.pk)
        self.assertEqual(mine['patient_status'], 'OLD')
        self.assertEqual(mine['medical_history'], 'Recorded history')
        self.assertEqual(mine['uhid'], self.patient.pk)
        self.assertTrue(mine['is_today'])

        class IdParser(HTMLParser):
            def __init__(self):
                super().__init__()
                self.ids = []

            def handle_starttag(self, tag, attrs):
                self.ids.extend(value for name, value in attrs if name == 'id')

        parser = IdParser()
        parser.feed(html)
        self.assertEqual(len(parser.ids), len(set(parser.ids)), 'Duplicate DOM IDs')
        targets = re.findall(r'getElementById\("([^"]+)"\)', html)
        for target in targets:
            self.assertIn(target, parser.ids, f'Missing script target: {target}')

    def save(self, patient=None, **overrides):
        payload = {
            'patient_id': str((patient or self.patient).pk), 'doctor_id': str(self.doctor.pk),
            'fields': {'complaints': 'Fever', 'diagnosis': 'Viral fever', 'prescriptionDate': '2026-10-30'},
            'medicines': [{'name': 'Ace 500 mg', 'dose': '1+1+1', 'duration': '5 days', 'instruction': 'After meal'}],
        }
        payload.update(overrides)
        return self.client.post(reverse('save_doctor_prescription'), data=json.dumps(payload),
                                content_type='application/json')

    def test_new_clinical_fields_survive_draft_and_final_prescription(self):
        draft = {
            'patient_id': str(self.patient.pk), 'doctor_id': str(self.doctor.pk),
            'fields': {'presentIllness': 'Symptoms for three days', 'visitType': 'Follow Up'},
            'medicines': [],
        }
        response = self.client.post(reverse('save_doctor_prescription_draft'),
                                    data=json.dumps(draft), content_type='application/json')
        self.assertEqual(response.status_code, 200)
        saved = DoctorPrescriptionDraft.objects.get(patient_id=self.patient.pk)
        self.assertEqual(json.loads(saved.draft_json)['fields'], draft['fields'])
        response = self.save(fields={'presentIllness': 'Symptoms for three days', 'visitType': 'Follow Up',
                                     'complaints': 'Cough'})
        self.assertEqual(response.status_code, 200)
        prescription = DoctorPrescription.objects.get(pk=response.json()['prescription_id'])
        clinical = json.loads(prescription.clinical_json)
        self.assertEqual(clinical['visit_type'], 'Follow Up')
        self.assertEqual(clinical['present_illness'], 'Symptoms for three days')
        # Saving the final prescription clears the draft, and the saved page shows the notes.
        self.assertFalse(DoctorPrescriptionDraft.objects.filter(patient_id=self.patient.pk).exists())
        self.assertContains(self.client.get(response.json()['view_url']), 'Symptoms for three days')

    def test_each_save_gets_a_unique_number_and_never_overwrites(self):
        other = Patient.objects.create(name='Second Patient', age=40, gender='Male', phone='01999999999',
                                       daily_patient_id=2, doctor_name=self.doctor.name, created_at='2026-10-30 10:05:00')
        before = DoctorPrescription.objects.count()
        first, second = self.save().json(), self.save(patient=other).json()
        self.assertTrue(first['success'] and second['success'])
        self.assertNotEqual(first['prescription_no'], second['prescription_no'])
        self.assertTrue(first['prescription_no'].startswith('RX-'))
        self.assertEqual(int(second['prescription_no'][-3:]), int(first['prescription_no'][-3:]) + 1)
        self.assertEqual(DoctorPrescription.objects.get(pk=first['prescription_id']).patient_id, self.patient.pk)
        self.assertEqual(DoctorPrescription.objects.count(), before + 2)

    @patch('hospital.legacy_views.current_calendar_date_text', return_value='2026-11-08')
    def test_prescription_is_dated_today_even_if_a_restored_draft_sends_an_old_date(self, _date):
        saved = self.save(fields={'complaints': 'Fever', 'prescriptionDate': '2026-01-01'}).json()
        self.assertEqual(saved['prescription_date'], '2026-11-08')
        self.assertEqual(DoctorPrescription.objects.get(pk=saved['prescription_id']).prescription_date, '2026-11-08')

    def test_resaving_the_same_consultation_updates_one_record(self):
        first = self.save().json()
        updated = self.save(prescription_id=first['prescription_id'],
                            fields={'complaints': 'Fever', 'diagnosis': 'Dengue'}).json()
        self.assertTrue(updated['updated'])
        self.assertEqual(updated['prescription_no'], first['prescription_no'])
        mine = DoctorPrescription.objects.filter(patient_id=self.patient.pk)
        self.assertEqual(mine.count(), 1)
        self.assertEqual(json.loads(mine.get().clinical_json)['diagnosis'], 'Dengue')
        other = Patient.objects.create(name='Someone Else', age=20, gender='Male', phone='01888888888',
                                       doctor_name=self.doctor.name, created_at='2026-10-30 11:00:00')
        response = self.save(patient=other, prescription_id=first['prescription_id'])
        self.assertEqual(response.status_code, 409)
        self.assertEqual(DoctorPrescription.objects.get(pk=first['prescription_id']).patient_id, self.patient.pk)

    def test_empty_prescription_and_get_requests_are_rejected(self):
        before = DoctorPrescription.objects.count()
        response = self.save(fields={}, medicines=[])
        self.assertEqual(response.status_code, 400)
        self.assertIn('empty', response.json()['error'])
        self.assertEqual(self.client.get(reverse('save_doctor_prescription')).status_code, 405)
        # The print preview is read-only: opening or refreshing it never saves.
        self.client.get(reverse('doctor_prescription_print'), {
            'patient_id': self.patient.pk, 'doctor_id': self.doctor.pk, 'prescription_no': 'RX-REFRESH', 'complaints': 'x'})
        self.assertEqual(DoctorPrescription.objects.count(), before)

    def old_patient_with_two_visits(self):
        first_visit = Patient.objects.create(
            name='Rahima Begum', age=28, gender='Female', phone='01712345678',
            doctor_name=self.doctor.name, created_at='2026-01-10 09:00:00')
        second_visit = Patient.objects.create(
            name='Rahima Begum', age=28, gender='Female', phone='01712345678', source_patient_id=first_visit.pk,
            patient_status='OLD', doctor_name=self.doctor.name, created_at='2026-05-02 09:00:00')
        self.save(patient=first_visit, fields={'complaints': 'Nausea', 'diagnosis': 'Early pregnancy'})
        return first_visit, second_visit

    @patch('hospital.legacy_views.current_calendar_date_text', return_value='2026-10-30')
    def test_search_finds_old_patients_by_name_phone_and_uhid(self, _date):
        first_visit, second_visit = self.old_patient_with_two_visits()
        for query in ('rahima', '01712345', f'AJH{first_visit.pk}', str(first_visit.pk)):
            data = self.client.get(reverse('search_prescription_patients'), {'q': query}).json()
            self.assertEqual([p['id'] for p in data['patients']], [second_visit.pk], query)
            found = data['patients'][0]
            self.assertEqual(found['uhid'], first_visit.pk)  # the real UHID, not the visit row id
            self.assertEqual((found['visit_count'], found['prescription_count']), (2, 1))
            self.assertEqual(found['last_diagnosis'], 'Early pregnancy')
            self.assertFalse(found['is_today'])
        recent = self.client.get(reverse('search_prescription_patients'), {'recent': '1'}).json()
        self.assertIn(second_visit.pk, [p['id'] for p in recent['patients']])
        self.assertEqual(self.client.get(reverse('search_prescription_patients'), {'q': 'x'}).json()['patients'], [])

    def test_history_includes_prescriptions_from_every_visit(self):
        first_visit, second_visit = self.old_patient_with_two_visits()
        self.save(patient=second_visit, fields={'complaints': 'Check-up', 'diagnosis': 'Pregnancy follow-up'})
        data = self.client.get(reverse('prescription_patient_history', args=[second_visit.pk])).json()
        self.assertEqual(data['uhid'], first_visit.pk)
        self.assertEqual(data['visit_count'], 2)
        self.assertEqual([rx['clinical']['diagnosis'] for rx in data['prescriptions']],
                         ['Pregnancy follow-up', 'Early pregnancy'])
        self.assertEqual(data['prescriptions'][0]['medicines'][0]['name'], 'Ace 500 mg')

    @patch('hospital.legacy_views.current_calendar_date_text', return_value='2026-10-30')
    def test_profile_link_opens_an_old_patient_not_registered_today(self, _date):
        _, second_visit = self.old_patient_with_two_visits()
        response = self.client.get(reverse('doctor_prescription'), {'patient_id': second_visit.pk})
        html = response.content.decode()
        patient_data = json.loads(re.search(r'<script id="patientsData"[^>]*>(.*?)</script>', html, re.S).group(1))
        old = next(p for p in patient_data if p['id'] == second_visit.pk)
        self.assertFalse(old['is_today'])
        self.assertContains(response, f'data-initial-patient-id="{second_visit.pk}"')

    @patch('hospital.legacy_views.current_calendar_date_text', return_value='2026-10-31')
    def test_empty_queue_and_embedded_navigation(self, _date):
        response = self.client.get(reverse('doctor_prescription'), {'_workspace': 'content'})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, '<script id="patientsData" type="application/json">[]</script>')
        self.assertNotContains(response, 'id="ws-sidebar"')
        self.assertContains(response, 'data-workspace-layout="full-width"')
