from importlib import import_module

from django.apps import apps as django_apps
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from werkzeug.security import generate_password_hash

from . import legacy_views
from .models import Admin, User, UserPermission


@override_settings(ROOT_URLCONF='pulse_hms.urls')
class PrintPermissionTests(TestCase):
    """Page access and print access are separate grants; printing needs the print grant."""

    def setUp(self):
        self.admin = Admin.objects.create(username='print-admin', email='print-admin@example.test',
                                          password=generate_password_hash('AdminPass123!'))
        self.staff = User.objects.create(username='print-clerk', email='clerk@example.test',
                                         password=generate_password_hash('ClerkPass123!'))

    def client_for(self, account, role):
        client = Client()
        session = client.session
        session['user_id'], session['role'] = account.pk, role
        session.save()
        return client

    def grant(self, *keys):
        UserPermission.objects.filter(user=self.staff).delete()
        for key in keys:
            UserPermission.objects.create(user=self.staff, page_key=key)

    def test_every_print_permission_belongs_to_a_page_row(self):
        page_keys = {page['key'] for page in legacy_views.PAGE_OPTIONS}
        for page in legacy_views.PAGE_OPTIONS:
            if page.get('print_for'):
                self.assertIn(page['print_for'], page_keys)
                self.assertFalse(page.get('nav', True), page['key'])
        row_pages = [row['page']['key'] for group in legacy_views.PERMISSION_GROUPS for row in group['rows']]
        self.assertFalse(set(row_pages) & legacy_views.PRINT_PERMISSION_KEYS)
        row_prints = {row['print']['key'] for group in legacy_views.PERMISSION_GROUPS
                      for row in group['rows'] if row['print']}
        self.assertEqual(row_prints, set(legacy_views.PRINT_PERMISSION_KEYS))

    def test_page_access_alone_cannot_print(self):
        self.grant('patient_reports', 'discharge_bill', 'medicine_sales_list', 'due_collection')
        staff = self.client_for(self.staff, 'user')
        for url in (reverse('patient_reports_print'),
                    reverse('discharge_bill_print', args=[1]),
                    reverse('saved_discharge_bill_print', args=[1]),
                    reverse('medicine_sales_list_print'),
                    reverse('test_bill_print', args=[1])):
            with self.subTest(url=url):
                response = staff.get(url)
                self.assertEqual(response.status_code, 403)
                self.assertContains(response, 'Print access required', status_code=403)
        # The page itself still opens.
        self.assertEqual(staff.get(reverse('patient_reports')).status_code, 200)

    def test_print_grant_allows_printing(self):
        self.grant('patient_reports', 'patient_reports_print')
        response = self.client_for(self.staff, 'user').get(reverse('patient_reports_print'))
        self.assertNotEqual(response.status_code, 403)
        self.assertNotContains(response, 'Print access required', status_code=response.status_code)

    def test_administrators_can_always_print(self):
        response = self.client_for(self.admin, 'admin').get(reverse('patient_reports_print'))
        self.assertNotContains(response, 'Print access required', status_code=response.status_code)

    def test_browser_print_is_blocked_without_print_grant(self):
        self.grant('inpatient_dashboard')
        staff = self.client_for(self.staff, 'user')
        blocked = staff.get(reverse('inpatient_dashboard'))
        self.assertEqual(blocked.status_code, 200)
        self.assertContains(blocked, 'window.HMS_CAN_PRINT = false')
        self.assertContains(blocked, 'data-print-guard')
        self.grant('inpatient_dashboard', 'inpatient_dashboard_print')
        allowed = staff.get(reverse('inpatient_dashboard'))
        self.assertNotContains(allowed, 'window.HMS_CAN_PRINT = false')

    def test_admin_saves_page_and_print_switches(self):
        admin = self.client_for(self.admin, 'admin')
        listing = admin.get(reverse('registered_users'))
        self.assertContains(listing, 'value="patient_reports_print"')
        self.assertContains(listing, 'data-pm-kind="print"')
        response = admin.post(reverse('update_user_permissions'),
                              {'user_id': self.staff.pk, 'page_permissions': ['patient_reports', 'patient_reports_print']},
                              HTTP_X_REQUESTED_WITH='XMLHttpRequest')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['page_permissions'], ['patient_reports', 'patient_reports_print'])
        # A print switch on its own is not enough to sign in.
        self.client_for(self.admin, 'admin')
        only_print = admin.post(reverse('update_user_permissions'),
                                {'user_id': self.staff.pk, 'page_permissions': ['patient_reports_print']},
                                HTTP_X_REQUESTED_WITH='XMLHttpRequest')
        self.assertEqual(only_print.status_code, 400)

    def test_migration_keeps_existing_printing(self):
        self.grant('patient_reports', 'due_collection', 'inpatient_dashboard')
        migration = import_module('hospital.migrations.0012_separate_print_permissions')
        migration.grant_print_permissions(django_apps, None)
        migration.grant_print_permissions(django_apps, None)  # safe to run twice
        keys = set(UserPermission.objects.filter(user=self.staff).values_list('page_key', flat=True))
        self.assertTrue({'patient_reports_print', 'discharge_bill_print', 'test_bill_print',
                         'inpatient_dashboard_print'} <= keys)
        self.assertNotIn('medicine_sales_list_print', keys)
