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
