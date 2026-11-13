import re

from django.test import TestCase, override_settings
from django.urls import reverse

from hospital.models import Admin, Patient, Service, TestBill, TestBillItem, User, UserPermission


@override_settings(ROOT_URLCONF='pulse_hms.hospital_test_urls')
class SampleCollectTests(TestCase):
    def setUp(self):
        admin = Admin.objects.create(username='sample-admin', password='unused')
        self.sign_in(admin, 'admin')
        patient = Patient.objects.create(name='Sample Patient', age=30, gender='Female', phone='01711111111')
        service = Service.objects.create(name='CBC', type='test', sample_type='Blood', price=100)
        self.bill = TestBill.objects.create(patient=patient, invoice_no='SAMPLE-001',
                                            sample_status='Pending', created_at='2026-11-04 10:30:00')
        self.item = TestBillItem.objects.create(test_bill=self.bill, service=service, test_name='CBC', price=100)
        self.url = reverse('sample_collect')
        self.collect_url = reverse('collect_pathology_sample', args=[self.bill.pk])

    def sign_in(self, account, role):
        session = self.client.session
        session['user_id'], session['role'] = account.pk, role
        session.save()

    def test_page_and_sidebar_show_real_pathology_records(self):
        response = self.client.get(self.url, {'date': '2026-11-04'})
        self.assertEqual(response.status_code, 200)
        for text in ('Sample Collect', 'Sample Patient', 'SAMPLE-001', 'CBC', 'Blood', 'Mark Collected'):
            self.assertContains(response, text)
        self.assertContains(response, f'action="{self.collect_url}"')
        self.assertRegex(response.content.decode(), rf'href="{re.escape(self.url)}"\s+aria-current="page"')
        self.assertContains(self.client.get(reverse('dashboard')), f'href="{self.url}"')

    def test_collect_updates_pathology_and_preserves_filters(self):
        response = self.client.post(self.collect_url, {'date': '2026-11-04', 'keyword': 'SAMPLE', 'status': 'Pending'})
        self.assertEqual(response.status_code, 302)
        self.assertIn('date=2026-11-04', response.url)
        self.assertIn('keyword=SAMPLE', response.url)
        self.bill.refresh_from_db()
        self.assertEqual(self.bill.sample_status, 'Collected')
        pathology = self.client.get(reverse('pathology_dashboard'), {'date': '2026-11-04'})
        self.assertContains(pathology, 'data-status="Collected"')
        self.assertContains(pathology, f'href="{self.url}"')

    def test_get_cannot_collect_and_terminal_statuses_are_preserved(self):
        self.assertEqual(self.client.get(self.collect_url).status_code, 405)
        for status in ('Collected', 'Delivered', 'Returned'):
            TestBill.objects.filter(pk=self.bill.pk).update(sample_status=status)
            self.client.post(self.collect_url)
            self.bill.refresh_from_db()
            self.assertEqual(self.bill.sample_status, status)

    def test_search_date_and_status_filters(self):
        for filters in ({'date': '2026-11-05'}, {'date': '2026-11-04', 'keyword': 'missing'},
                        {'date': '2026-11-04', 'status': 'Collected'}):
            self.assertContains(self.client.get(self.url, filters), 'No samples found')
        self.assertContains(self.client.get(self.url, {'date': '2026-11-04', 'keyword': 'CBC'}), 'SAMPLE-001')
        self.assertEqual(self.client.get(self.url, {'date': 'invalid'}).status_code, 200)

    def test_explicit_sample_permission_controls_page_and_collection(self):
        user = User.objects.create(username='lab-staff', password='unused')
        self.sign_in(user, 'user')
        headers = {'HTTP_X_REQUESTED_WITH': 'XMLHttpRequest'}
        self.assertEqual(self.client.get(self.url, **headers).status_code, 403)
        self.assertEqual(self.client.post(self.collect_url, **headers).status_code, 403)
        self.bill.refresh_from_db()
        self.assertEqual(self.bill.sample_status, 'Pending')
        UserPermission.objects.create(user=user, page_key='pathology_dashboard')
        self.assertEqual(self.client.get(self.url, **headers).status_code, 403)
        self.assertEqual(self.client.post(self.collect_url, **headers).status_code, 403)
        self.bill.refresh_from_db()
        self.assertEqual(self.bill.sample_status, 'Pending')
        UserPermission.objects.create(user=user, page_key='sample_collect')
        self.assertEqual(self.client.get(self.url, {'date': '2026-11-04'}).status_code, 200)
        self.assertEqual(self.client.post(self.collect_url).status_code, 302)
        self.bill.refresh_from_db()
        self.assertEqual(self.bill.sample_status, 'Collected')

    def test_manager_without_sample_permission_has_no_link_or_direct_access(self):
        user = User.objects.create(username='sample-manager', password='unused', staff_role='manager')
        for page in ('dashboard', 'pathology_dashboard'):
            UserPermission.objects.create(user=user, page_key=page)
        self.sign_in(user, 'user')
        for page in ('dashboard', 'pathology_dashboard'):
            response = self.client.get(reverse(page))
            self.assertEqual(response.status_code, 200)
            self.assertNotContains(response, f'href="{self.url}')
            self.assertNotContains(response, '<span>Sample Collect</span>')
        for params in ({}, {'_workspace': 'content'}):
            response = self.client.get(self.url, params)
            self.assertEqual(response.status_code, 302)
            self.assertNotIn(self.url, response.url)
        response = self.client.post(self.collect_url)
        self.assertEqual(response.status_code, 302)
        self.bill.refresh_from_db()
        self.assertEqual(self.bill.sample_status, 'Pending')

    def test_revocation_applies_to_an_existing_session_even_with_pathology_access(self):
        user = User.objects.create(username='sample-revoke', password='unused', staff_role='manager')
        UserPermission.objects.create(user=user, page_key='pathology_dashboard')
        grant = UserPermission.objects.create(user=user, page_key='sample_collect')
        self.sign_in(user, 'user')
        self.assertEqual(self.client.get(self.url).status_code, 200)
        grant.delete()
        headers = {'HTTP_X_REQUESTED_WITH': 'XMLHttpRequest'}
        self.assertEqual(self.client.get(self.url, **headers).status_code, 403)
        self.assertEqual(self.client.post(self.collect_url, **headers).status_code, 403)
        self.assertNotContains(self.client.get(reverse('pathology_dashboard')), f'href="{self.url}')
        self.bill.refresh_from_db()
        self.assertEqual(self.bill.sample_status, 'Pending')

    def test_sample_permission_does_not_require_or_grant_pathology_permission(self):
        user = User.objects.create(username='sample-only', password='unused', staff_role='blood_collector')
        UserPermission.objects.create(user=user, page_key='sample_collect')
        self.sign_in(user, 'user')
        self.assertEqual(self.client.get(self.url).status_code, 200)
        self.assertEqual(self.client.post(self.collect_url).status_code, 302)
        self.bill.refresh_from_db()
        self.assertEqual(self.bill.sample_status, 'Collected')
        self.assertEqual(self.client.get(reverse('pathology_dashboard'),
            HTTP_X_REQUESTED_WITH='XMLHttpRequest').status_code, 403)

    def test_anonymous_users_cannot_collect(self):
        self.client.session.flush()
        self.client.logout()
        self.assertRedirects(self.client.post(self.collect_url), reverse('login'), fetch_redirect_response=False)
        self.bill.refresh_from_db()
        self.assertEqual(self.bill.sample_status, 'Pending')
