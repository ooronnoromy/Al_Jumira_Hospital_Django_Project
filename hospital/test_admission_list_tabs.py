"""Admission page: Patients | Old admitted list tabs and the shared old-admission query."""
import re
from unittest.mock import patch

from django.test import TestCase, override_settings
from django.urls import reverse

from .models import Admin, Admission, Doctor, Patient


@override_settings(ROOT_URLCONF='pulse_hms.hospital_test_urls')
class AdmissionListTabsTests(TestCase):
    def setUp(self):
        admin = Admin.objects.create(username='tabs-admin', password='unused')
        session = self.client.session
        session['user_id'], session['role'] = admin.pk, 'admin'
        session.save()
        self.doctor = Doctor.objects.create(name='Dr Tabs', department='Medicine', experience=3)

    def admit(self, name, status, discharged_at=None, phone='01711111111', bed='101'):
        patient = Patient.objects.create(name=name, age=30, phone=phone, created_at='2026-11-01 09:00:00')
        Admission.objects.create(patient=patient, doctor=self.doctor, admission_date='2026-11-01', ward='Room',
                                 bed_number='', room_number=bed, reason='Fever', guardian_name='Guardian',
                                 guardian_relation='Father', status=status, discharged_at=discharged_at,
                                 created_at='2026-11-01 09:00:00')
        return patient

    def test_page_shows_patients_and_old_admitted_tabs(self):
        returning = self.admit('Returning Patient', 'Discharged', '2026-11-10 10:00:00', bed='203-B')
        self.admit('Still Admitted', 'Admitted', bed='204')
        readmitted = self.admit('Readmitted Now', 'Discharged', '2026-11-05 10:00:00')
        Admission.objects.create(patient=readmitted, doctor=self.doctor, admission_date='2026-11-20', ward='Room',
                                 bed_number='', room_number='205', reason='Again', status='Admitted',
                                 created_at='2026-11-20 09:00:00')

        page = self.client.get(reverse('admissions'))
        self.assertContains(page, 'data-hms-tabs')
        self.assertRegex(page.content.decode(), r'Patients <span class="hms-tabs__count">3</span>')
        # Only discharged patients who are not admitted again can be re-admitted from the tab.
        self.assertRegex(page.content.decode(), r'Old admitted <span class="hms-tabs__count">1</span>')
        self.assertContains(page, f'data-patient-id="{returning.pk}"')
        self.assertContains(page, 'Last bed 203-B')
        self.assertNotContains(page, f'data-patient-id="{readmitted.pk}"')
        self.assertNotContains(page, 'oldAdmissionSearchPanel')  # the old dialog is gone

    def test_old_admitted_tab_shows_latest_and_points_to_search(self):
        oldest = [self.admit(f'Old {index}', 'Discharged', f'2026-11-1{index} 10:00:00', phone=f'0171000000{index}')
                  for index in range(3)][0]
        with patch('hospital.legacy_views.OLD_ADMISSION_PAGE_SIZE', 2):
            page = self.client.get(reverse('admissions'))
        html = page.content.decode()
        # Server-rendered rows only (the script's row template is on a single line).
        self.assertEqual(len(re.findall(r'<button type="button"\s*\n\s*class="patient-row adm-old-row"', html)), 2)
        self.assertLess(html.index('<strong>Old 2</strong>'), html.index('<strong>Old 1</strong>'))  # newest first
        self.assertNotIn(f'data-patient-id="{oldest.pk}"', html)  # beyond the first page; found by search
        self.assertContains(page, 'Showing the latest 2. Type at least 2 characters to search all 3.')

    def test_search_endpoint_uses_the_same_rules(self):
        self.admit('Karim Uddin', 'Discharged', '2026-11-10 10:00:00', phone='01799999999')
        self.admit('Karim Admitted', 'Admitted', phone='01788888888')
        result = self.client.get(reverse('search_old_admitted_patient'), {'keyword': 'Karim'}).json()
        self.assertEqual([row['name'] for row in result['patients']], ['Karim Uddin'])
        self.assertEqual(result['total'], 1)
        short = self.client.get(reverse('search_old_admitted_patient'), {'keyword': 'K'}).json()
        self.assertEqual(short['patients'], [])
