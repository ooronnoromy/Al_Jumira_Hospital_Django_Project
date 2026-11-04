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
        self.assertContains(response, f'href="{self.url}" aria-current="page"')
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
        self.assertContains(pathology, f'{self.url}?date=2026-11-04')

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

    def test_pathology_permission_controls_page_and_collection(self):
        user = User.objects.create(username='lab-staff', password='unused')
        self.sign_in(user, 'user')
        headers = {'HTTP_X_REQUESTED_WITH': 'XMLHttpRequest'}
        self.assertEqual(self.client.get(self.url, **headers).status_code, 403)
        self.assertEqual(self.client.post(self.collect_url, **headers).status_code, 403)
        self.bill.refresh_from_db()
        self.assertEqual(self.bill.sample_status, 'Pending')
        UserPermission.objects.create(user=user, page_key='pathology_dashboard')
        self.assertEqual(self.client.get(self.url, {'date': '2026-11-04'}).status_code, 200)
        self.assertEqual(self.client.post(self.collect_url).status_code, 302)
        self.bill.refresh_from_db()
        self.assertEqual(self.bill.sample_status, 'Collected')

    def test_anonymous_users_cannot_collect(self):
        self.client.session.flush()
        self.client.logout()
        self.assertRedirects(self.client.post(self.collect_url), reverse('login'), fetch_redirect_response=False)
        self.bill.refresh_from_db()
        self.assertEqual(self.bill.sample_status, 'Pending')
