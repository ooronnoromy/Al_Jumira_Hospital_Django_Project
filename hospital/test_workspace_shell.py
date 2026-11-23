"""A reload must show a page exactly as sidebar navigation does: inside the workspace frame shell."""
from django.test import Client, TestCase, override_settings
from django.urls import reverse

from hospital.models import Admin
from hospital.navigation import _template_has_shell

BROWSER = {'HTTP_SEC_FETCH_DEST': 'document'}


@override_settings(ROOT_URLCONF='pulse_hms.hospital_test_urls')
class WorkspaceShellTests(TestCase):
    def setUp(self):
        admin = Admin.objects.create(username='shell-admin', password='unused')
        session = self.client.session
        session['user_id'], session['role'] = admin.pk, 'admin'
        session.save()

    def test_browser_reload_gets_the_frame_shell_with_the_right_menu(self):
        for endpoint in ('prescription_dashboard', 'prescription_patients', 'doctor_prescription',
                         'doctor_prescription_list', 'admissions', 'pathology_dashboard'):
            with self.subTest(endpoint=endpoint):
                response = self.client.get(reverse(endpoint), **BROWSER)
                self.assertEqual(response.status_code, 200)
                self.assertContains(response, 'data-workspace-shell')
                self.assertContains(response, 'id="ws-sidebar"')
                self.assertContains(response, f'data-workspace-page="{endpoint}"')
                self.assertNotContains(response, 'data-workspace-navigation')
                self.assertIn('Sec-Fetch-Dest', response['Vary'])
        shell = self.client.get(reverse('prescription_dashboard'), **BROWSER)
        self.assertNotContains(shell, 'rx-hero')  # the page itself loads inside the frame

    def test_framed_and_scripted_requests_still_get_the_page(self):
        url = reverse('prescription_dashboard')
        for extra in ({}, {'HTTP_SEC_FETCH_DEST': 'iframe'}, {'HTTP_SEC_FETCH_DEST': 'empty'}):
            with self.subTest(extra=extra):
                response = self.client.get(url, **extra)
                self.assertContains(response, 'Dashboard of Prescription')
                self.assertNotContains(response, 'data-workspace-shell')
        framed = self.client.get(url, {'_workspace': 'content'}, **BROWSER)
        self.assertContains(framed, 'data-workspace-navigation')
        self.assertNotContains(framed, 'data-workspace-shell')

    def test_framed_redirect_stays_framed_without_fetch_metadata(self):
        # Plain-HTTP LAN browsers send no Sec-Fetch-Dest; a redirect inside the frame must not
        # come back as a second shell nested in the first (Discharge Bill picks a patient this way).
        from hospital.models import Admission, Doctor, Patient
        doctor = Doctor.objects.create(name='Dr Frame', department='Medicine', experience=1)
        patient = Patient.objects.create(name='Framed Patient', age=30, created_at='2026-11-20 09:00:00')
        admission = Admission.objects.create(patient=patient, doctor=doctor, admission_date='2026-11-20', ward='Room',
                                             bed_number='', room_number='1', reason='Test', created_at='2026-11-20 09:00:00')
        lan = {'HTTP_ACCEPT': 'text/html,application/xhtml+xml'}
        response = self.client.get(reverse('discharge_bill'), {'_workspace': 'content'}, **lan)
        self.assertEqual(response.status_code, 302)
        self.assertIn(f'admission_id={admission.pk}', response['Location'])
        self.assertIn('_workspace=content', response['Location'])
        page = self.client.get(response['Location'], **lan)
        self.assertContains(page, 'id="dischargeBillForm"')
        self.assertNotContains(page, 'data-workspace-shell')
        # A top-level load keeps its plain redirect (the server then answers with the shell).
        top = self.client.get(reverse('discharge_bill'), **lan)
        self.assertNotIn('_workspace', top['Location'])
        self.assertContains(self.client.get(top['Location'], **lan), 'data-workspace-shell')

    def test_workspace_does_not_opt_into_view_transitions(self):
        # Shell + same-origin iframe share one compositor; view transitions in both made Chrome 157
        # abort the tab (STATUS_BREAKPOINT) on the Discharge Bill page. Keep them out entirely.
        from pathlib import Path
        from django.conf import settings
        root = Path(settings.BASE_DIR)
        sources = [p for folder in ('static', 'templates') for p in (root / folder).rglob('*')
                   if p.suffix in {'.css', '.html', '.js'} and 'vendor' not in p.parts]
        offenders = [str(p.relative_to(root)) for p in sources
                     if any(token in p.read_text(encoding='utf-8', errors='ignore')
                            for token in ('@view-transition', 'view-transition-name', 'startViewTransition'))]
        self.assertEqual(offenders, [])

    def test_dashboard_logins_and_posts_are_never_wrapped(self):
        self.assertNotContains(self.client.get(reverse('dashboard'), **BROWSER), 'data-workspace-shell')
        posted = self.client.post(reverse('prescription_patients'), **BROWSER)
        self.assertNotContains(posted, 'data-workspace-shell')  # form responses keep their own page
        anonymous = Client().get(reverse('prescription_dashboard'), **BROWSER)
        self.assertRedirects(anonymous, reverse('login'), fetch_redirect_response=False)

    def test_only_templates_with_the_workspace_shell_are_wrapped(self):
        self.assertTrue(_template_has_shell('prescription_dashboard.html'))  # via its base template
        self.assertTrue(_template_has_shell('doctor_prescription.html'))
        self.assertFalse(_template_has_shell('doctor_prescription_print.html'))
        self.assertFalse(_template_has_shell('no_such_template.html'))

    def test_admission_menu_is_shared_by_all_admission_pages(self):
        pages = (
            reverse('admissions'),
            reverse('admissions') + '?view=records',
            reverse('discharge_bill'),
            reverse('discharge_patients_list'),
            reverse('patients_registration') + '?workspace=admission',
        )
        for url in pages:
            with self.subTest(url=url):
                response = self.client.get(url, **BROWSER)
                self.assertContains(response, 'data-workspace-group="admission"')
                self.assertContains(response, 'data-workspace-layout="standard"')
                for label in ('Patient Admission', 'Admission Records', 'Discharge Bill',
                              'Discharge Patients List', 'New Patient'):
                    self.assertContains(response, f'<span>{label}</span>')
                self.assertContains(response, 'workspace=admission')

    def test_records_view_preserves_date_filter_and_hides_admission_form(self):
        response = self.client.get(reverse('admissions'), {'view': 'records'})
        self.assertContains(response, '<title>Admission Records</title>')
        self.assertContains(response, 'class="admission-panel" hidden')
        self.assertContains(response, 'name="view" value="records"')
        self.assertContains(response, '?view=records">Today</a>')

    def test_pathology_billing_sidebar_persists_across_its_pages(self):
        pages = (
            reverse('test_billing'),
            reverse('test_billing') + '?view=bills',
            reverse('patient_reports') + '?workspace=pathology-billing',
            reverse('test_due_collection') + '?workspace=pathology-billing',
            reverse('patients_registration') + '?workspace=pathology-billing',
        )
        for url in pages:
            with self.subTest(url=url):
                response = self.client.get(url, **BROWSER)
                self.assertContains(response, 'data-workspace-group="pathology-billing"')
                self.assertContains(response, 'data-workspace-layout="standard"')
                for label in ('Pathology Test Billing', 'Day Wise Pathology Bills',
                              'Pathology Reports', 'Due Collection', 'New Patient'):
                    self.assertContains(response, f'<span>{label}</span>')

    def test_day_wise_bills_keep_the_selected_view_during_filtering(self):
        response = self.client.get(reverse('test_billing'), {'view': 'bills', 'partial': 'day_bills'})
        self.assertContains(response, 'name="view" value="bills"')
        self.assertContains(response, '?view=bills">Today</a>')
        response = self.client.get(reverse('test_due_collection'), {'workspace': 'pathology-billing'})
        self.assertContains(response, 'name="workspace" value="pathology-billing"')
        response = self.client.get(reverse('patient_reports'), {'workspace': 'pathology-billing'})
        self.assertContains(response, 'name="workspace" value="pathology-billing"')
        self.assertContains(response, 'workspace=pathology-billing">Today</a>')
        self.assertNotContains(response, 'reports-pathology-page workspace-reference-layout')
