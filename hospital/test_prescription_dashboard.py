import json
from unittest import mock

from django.test import Client, TestCase, override_settings
from django.urls import reverse

from hospital.models import (Admin, Doctor, DoctorPrescription, DoctorPrescriptionDraft,
                             Patient, User, UserPermission)


@override_settings(ROOT_URLCONF='pulse_hms.hospital_test_urls')
class PrescriptionDashboardTests(TestCase):
    def setUp(self):
        admin = Admin.objects.create(username='rx-dashboard-admin', password='unused')
        self.login(self.client, admin, 'admin')
        self.doctor = Doctor.objects.create(name='Dr. History', experience=5, department='Medicine',
                                            specialization='Medicine', license_number='RX-123', room_number='101')
        self.patient = self.make_patient('History Patient', '01700123456')
        self.return_visit = self.make_patient('History Patient', '01700123456', source_patient_id=self.patient.id)
        self.other = self.make_patient('Another Patient', '01800999999')
        self.saved(self.patient, 'RX-FIRST', '2026-10-01')
        self.saved(self.return_visit, 'RX-RETURN', '2026-11-12')
        self.saved(self.other, 'RX-OTHER', '2026-11-11')

    def make_patient(self, name, phone, **kwargs):
        return Patient.objects.create(name=name, phone=phone, age=32, gender='Female',
                                       created_at='2026-11-12 10:00:00', **kwargs)

    def saved(self, patient, number, date):
        return DoctorPrescription.objects.create(patient=patient, doctor=self.doctor,
            prescription_no=number, prescription_date=date, created_at=date + ' 11:00:00',
            clinical_json=json.dumps({'diagnosis': 'Example diagnosis', 'advice': 'Rest'}),
            medicines_json=json.dumps([{'name': 'Example Medicine', 'dose': '1+0+1'}]))

    def render(self, url, params=None):
        """GET a page and return (response, template context); Jinja pages do not fill response.context."""
        from hospital import prescription_workspace
        captured, original = {}, prescription_workspace.render_template

        def capture(name, **context):
            captured.update(context)
            return original(name, **context)
        with mock.patch.object(prescription_workspace, 'render_template', side_effect=capture):
            response = self.client.get(url, params or {})
        return response, captured

    def login(self, client, account, role):
        session = client.session
        session['user_id'], session['role'] = account.pk, role
        session.save()

    def test_dashboard_and_sidebar_open_the_requested_pages(self):
        response = self.client.get(reverse('prescription_dashboard'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Dashboard of Prescription')
        self.assertContains(response, reverse('doctor_prescription'))
        self.assertContains(response, reverse('prescription_patients'))
        self.assertContains(response, 'RX-RETURN')
        self.assertContains(response, reverse('patient_prescription_page', args=[self.patient.id]))
        dashboard = self.client.get(reverse('dashboard'))
        self.assertContains(dashboard, 'href="' + reverse('prescription_dashboard') + '"')

    def test_directory_groups_returning_visits_and_searches_by_uhid(self):
        response = self.client.get(reverse('prescription_patients'))
        self.assertContains(response, '<h2>History Patient</h2>', count=1)
        self.assertContains(response, '2 patients')
        response = self.client.get(reverse('prescription_patients'), {'q': f'AJH{self.patient.uhid_number}'})
        self.assertContains(response, 'History Patient')
        self.assertNotContains(response, 'Another Patient')
        response = self.client.get(reverse('prescription_patients'), {'q': self.other.phone})
        self.assertContains(response, 'Another Patient')
        self.assertNotContains(response, '<h2>History Patient</h2>')

    def test_history_includes_every_visit_but_excludes_other_patients(self):
        for patient_id in (self.patient.id, self.return_visit.id):
            response = self.client.get(reverse('patient_prescription_page', args=[patient_id]))
            self.assertEqual(response.status_code, 200)
            self.assertContains(response, 'RX-FIRST')
            self.assertContains(response, 'RX-RETURN')
            self.assertNotContains(response, 'RX-OTHER')
            self.assertContains(response, 'Example Medicine')
            self.assertContains(response, '2 saved prescriptions')

    def test_date_filter_and_empty_history(self):
        response = self.client.get(reverse('patient_prescription_page', args=[self.patient.id]), {'date': '2026-10-01'})
        self.assertContains(response, 'RX-FIRST')
        self.assertNotContains(response, 'RX-RETURN')
        empty = self.make_patient('No Records', '01900000000')
        response = self.client.get(reverse('patient_prescription_page', args=[empty.id]))
        self.assertContains(response, 'No saved prescriptions yet')
        self.assertEqual(self.client.get(reverse('patient_prescription_page', args=[999999])).status_code, 404)

    def test_history_is_paginated_without_truncating_old_records(self):
        for index in range(11):
            self.saved(self.return_visit, f'RX-PAGE-{index:02}', '2026-11-12')
        url = reverse('patient_prescription_page', args=[self.patient.id])
        response = self.client.get(url)
        self.assertContains(response, 'Page 1 of 2')
        self.assertNotContains(response, 'RX-FIRST')
        self.assertContains(self.client.get(url, {'page': 2}), 'RX-FIRST')

    def test_drafts_are_separate_from_saved_history(self):
        DoctorPrescriptionDraft.objects.create(patient=self.return_visit, doctor=self.doctor,
            draft_json=json.dumps({'fields': {'diagnosis': 'Unfinished diagnosis'}}),
            updated_at='2026-11-12 12:00:00')
        response = self.client.get(reverse('patient_prescription_page', args=[self.patient.id]))
        self.assertContains(response, 'Unfinished drafts')
        self.assertContains(response, 'Unfinished diagnosis')
        self.assertContains(response, '2 saved prescriptions')

    def test_history_permissions_are_enforced_and_list_only_users_can_read(self):
        clerk = User.objects.create(username='rx-no-access', password='unused')
        UserPermission.objects.create(user=clerk, page_key='dashboard')
        client = Client()
        self.login(client, clerk, 'user')
        urls = [reverse('prescription_dashboard'), reverse('prescription_patients'),
                reverse('patient_prescription_page', args=[self.patient.id])]
        for url in urls:
            self.assertEqual(client.get(url, HTTP_X_REQUESTED_WITH='XMLHttpRequest').status_code, 403)
        UserPermission.objects.create(user=clerk, page_key='doctor_prescription_list')
        for url in urls:
            self.assertEqual(client.get(url).status_code, 200)
        saved = DoctorPrescription.objects.get(prescription_no='RX-FIRST')
        self.assertEqual(client.get(reverse('saved_doctor_prescription', args=[saved.id])).status_code, 200)
        self.assertNotContains(client.get(urls[0]), '> Prescription</a>')

    def test_dashboard_shows_today_trend_diagnoses_and_drafts(self):
        from hospital.legacy_views import current_calendar_date_text
        self.saved(self.other, 'RX-TODAY', current_calendar_date_text())
        DoctorPrescriptionDraft.objects.create(patient=self.other, doctor=self.doctor,
            draft_json=json.dumps({'fields': {'diagnosis': 'Draft dashboard diagnosis'}}),
            updated_at='2026-11-12 12:00:00')
        response, ctx = self.render(reverse('prescription_dashboard'))
        self.assertEqual(response.status_code, 200)
        today_count = DoctorPrescription.objects.filter(prescription_date=current_calendar_date_text()).count()
        self.assertGreaterEqual(today_count, 1)
        self.assertEqual(ctx['totals']['today'], today_count)
        self.assertEqual(ctx['trend'][-1]['count'], today_count)
        self.assertTrue(ctx['trend'][-1]['today'])
        self.assertEqual(ctx['diagnoses'][0], {'name': 'Example diagnosis', 'count': 4})
        self.assertContains(response, 'Draft dashboard diagnosis')
        self.assertContains(response, reverse('doctor_prescription') + f'?patient_id={self.other.id}')

    def test_directory_sorts_and_filters_patients_with_prescriptions(self):
        self.make_patient('Aaron Without Rx', '01600000000')
        response, ctx = self.render(reverse('prescription_patients'))
        names = [entry['patient'].name for entry in ctx['entries']]
        self.assertEqual(names[0], 'Aaron Without Rx')
        response, ctx = self.render(reverse('prescription_patients'), {'has': 'rx'})
        self.assertNotContains(response, 'Aaron Without Rx')
        self.assertContains(response, '2 patients')
        response, ctx = self.render(reverse('prescription_patients'), {'sort': 'recent'})
        names = [entry['patient'].name for entry in ctx['entries']]
        self.assertEqual(names[:2], ['History Patient', 'Another Patient'])
        self.assertEqual(names[-1], 'Aaron Without Rx')
        response, ctx = self.render(reverse('prescription_patients'), {'sort': 'visits'})
        self.assertEqual(ctx['entries'][0]['patient'].name, 'History Patient')
        self.assertEqual(self.render(reverse('prescription_patients'), {'sort': 'bogus'})[1]['sort'], 'name')

    def test_history_search_summary_and_paginated_search_keeps_keyword(self):
        DoctorPrescription.objects.create(patient=self.return_visit, doctor=self.doctor,
            prescription_no='RX-SEARCH', prescription_date='2026-11-13', created_at='2026-11-13 11:00:00',
            clinical_json=json.dumps({'diagnosis': 'Migraine'}),
            vitals_json=json.dumps({'bp': '120/80', 'pulse': '', 'temperature': '', 'weight': '60 kg'}),
            medicines_json=json.dumps([{'name': 'Rare Tablet', 'dose': '0+0+1'}]))
        url = reverse('patient_prescription_page', args=[self.patient.id])
        response, ctx = self.render(url, {'q': 'rare tablet'})
        self.assertContains(response, 'RX-SEARCH')
        self.assertNotContains(response, 'RX-FIRST')
        self.assertContains(response, '1 of 3 prescriptions match')
        self.assertContains(response, '3 saved prescriptions')
        response, ctx = self.render(url)
        summary = {item['name']: item['count'] for item in ctx['medicine_summary']}
        self.assertEqual(summary, {'Example Medicine': 2, 'Rare Tablet': 1})
        self.assertEqual(ctx['latest_vitals'], {'bp': '120/80', 'weight': '60 kg'})
        self.assertEqual([dx['name'] for dx in ctx['diagnoses']], ['Migraine', 'Example diagnosis'])
        for index in range(11):
            self.saved(self.return_visit, f'RX-MIGRAINE-{index:02}', '2026-11-12')
        response, ctx = self.render(url, {'q': 'Example'})
        self.assertContains(response, 'Page 1 of 2')
        self.assertContains(response, 'q=Example')
        self.assertNotContains(response, 'date=&amp;')
        self.assertContains(self.client.get(url, {'q': 'no such thing'}), 'No prescriptions match')

    def test_library_lists_saved_and_draft_records_with_filters(self):
        DoctorPrescriptionDraft.objects.create(patient=self.other, doctor=self.doctor,
            draft_json=json.dumps({'fields': {'diagnosis': 'Library draft diagnosis'}}),
            updated_at='2026-11-12 12:00:00')
        response = self.client.get(reverse('doctor_prescription_list'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Prescription Library')
        self.assertContains(response, 'data-status="printed"', count=3)
        self.assertContains(response, 'data-status="draft"', count=1)
        self.assertContains(response, 'Library draft diagnosis')
        self.assertContains(response, 'data-status-filter="draft"')
        self.assertContains(response, reverse('patient_prescription_page', args=[self.patient.id]))
        filtered = self.client.get(reverse('doctor_prescription_list'), {'q': 'RX-OTHER'})
        self.assertContains(filtered, 'RX-OTHER')
        self.assertNotContains(filtered, 'RX-FIRST')

    def test_anonymous_visitors_are_redirected_to_login(self):
        client = Client()
        self.assertRedirects(client.get(reverse('prescription_dashboard')), reverse('login'), fetch_redirect_response=False)
