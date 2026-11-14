from io import BytesIO

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from PIL import Image

from hospital.models import Admin, Doctor, DoctorPrescription, DoctorSignature, Patient, User, UserPermission


@override_settings(ROOT_URLCONF='pulse_hms.hospital_test_urls')
class DoctorSignTests(TestCase):
    def setUp(self):
        admin = Admin.objects.create(username='sign-admin', password='unused')
        self.login(self.client, admin, 'admin')
        self.doctor = Doctor.objects.create(name='Dr. Sign', department='Medicine', experience=5)
        self.other = Doctor.objects.create(name='Dr. Other', department='Surgery', experience=2)
        self.url = reverse('prescription_doctor_sign')
        self.save_url = reverse('save_prescription_doctor_sign')
        self.remove_url = reverse('remove_prescription_doctor_sign')

    def login(self, client, account, role):
        session = client.session
        session['user_id'], session['role'] = account.pk, role
        session.save()

    def image(self, size=(180, 60)):
        data = BytesIO()
        Image.new('RGBA', size, (0, 0, 0, 0)).save(data, format='PNG')
        return SimpleUploadedFile('signature.png', data.getvalue(), content_type='image/png')

    def save(self):
        return self.client.post(self.save_url, {'doctor': self.doctor.pk, 'image': self.image()})

    def test_sidebar_page_and_empty_states(self):
        response = self.client.get(self.url)
        self.assertContains(response, '<h1>Doctor Sign</h1>')
        self.assertContains(response, 'prescription-medicines.css')
        self.assertContains(response, 'Dr. Sign')
        self.assertContains(response, 'Signature missing', count=2)
        self.assertContains(response, 'aria-current="page"><i class="fas fa-signature"')
        self.assertContains(self.client.get(reverse('prescription_medicines')), self.url)

    def test_upload_replace_remove_and_filter(self):
        self.assertRedirects(self.save(), self.url + '?notice=saved', fetch_redirect_response=False)
        signature = DoctorSignature.objects.get(doctor=self.doctor)
        self.assertTrue(signature.image_data.startswith('data:image/png;base64,'))
        self.assertEqual(self.save().status_code, 302)
        self.assertEqual(DoctorSignature.objects.count(), 1)
        response = self.client.get(self.url, {'status': 'ready'})
        self.assertContains(response, 'Dr. Sign')
        self.assertNotContains(response, '<strong>Dr. Other</strong>')
        response = self.client.get(self.url, {'status': 'missing'})
        self.assertNotContains(response, '<strong>Dr. Sign</strong>')
        self.assertContains(response, '<strong>Dr. Other</strong>')
        response = self.client.get(self.url, {'q': 'Surgery'})
        self.assertContains(response, '<strong>Dr. Other</strong>')
        self.assertNotContains(response, '<strong>Dr. Sign</strong>')
        self.assertEqual(self.client.post(self.remove_url, {'doctor_id': self.doctor.pk}).status_code, 302)
        self.assertFalse(DoctorSignature.objects.exists())

    def test_invalid_files_do_not_replace_a_saved_signature(self):
        self.save()
        original = DoctorSignature.objects.get().image_data
        bad = SimpleUploadedFile('signature.png', b'not an image', content_type='image/png')
        response = self.client.post(self.save_url, {'doctor': self.doctor.pk, 'image': bad})
        self.assertEqual(response.status_code, 400)
        self.assertContains(response, 'data-open', status_code=400)
        response = self.client.post(self.save_url, {'doctor': self.doctor.pk, 'image': self.image((4097, 1))})
        self.assertContains(response, '4096', status_code=400)
        self.assertEqual(DoctorSignature.objects.get().image_data, original)
        self.assertEqual(self.client.post(self.save_url, {'doctor': 999999, 'image': self.image()}).status_code, 400)
        self.assertEqual(self.client.post(self.remove_url, {'doctor_id': 'invalid'}).status_code, 404)

    def test_permissions_post_only_and_csrf(self):
        clerk = User.objects.create(username='sign-clerk', password='unused')
        UserPermission.objects.create(user=clerk, page_key='doctor_prescription_list')
        client = Client()
        self.login(client, clerk, 'user')
        for url in (self.url, self.save_url, self.remove_url):
            response = client.get(url, HTTP_X_REQUESTED_WITH='XMLHttpRequest') if url == self.url else client.post(url, {}, HTTP_X_REQUESTED_WITH='XMLHttpRequest')
            self.assertEqual(response.status_code, 403)
        UserPermission.objects.create(user=clerk, page_key='doctor_prescription')
        self.assertEqual(client.get(self.url).status_code, 200)
        for url in (self.save_url, self.remove_url):
            self.assertEqual(self.client.get(url).status_code, 405)
        csrf_client = Client(enforce_csrf_checks=True)
        self.login(csrf_client, clerk, 'user')
        self.assertEqual(csrf_client.post(self.save_url, {}).status_code, 403)
        self.assertEqual(Client().get(self.url).status_code, 302)

    def test_saved_and_preview_printouts_use_the_selected_doctor_signature(self):
        self.save()
        patient = Patient.objects.create(name='Sign Patient', age=30, gender='Female')
        record = DoctorPrescription.objects.create(patient=patient, doctor=self.doctor,
            prescription_no='SIGN-1', prescription_date='2026-11-14', created_at='2026-11-14 10:00:00')
        response = self.client.get(reverse('saved_doctor_prescription', args=[record.pk]))
        self.assertContains(response, 'class="doctor-signature-image"')
        self.assertContains(response, DoctorSignature.objects.get().image_data)
        response = self.client.get(reverse('doctor_prescription_print'), {'doctor_id': self.doctor.pk})
        self.assertContains(response, 'class="doctor-signature-image"')
        response = self.client.get(reverse('doctor_prescription_print'), {'doctor_id': self.other.pk})
        self.assertNotContains(response, 'class="doctor-signature-image"')
