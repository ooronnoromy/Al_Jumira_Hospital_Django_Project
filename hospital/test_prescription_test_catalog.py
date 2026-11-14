import json
import re

from django.test import Client, TestCase, override_settings
from django.urls import reverse

from .models import Admin, Service, User, UserPermission


@override_settings(ROOT_URLCONF='pulse_hms.hospital_test_urls')
class PrescriptionTestCatalogTests(TestCase):
    def setUp(self):
        admin = Admin.objects.create(username='test-catalog-admin', password='unused')
        session = self.client.session
        session['user_id'], session['role'] = admin.pk, 'admin'
        session.save()
        self.active = Service.objects.create(name='Active CBC', type='test', price=600)
        self.legacy = Service.objects.create(name='Legacy Urine', type='Test', price=250)
        Service.objects.create(name='Inactive investigation', type='test', price=100, is_active=0)
        Service.objects.create(name='Doctor consultation', type='doctor', price=500)
        self.url = reverse('prescription_test_options')

    def test_available_tests_and_prescription_share_the_same_active_catalog(self):
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertIn('no-store', response['Cache-Control'])
        options = response.json()['tests']
        self.assertEqual([item['name'] for item in options], ['Active CBC', 'Legacy Urine'])
        prescription = self.client.get(reverse('doctor_prescription'))
        data = re.search(r'<script id="testsData"[^>]*>(.*?)</script>', prescription.content.decode(), re.S)
        self.assertEqual(json.loads(data.group(1)), options)
        self.assertContains(prescription, 'prescription-test-catalog.js')
        available = self.client.get(reverse('tests'))
        for item in options:
            self.assertContains(available, item['name'])
        self.assertNotContains(available, 'Inactive investigation')
        self.assertNotContains(available, 'Doctor consultation')

    def test_renames_additions_and_deactivation_are_returned_without_cached_names(self):
        self.client.get(self.url)
        self.active.name = 'Renamed CBC'
        self.active.save()
        self.legacy.is_active = 0
        self.legacy.save()
        Service.objects.create(name='New active test', type='test', price=100)
        options = self.client.get(self.url).json()['tests']
        self.assertEqual([item['name'] for item in options], ['New active test', 'Renamed CBC'])
        self.assertEqual(next(item['id'] for item in options if item['name'] == 'Renamed CBC'), self.active.pk)

    def test_catalog_uses_prescription_permission_and_is_read_only(self):
        self.assertEqual(Client().get(self.url).status_code, 302)
        user = User.objects.create(username='test-catalog-staff', password='unused')
        client = Client()
        session = client.session
        session['user_id'], session['role'] = user.pk, 'user'
        session.save()
        self.assertEqual(client.get(self.url, HTTP_X_REQUESTED_WITH='XMLHttpRequest').status_code, 403)
        UserPermission.objects.create(user=user, page_key='doctor_prescription')
        self.assertEqual(client.get(self.url).status_code, 200)
        self.assertEqual(client.post(self.url).status_code, 405)
