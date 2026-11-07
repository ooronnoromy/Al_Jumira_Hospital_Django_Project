from unittest.mock import patch

from django.db import IntegrityError
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from werkzeug.security import check_password_hash, generate_password_hash

from .models import Admin, User, UserPermission


@override_settings(ROOT_URLCONF='pulse_hms.urls')
class StaffAccountCreationTests(TestCase):
    def setUp(self):
        self.admin = Admin.objects.create(username='account-owner', email='owner@example.test',
            password=generate_password_hash('OwnerPassword123!'))
        session = self.client.session
        session['user_id'], session['role'] = self.admin.pk, 'admin'
        session.save()
        self.values = {'role': 'user', 'username': 'reception-clerk',
            'email': 'reception@example.test', 'password': 'ReceptionPass123!',
            'page_permissions': ['patients_registration', 'ticket_print']}
        self.url = reverse('register')

    def test_form_posts_to_hospital_registration_and_has_grouped_permissions(self):
        response = self.client.get(self.url)
        self.assertEqual(self.url, '/hospital/register')
        self.assertContains(response, 'action="/hospital/register"')
        self.assertNotContains(response, 'action="/register"')
        self.assertContains(response, 'id="ws-sidebar"')
        self.assertContains(response, 'Staff / User')
        self.assertContains(response, 'value="patients_registration"')
        self.assertContains(response, 'value="ticket_print"')

    def test_create_staff_sign_in_and_restrict_pages(self):
        response = self.client.post(self.url, self.values)
        self.assertRedirects(response, reverse('registered_users') + '?success=Staff+user+registered+successfully.')
        user = User.objects.get(username=self.values['username'])
        self.assertTrue(check_password_hash(user.password, self.values['password']))
        self.assertCountEqual(UserPermission.objects.filter(user=user).values_list('page_key', flat=True),
            self.values['page_permissions'])
        staff = Client()
        signed_in = staff.post('/login', {'email': user.email, 'password': self.values['password'], 'workspace': 'hospital'})
        self.assertEqual(signed_in.status_code, 302)
        self.assertEqual(staff.session['user_id'], user.pk)
        self.assertEqual(staff.session['role'], 'user')
        self.assertEqual(staff.get(reverse('patients_registration')).status_code, 200)
        denied = staff.get(reverse('daily_expenses'), HTTP_X_REQUESTED_WITH='XMLHttpRequest')
        self.assertEqual(denied.status_code, 403)
        self.assertEqual(staff.get(self.url).status_code, 302)
        self.assertEqual(staff.post(self.url, {**self.values, 'username': 'unauthorized'}).status_code, 302)
        self.assertFalse(User.objects.filter(username='unauthorized').exists())

    def test_administrator_creation_needs_no_page_grants(self):
        response = self.client.post(self.url, {**self.values, 'role': 'admin', 'page_permissions': []})
        self.assertEqual(response.status_code, 302)
        account = Admin.objects.get(username=self.values['username'])
        self.assertTrue(check_password_hash(account.password, self.values['password']))
        self.assertFalse(User.objects.exists())

    def test_validation_preserves_fields_and_does_not_create_an_account(self):
        for changes, message in [
            ({'role': 'unknown'}, 'valid account role'),
            ({'username': '   '}, 'required fields'),
            ({'email': 'bad-email'}, 'valid email'),
            ({'password': 'short'}, '8 and 128'),
            ({'password': 'x' * 129}, '8 and 128'),
            ({'page_permissions': []}, 'valid page'),
            ({'page_permissions': ['unknown']}, 'valid page'),
            ({'page_permissions': ['ticket_print']}, 'main page'),
        ]:
            with self.subTest(changes=changes):
                response = self.client.post(self.url, {**self.values, **changes})
                self.assertEqual(response.status_code, 200)
                self.assertContains(response, message)
                self.assertNotContains(response, 'value="ReceptionPass123!"')
                self.assertFalse(User.objects.exists())
        response = self.client.post(self.url, {**self.values, 'password': 'short'})
        self.assertContains(response, 'value="reception-clerk"')
        self.assertContains(response, 'value="patients_registration" checked')

    def test_duplicate_credentials_across_roles_are_rejected(self):
        for changes in [{'username': 'ACCOUNT-OWNER'}, {'email': 'OWNER@example.test'}]:
            with self.subTest(changes=changes):
                response = self.client.post(self.url, {**self.values, **changes})
                self.assertContains(response, 'already exists')
                self.assertFalse(User.objects.exists())

    def test_permissions_and_account_are_saved_atomically(self):
        with patch('hospital.legacy_views.set_user_page_permissions', side_effect=IntegrityError('conflict')):
            response = self.client.post(self.url, self.values)
        self.assertContains(response, 'already exists')
        self.assertFalse(User.objects.exists())

    def test_permissions_can_be_updated_without_accepting_invalid_grants(self):
        self.client.post(self.url, self.values)
        user = User.objects.get(username=self.values['username'])
        url = reverse('update_user_permissions')
        updated = self.client.post(url, {'user_id': user.pk, 'page_permissions': ['test_billing', 'test_bill_print']})
        self.assertEqual(updated.status_code, 302)
        for pages in [['unknown'], ['ticket_print']]:
            self.client.post(url, {'user_id': user.pk, 'page_permissions': pages})
            self.assertCountEqual(UserPermission.objects.filter(user=user).values_list('page_key', flat=True),
                ['test_billing', 'test_bill_print'])

    def test_create_account_form_supports_csrf_protected_submission(self):
        client = Client(enforce_csrf_checks=True)
        client.cookies = self.client.cookies.copy()
        page = client.get(self.url)
        self.assertEqual(page.status_code, 200)
        rejected = client.post(self.url, self.values)
        self.assertEqual(rejected.status_code, 302)
        self.assertFalse(User.objects.filter(username=self.values['username']).exists())
        response = client.post(self.url, self.values, HTTP_X_CSRFTOKEN=client.cookies['csrftoken'].value)
        self.assertEqual(response.status_code, 302)
        self.assertTrue(User.objects.filter(username=self.values['username']).exists())

    def test_all_new_roles_are_saved_displayed_and_can_sign_in(self):
        for role, label in [('manager', 'Manager'), ('receptionist', 'Receptionist'),
                            ('doctor', 'Doctor'), ('pathologist', 'Pathologist'),
                            ('blood_collector', 'Blood Collector')]:
            with self.subTest(role=role):
                values = {**self.values, 'role': role, 'username': role,
                          'email': role + '@example.test'}
                created = self.client.post(self.url, values)
                self.assertEqual(created.status_code, 302)
                user = User.objects.get(username=role)
                self.assertEqual(user.staff_role, role)
                listing = self.client.get(reverse('registered_users'))
                self.assertContains(listing, f'role-employee">{label}</span>')
                staff = Client()
                response = staff.post('/login', {'email': user.email, 'password': values['password'], 'workspace': 'hospital'})
                self.assertEqual(response.status_code, 302)
                self.assertEqual(staff.session['role'], 'user')
                self.assertContains(staff.get(reverse('patients_registration')), label)

    def test_admin_can_change_staff_role_without_changing_grants(self):
        self.client.post(self.url, self.values)
        user = User.objects.get(username=self.values['username'])
        response = self.client.post(reverse('update_account'), {
            'account_type': 'user', 'account_id': user.pk, 'username': user.username,
            'email': user.email, 'staff_role': 'manager',
        })
        self.assertEqual(response.status_code, 302)
        user.refresh_from_db()
        self.assertEqual(user.staff_role, 'manager')
        self.assertCountEqual(UserPermission.objects.filter(user=user).values_list('page_key', flat=True), self.values['page_permissions'])

    def test_ajax_permission_edits_revoke_access_and_show_validation_errors(self):
        self.client.post(self.url, self.values)
        user = User.objects.get(username=self.values['username'])
        staff = Client()
        staff.post('/login', {'email': user.email, 'password': self.values['password'], 'workspace': 'hospital'})
        url = reverse('update_user_permissions')
        headers = {'HTTP_X_REQUESTED_WITH': 'XMLHttpRequest'}
        invalid = self.client.post(url, {'user_id': user.pk, 'page_permissions': ['not-a-page']}, **headers)
        self.assertEqual(invalid.status_code, 400)
        self.assertFalse(invalid.json()['success'])
        updated = self.client.post(url, {'user_id': user.pk, 'page_permissions': ['sample_collect']}, **headers)
        self.assertEqual(updated.status_code, 200)
        self.assertEqual(updated.json()['page_permissions'], ['sample_collect'])
        self.assertEqual(staff.get(reverse('sample_collect')).status_code, 200)
        self.assertEqual(staff.get(reverse('patients_registration'), **headers).status_code, 403)
        cleared = self.client.post(url, {'user_id': user.pk}, **headers)
        self.assertEqual(cleared.status_code, 200)
        self.assertFalse(UserPermission.objects.filter(user=user).exists())
        self.assertEqual(staff.get(reverse('sample_collect'), **headers).status_code, 403)

    def test_staff_cannot_see_dashboard_monthly_revenue_even_with_accounts_grant(self):
        self.client.post(self.url, self.values)
        user = User.objects.get(username=self.values['username'])
        UserPermission.objects.create(user=user, page_key='dashboard')
        UserPermission.objects.create(user=user, page_key='all_transation')
        session = self.client.session
        session['user_id'], session['role'] = user.pk, 'user'
        session.save()
        with patch('hospital.dashboard_data.monthly_billing') as revenue:
            response = self.client.get(reverse('dashboard'))
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, 'Monthly Revenue')
        self.assertNotContains(response, 'revenue-value')
        revenue.assert_not_called()
