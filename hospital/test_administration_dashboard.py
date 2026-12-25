"""Administration has its own dashboard and menu without changing staff navigation."""
import re

from django.test import Client, TestCase, override_settings
from django.urls import reverse

from hospital.models import Admin, User, UserPermission


@override_settings(ROOT_URLCONF='pulse_hms.hospital_test_urls')
class AdministrationDashboardTests(TestCase):
    def setUp(self):
        admin = Admin.objects.create(username='administration-admin', password='unused')
        session = self.client.session
        session['user_id'], session['role'] = admin.pk, 'admin'
        session.save()

    def test_administration_opens_a_dedicated_shell_and_dashboard(self):
        shell = self.client.get(reverse('admin_portal'), HTTP_SEC_FETCH_DEST='document')
        self.assertContains(shell, 'data-workspace-shell')
        self.assertContains(shell, 'data-workspace-group="administration"')
        self.assertContains(shell, 'id="ws-sidebar"')
        for endpoint in ('admin_portal', 'registered_users', 'register', 'logs', 'services',
                         'add_service', 'doctors', 'duty_management_dashboard',
                         'follow_up_dashboard', 'hospital_advertisement', 'pathology_print_settings', 'notification_settings',
                         'refund_approvals'):
            self.assertContains(shell, reverse(endpoint) + '?workspace=administration')
        dashboard = self.client.get(reverse('admin_portal'), {'_workspace': 'content'})
        self.assertContains(dashboard, '<h1 id="portal-title">Administration Dashboard</h1>')
        self.assertContains(dashboard, 'data-workspace-navigation')
        for label in ('Staff accounts', 'Administrators', 'Active doctors', 'Active services', 'Recent activity'):
            self.assertContains(dashboard, label)
        self.assertContains(shell, reverse('app_manifest'))
        self.assertContains(shell, 'hospital-app-install.js')
        self.assertContains(dashboard, 'id="installHospitalApp"')
        self.assertContains(dashboard, 'id="appInstallHelp"')
        self.assertContains(dashboard, 'hospital-app-install-ui.js')

    def test_administration_tools_keep_the_menu_and_current_selection(self):
        for endpoint in ('registered_users', 'logs', 'services', 'doctors', 'pathology_print_settings', 'notification_settings',
                         'refund_approvals'):
            with self.subTest(endpoint=endpoint):
                response = self.client.get(reverse(endpoint), {'workspace': 'administration'},
                                           HTTP_SEC_FETCH_DEST='document')
                self.assertContains(response, 'data-workspace-group="administration"')
                self.assertContains(response, 'Administration Dashboard')
                self.assertRegex(response.content.decode(),
                                 r'class="ws-nav-link active"\s+href="' +
                                 re.escape(reverse(endpoint) + '?workspace=administration') +
                                 r'"\s+aria-current="page"')
        # Accessing an operational page normally retains its original hospital menu.
        ordinary = self.client.get(reverse('doctors'), HTTP_SEC_FETCH_DEST='document')
        self.assertContains(ordinary, 'data-workspace-group="hospital"')

    def test_administration_is_unavailable_to_guests_and_regular_staff(self):
        guest = Client().get(reverse('admin_portal'))
        self.assertEqual(guest.status_code, 302)
        user = User.objects.create(username='administration-staff', password='unused')
        UserPermission.objects.create(user=user, page_key='dashboard')
        staff = Client()
        session = staff.session
        session['user_id'], session['role'] = user.pk, 'user'
        session.save()
        self.assertEqual(staff.get(reverse('admin_portal')).status_code, 302)
        page = staff.get(reverse('dashboard'), {'workspace': 'administration'})
        self.assertNotContains(page, 'data-workspace-group="administration"')
        self.assertNotContains(page, '<span>Administration</span>')
