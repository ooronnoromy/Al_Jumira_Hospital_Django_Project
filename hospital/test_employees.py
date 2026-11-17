from io import BytesIO
from unittest.mock import patch

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from PIL import Image

from hospital.models import Admin, Employee, User


@override_settings(ROOT_URLCONF='pulse_hms.hospital_test_urls')
class EmployeeProfileTests(TestCase):
    def setUp(self):
        admin = Admin.objects.create(username='employee-admin', password='unused')
        session = self.client.session
        session['user_id'], session['role'] = admin.pk, 'admin'
        session.save()
        self.payload = dict(full_name='Ayesha Akter', designation='Senior Nurse', department='Nursing',
                            phone='01712345678', joining_date='2026-01-01', employment_type='full_time',
                            status='active', emergency_name='Family contact', emergency_phone='01812345678')

    def create(self, **extra):
        return Employee.objects.create(**{**self.payload, **extra})

    def test_sidebar_order_and_active_state_for_directory_and_profiles(self):
        employee = self.create()
        for endpoint, args in [('employee_details', []), ('employee_create', []),
                               ('employee_profile', [employee.pk]), ('employee_edit', [employee.pk])]:
            response = self.client.get(reverse(endpoint, args=args), HTTP_SEC_FETCH_DEST='document')
            self.assertEqual(response.status_code, 200)
            html = response.content.decode()
            self.assertIn('data-workspace-group="administration"', html)
            self.assertLess(html.index('<span>Pathology Print Settings</span>'), html.index('<span>Employee Details</span>'))
            self.assertIn('class="ws-nav-link active" href="' + reverse('employee_details') + '?workspace=administration"', html)

    def test_create_edit_and_view_complete_profile(self):
        data = {**self.payload, 'qualifications': 'Diploma in Nursing', 'address': 'Tangail',
                'national_id': 'NID-123', 'notes': '<script>alert(1)</script>'}
        response = self.client.post(reverse('employee_create'), data)
        employee = Employee.objects.get()
        self.assertRedirects(response, reverse('employee_profile', args=[employee.pk]) + '?saved=1', fetch_redirect_response=False)
        profile = self.client.get(response.url)
        self.assertContains(profile, employee.employee_code)
        self.assertContains(profile, 'Diploma in Nursing')
        self.assertContains(profile, 'NID-123')
        self.assertContains(profile, '&lt;script&gt;alert(1)&lt;/script&gt;')
        self.assertNotContains(profile, '<script>alert(1)</script>')
        self.assertIn('no-store', profile['Cache-Control'])
        response = self.client.post(reverse('employee_edit', args=[employee.pk]), {**data, 'status': 'leave'})
        self.assertEqual(response.status_code, 302)
        employee.refresh_from_db()
        self.assertEqual(employee.status, 'leave')
        self.assertEqual(Employee.objects.count(), 1)

    def test_invalid_data_keeps_form_values_without_saving(self):
        response = self.client.post(reverse('employee_create'), {**self.payload, 'phone': 'invalid',
                                    'date_of_birth': '2030-01-01', 'email': 'invalid'})
        self.assertEqual(response.status_code, 400)
        self.assertContains(response, 'Please correct the highlighted fields.', status_code=400)
        self.assertContains(response, 'Ayesha Akter', status_code=400)
        self.assertEqual(Employee.objects.count(), 0)

    def test_uploaded_photo_is_saved_preserved_and_removed(self):
        output = BytesIO()
        Image.new('RGB', (640, 480), 'blue').save(output, format='PNG')
        data = {**self.payload, 'photo': SimpleUploadedFile('profile.png', output.getvalue(), content_type='image/png')}
        self.assertEqual(self.client.post(reverse('employee_create'), data).status_code, 302)
        employee = Employee.objects.get()
        self.assertTrue(employee.photo_data.startswith('data:image/jpeg;base64,'))
        original = employee.photo_data
        url = reverse('employee_edit', args=[employee.pk])
        self.client.post(url, self.payload)
        employee.refresh_from_db()
        self.assertEqual(employee.photo_data, original)
        self.client.post(url, {**self.payload, 'remove_photo': 'on'})
        employee.refresh_from_db()
        self.assertEqual(employee.photo_data, '')

    def test_invalid_upload_does_not_create_an_employee(self):
        response = self.client.post(reverse('employee_create'), {**self.payload,
            'photo': SimpleUploadedFile('fake.png', b'not an image', content_type='image/png')})
        self.assertEqual(response.status_code, 400)
        self.assertFalse(Employee.objects.exists())

    def test_search_filters_and_pagination(self):
        first = self.create()
        self.create(full_name='Karim Ahmed', department='Reception', status='leave')
        url = reverse('employee_details')
        response = self.client.get(url, {'q': first.employee_code})
        self.assertContains(response, 'Ayesha Akter')
        self.assertNotContains(response, 'Karim Ahmed')
        response = self.client.get(url, {'department': 'Reception', 'status': 'leave'})
        self.assertContains(response, 'Karim Ahmed')
        self.assertNotContains(response, 'Ayesha Akter')
        for i in range(16):
            self.create(full_name=f'Nurse {i:02d}')
        response = self.client.get(url, {'department': 'Nursing', 'page': 2})
        self.assertContains(response, 'Page 2 of 2')
        self.assertContains(response, 'department=Nursing')

    def test_unauthorized_requests_and_csrf_cannot_read_or_change_profiles(self):
        employee = self.create()
        user = User.objects.create(username='employee-staff', password='unused')
        staff = Client()
        session = staff.session
        session['user_id'], session['role'] = user.pk, 'user'
        session.save()
        for client in (Client(), staff):
            for endpoint, args in [('employee_details', []), ('employee_create', []),
                                   ('employee_profile', [employee.pk]), ('employee_edit', [employee.pk])]:
                url = reverse(endpoint, args=args)
                self.assertEqual(client.get(url).status_code, 403)
                self.assertEqual(client.post(url, self.payload).status_code, 403)
        secure = Client(enforce_csrf_checks=True)
        secure.cookies = self.client.cookies
        self.assertEqual(secure.post(reverse('employee_create'), self.payload).status_code, 403)
        self.assertEqual(Employee.objects.count(), 1)

    def test_audit_failure_rolls_back_new_profile(self):
        with patch('hospital.legacy_views.add_system_log', side_effect=RuntimeError('audit failure')):
            with self.assertRaises(RuntimeError):
                self.client.post(reverse('employee_create'), self.payload)
        self.assertEqual(Employee.objects.count(), 0)

    def test_empty_directory_and_missing_profile(self):
        self.assertContains(self.client.get(reverse('employee_details')), 'Your employee directory starts here')
        self.assertEqual(self.client.get(reverse('employee_profile', args=[999])).status_code, 404)
        form = self.client.get(reverse('employee_create'))
        self.assertContains(form, 'name="full_name"')
        self.assertContains(form, 'enctype="multipart/form-data"')
        self.assertNotContains(form, '&lt;input')
