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
        self.assertEqual(patient_data[0]['patient_status'], 'OLD')
        self.assertEqual(patient_data[0]['medical_history'], 'Recorded history')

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
        response = self.client.get(reverse('doctor_prescription_print'), {
            'patient_id': self.patient.pk, 'doctor_id': self.doctor.pk,
            'prescription_no': 'RX-REFERENCE-TEST', 'present_illness': 'Symptoms for three days',
            'visit_type': 'Follow Up',
        })
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Symptoms for three days')
        clinical = json.loads(DoctorPrescription.objects.get(prescription_no='RX-REFERENCE-TEST').clinical_json)
        self.assertEqual(clinical['visit_type'], 'Follow Up')
        self.assertEqual(clinical['present_illness'], 'Symptoms for three days')

    @patch('hospital.legacy_views.current_calendar_date_text', return_value='2026-10-31')
    def test_empty_queue_and_embedded_navigation(self, _date):
        response = self.client.get(reverse('doctor_prescription'), {'_workspace': 'content'})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, '<script id="patientsData" type="application/json">[]</script>')
        self.assertNotContains(response, 'id="ws-sidebar"')
        self.assertContains(response, 'data-workspace-layout="full-width"')
