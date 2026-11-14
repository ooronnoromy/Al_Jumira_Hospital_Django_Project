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
            blood_group='B+', address='Dewla, Tangail', medical_history='Recorded history',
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
        dynamic_ids = re.findall(r'\.id = "([^"]+)"', html)
        for target in targets:
            self.assertIn(target, parser.ids + dynamic_ids, f'Missing script target: {target}')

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

    def test_print_layout_keeps_saved_vitals_above_clinical_columns(self):
        fields = {'complaints': 'Abdominal pain', 'obstetricHistory': 'Para: 2',
                  'menstrualHistory': 'Regular cycle', 'findings': 'No jaundice',
                  'bp': '120/70 mmHg', 'pulse': '70/min',
                  'temperature': '37 C', 'weight': '60 kg', 'followup': 'In two weeks'}
        result = self.save(fields=fields).json()
        saved = self.client.get(result['view_url'])
        preview = self.client.get(reverse('doctor_prescription_print'), {
            'patient_id': self.patient.pk, 'doctor_id': self.doctor.pk,
            'prescription_no': result['prescription_no'],
            'bp': fields['bp'], 'pulse': fields['pulse'],
            'temperature': fields['temperature'], 'weight': fields['weight'],
        })
        for response in (saved, preview):
            self.assertContains(response, '<strong>Dewla, Tangail</strong>')
            self.assertContains(response, '<strong>B+</strong>')
            html = response.content.decode()
            vitals = html.split('class="vitals-band"', 1)[1].split('class="pad-body"', 1)[0]
            for value in ('120/70 mmHg', '70/min', '37 C', '60 kg'):
                self.assertIn(value, vitals)
                self.assertEqual(html.count(value), 1)
            self.assertContains(response, 'alt="Patient ID barcode"')
            self.assertContains(response, 'alt="Prescription ID barcode"')
            for heading in ('C/C', 'O/H', 'M/H', 'O/E'):
                self.assertContains(response, '<h3>' + heading + '</h3>')
        for value in ('Abdominal pain', 'Para: 2', 'Regular cycle', 'No jaundice', 'In two weeks'):
            self.assertContains(saved, value)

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

    def test_saved_prescription_reopens_after_print_and_updates_the_same_record(self):
        saved = self.save().json()
        reopened = self.client.get(reverse('get_doctor_prescription_draft', args=[self.patient.pk])).json()
        self.assertIsNone(reopened['draft'])
        self.assertEqual(reopened['saved_prescription']['prescription_id'], saved['prescription_id'])
        self.assertEqual(reopened['saved_prescription']['fields']['complaints'], 'Fever')
        updated = self.save(prescription_id=saved['prescription_id'], fields={
            'complaints': 'Fever improved', 'advice': 'Rest', 'followup': 'After five days'}).json()
        self.assertEqual(updated['prescription_id'], saved['prescription_id'])
        self.assertEqual(DoctorPrescription.objects.count(), 1)
        self.assertFalse(DoctorPrescriptionDraft.objects.exists())
        reopened = self.client.get(reverse('get_doctor_prescription_draft', args=[self.patient.pk])).json()
        self.assertEqual(reopened['saved_prescription']['fields']['advice'], 'Rest')
        self.assertEqual(reopened['saved_prescription']['fields']['followup'], 'After five days')

    def test_today_list_keeps_multiple_saved_records_and_excludes_other_days(self):
        first = self.save().json()
        second = self.save(fields={'complaints': 'Second consultation'}).json()
        older = DoctorPrescription.objects.create(patient=self.patient, doctor=self.doctor,
            prescription_no='RX-OLDER', prescription_date='2000-01-01', created_at='2000-01-01')
        response = self.client.get(reverse('today_doctor_prescriptions'))
        self.assertEqual(response.status_code, 200)
        rows = response.json()['prescriptions']
        self.assertEqual({row['prescription']['id'] for row in rows}, {first['prescription_id'], second['prescription_id']})
        self.assertNotIn(older.pk, [row['prescription']['id'] for row in rows])
        self.assertTrue(all(row['patient']['id'] == self.patient.pk for row in rows))

    def test_today_list_requires_authentication(self):
        self.client.logout()
        response = self.client.get(reverse('today_doctor_prescriptions'))
        self.assertIn(response.status_code, (302, 401))

    def test_editing_saved_prescription_keeps_a_separate_unfinished_draft(self):
        saved = self.save().json()
        pending = {'patient_id': self.patient.pk, 'doctor_id': self.doctor.pk,
                   'fields': {'complaints': 'A separate unfinished consultation'}, 'medicines': []}
        self.client.post(reverse('save_doctor_prescription_draft'), json.dumps(pending), content_type='application/json')
        response = self.save(prescription_id=saved['prescription_id'], fields={'advice': 'Updated advice'})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(DoctorPrescription.objects.count(), 1)
        draft = DoctorPrescriptionDraft.objects.get(patient=self.patient)
        self.assertEqual(json.loads(draft.draft_json)['fields'], pending['fields'])

    def test_obstetric_and_menstrual_history_survive_draft_save_history_and_print(self):
        fields = {'obstetricHistory': 'Para: 2\nGravida: 3',
                  'menstrualHistory': 'MC: regular\nLMP: 2026-10-01'}
        draft = {'patient_id': str(self.patient.pk), 'doctor_id': str(self.doctor.pk),
                 'fields': fields, 'medicines': []}
        response = self.client.post(reverse('save_doctor_prescription_draft'),
            data=json.dumps(draft), content_type='application/json')
        self.assertEqual(response.status_code, 200)
        stored = DoctorPrescriptionDraft.objects.get(patient=self.patient)
        self.assertEqual(json.loads(stored.draft_json)['fields'], fields)
        saved = self.save(fields=fields, medicines=[])
        self.assertEqual(saved.status_code, 200)
        result = saved.json()
        self.assertTrue(result['success'])
        prescription = DoctorPrescription.objects.get(pk=result['prescription_id'])
        clinical = json.loads(prescription.clinical_json)
        self.assertEqual(clinical['obstetric_history'], fields['obstetricHistory'])
        self.assertEqual(clinical['menstrual_history'], fields['menstrualHistory'])
        sheet = self.client.get(result['view_url'])
        self.assertContains(sheet, 'Para: 2')
        self.assertContains(sheet, 'MC: regular')
        history = self.client.get(reverse('prescription_patient_history', args=[self.patient.pk])).json()
        self.assertEqual(history['prescriptions'][0]['clinical']['obstetric_history'], fields['obstetricHistory'])
        self.assertEqual(history['prescriptions'][0]['clinical']['menstrual_history'], fields['menstrualHistory'])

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
        for query in ('rahima', '01712345', f'AJH{first_visit.uhid_number}', str(first_visit.uhid_number)):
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

    def test_sheet_is_the_a4_print_pad_with_every_editor_and_script_target(self):
        """The on-screen sheet mirrors doctor_prescription_print.html and keeps all inputs the script uses."""
        html = self.client.get(reverse('doctor_prescription')).content.decode()
        sheet = html[html.index('id="prescriptionSheet"'):html.index('id="testSlipPreview"')]
        self.assertIn('class="prescription-sheet rxpad"', html)
        self.assertIn('css/prescription-pad.css', html)
        for heading in ('C/C', 'O/H', 'M/H -', 'O/E', 'Diagnosis', 'Investigation', 'Advice', 'Follow-up', 'Rx'):
            self.assertIn(heading, sheet)
        for line in ('MF -', 'Gravida -', 'LMP', 'Anemia -', 'Jaundice -', 'CVS -', "Doctor's Signature", '01719-866977'):
            self.assertIn(line, sheet)
        # Every id the page script reads or fills must exist exactly once.
        for element_id in ('complaints', 'presentIllness', 'obstetricHistory', 'menstrualHistory', 'previewObstetricHistory', 'previewMenstrualHistory', 'bp', 'pulse', 'temperature', 'weight', 'findings', 'diagnosis',
                           'investigations', 'advice', 'followup', 'medicineRows', 'previewDoctor', 'previewPatient',
                           'previewDate', 'previewPrescriptionNo', 'previewComplaints', 'previewPresentIllness',
                           'previewVitals', 'previewFindings', 'previewDiagnosis', 'previewInvestigations',
                           'previewAdvice', 'previewFollowup', 'previewMedicines', 'previewDoctorMeta',
                           'previewPatientMeta', 'sheetPatientUHID', 'sheetPatientTicket', 'sheetPatientPhone',
                           'sheetPatientAge', 'sheetPatientAddress', 'sheetDepartment', 'sheetConsultant',
                           'padDoctorLine', 'padDoctorDept', 'padDoctorReg', 'padDoctorRoom', 'padAge', 'padSex',
                           'padPulse', 'padBp', 'padTemp', 'padWeight', 'padSignatureDoctor'):
            self.assertEqual(html.count(f'id="{element_id}"'), 1, element_id)
        self.assertEqual(sheet.count('data-sheet-edit'), 9)  # one "+" per editable section
        self.assertEqual(sheet.count('class="sheet-edit-control"'), 11)
        self.assertIn('data-rx-zoom="actual"', html)
        self.assertIn('data-rx-zoom="fit"', html)

    def test_print_page_close_button_goes_back_when_the_tab_cannot_close(self):
        response = self.save_prescription() if hasattr(self, 'save_prescription') else None
        prescription = DoctorPrescription.objects.first() or DoctorPrescription.objects.create(
            patient=self.patient, doctor=self.doctor, prescription_no='RX-CLOSE', prescription_date='2026-10-30',
            created_at='2026-10-30 10:00:00', clinical_json='{}', medicines_json='[]', vitals_json='{}')
        page = self.client.get(reverse('saved_doctor_prescription', args=[prescription.pk]))
        self.assertContains(page, 'id="closePrescription"')
        self.assertContains(page, 'data-fallback="' + reverse('prescription_dashboard') + '"')
        self.assertContains(page, 'prescription-print.js')
        self.assertNotContains(page, 'onclick="window.close()"')

    def test_popup_system_has_one_editor_panel_a_confirm_box_and_a_templates_dialog(self):
        html = self.client.get(reverse('doctor_prescription')).content.decode()
        self.assertIn('css/prescription-editor.css', html)
        # One editor panel with section steps and Back / Next.
        self.assertEqual(html.count('<dialog class="sheet-editor rx-drawer" id="sheetEditor"'), 1)
        for element_id in ('sheetEditorSteps', 'sheetEditorBody', 'sheetEditorPrev', 'sheetEditorNext',
                           'sheetEditorPatient', 'rxSectionList', 'rxSectionsDone'):
            self.assertEqual(html.count(f'id="{element_id}"'), 1, element_id)
        # The browser's confirm box is replaced everywhere on the page.
        self.assertIn('<dialog class="rx-dialog rx-confirm" id="rxConfirm"', html)
        self.assertIn('function rxConfirm(message, options = {})', html)
        self.assertNotIn('window.confirm("', html)
        # Templates open as a pop-up that still hosts the shortcuts bar.
        dialog = html[html.index('id="rxTemplatesDrawer"'):html.index('id="previewSheetStage"')]
        self.assertIn('<dialog class="rx-templates-drawer rx-dialog" id="rxTemplatesDrawer"', html)
        self.assertIn('id="rxShortcuts"', dialog)
        self.assertIn('templatesDrawer.showModal()', html)

    def test_fit_page_is_the_default_view_and_a4_stays_available(self):
        html = self.client.get(reverse('doctor_prescription')).content.decode()
        self.assertIn('data-rx-zoom="fit" class="active"', html)
        self.assertIn('data-rx-zoom="actual"', html)
        self.assertIn('let sheetZoomMode = "fit";', html)
        self.assertIn('prescriptionSheet.classList.toggle("is-fluid", fluid);', html)
