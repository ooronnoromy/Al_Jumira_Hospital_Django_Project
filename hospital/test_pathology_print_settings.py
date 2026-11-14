import base64
from io import BytesIO

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, SimpleTestCase, TestCase, override_settings
from django.urls import reverse
from PIL import Image, ImageDraw

from hospital.models import Admin, PathologyPrintSettings, Patient, Service, TestBill, TestBillItem, User
from hospital.signature_images import trim_signature_image_data


class SignaturePrintImageTests(SimpleTestCase):
    def test_visible_signature_has_no_white_or_transparent_padding(self):
        for background in ('white', (0, 0, 0, 0)):
            with self.subTest(background=background):
                image = Image.new('RGBA', (300, 160), background)
                ImageDraw.Draw(image).rectangle((80, 40, 179, 69), fill='black')
                output = BytesIO()
                image.save(output, format='PNG')
                data = 'data:image/png;base64,' + base64.b64encode(output.getvalue()).decode('ascii')
                trimmed = trim_signature_image_data(data)
                with Image.open(BytesIO(base64.b64decode(trimmed.split(',', 1)[1]))) as result:
                    self.assertEqual(result.size, (100, 30))
                self.assertEqual(trim_signature_image_data(trimmed), trimmed)

    def test_missing_or_invalid_image_does_not_break_report(self):
        self.assertEqual(trim_signature_image_data(''), '')
        invalid = 'data:image/png;base64,not-an-image'
        self.assertEqual(trim_signature_image_data(invalid), invalid)


@override_settings(ROOT_URLCONF='pulse_hms.hospital_test_urls')
class PathologyPrintSettingsTests(TestCase):
    def setUp(self):
        admin = Admin.objects.create(username='print-settings-admin', password='unused')
        self.login(self.client, admin, 'admin')
        self.url = reverse('pathology_print_settings')

    def login(self, client, account, role):
        session = client.session
        session['user_id'], session['role'] = account.pk, role
        session.save()

    def data(self, **changes):
        return {'left_name': 'Momina Akter', 'left_designation': 'Medical Technologist (Lab)',
                'left_details': 'AL-JUMIRA HOSPITAL', 'right_name': 'Prof. Dr. M. A. KHAN',
                'right_designation': 'MBBS, M Phil (Bio), Fellow (WHO)',
                'right_details': 'EX - Principal & Director\nTangail Medical College & Hospital\nConsultant Pathologist In-Charge\nAL-JUMIRA HOSPITAL',
                **changes}

    def image(self):
        output = BytesIO()
        Image.new('RGBA', (180, 60), (0, 0, 0, 0)).save(output, format='PNG')
        return SimpleUploadedFile('sign.png', output.getvalue(), content_type='image/png')

    def report_url(self):
        patient = Patient.objects.create(name='Print Patient', age=30, gender='Female')
        service = Service.objects.create(name='ABO', type='test', price=100)
        bill = TestBill.objects.create(patient=patient, invoice_no='TB-SIGN-SETTINGS', created_at='2026-11-14')
        item = TestBillItem.objects.create(test_bill=bill, service=service, test_name='ABO', price=100, result_value='A+')
        return reverse('pathology_result_print', args=[item.pk]) + '?preview=1'

    def test_administration_section_and_default_report_do_not_write_settings_on_get(self):
        administration = self.client.get(reverse('admin_portal'))
        self.assertContains(administration, self.url)
        self.assertNotContains(administration, 'id="pathologyPrintForm"')
        response = self.client.get(self.url)
        self.assertContains(response, 'Back to Administration')
        self.assertContains(response, 'Pathology report print')
        self.assertContains(response, 'Left signatory')
        self.assertContains(response, 'Right signatory')
        self.assertContains(response, 'Print preview')
        self.assertContains(response, 'enctype="multipart/form-data"')
        self.assertFalse(PathologyPrintSettings.objects.exists())
        response = self.client.get(self.report_url())
        self.assertContains(response, 'Authorized Signatory')
        self.assertContains(response, 'pathology-signatories.css')
        self.assertIn('no-store', response['Cache-Control'])
        self.assertFalse(PathologyPrintSettings.objects.exists())

    def test_save_updates_both_report_blocks_and_keeps_multiline_details(self):
        response = self.client.post(self.url, self.data(left_image=self.image(), right_image=self.image()))
        self.assertEqual(response.status_code, 302)
        self.assertIn('#pathology-print-settings', response.url)
        settings = PathologyPrintSettings.objects.get(pk=1)
        self.assertEqual(settings.left_name, 'Momina Akter')
        self.assertTrue(settings.left_signature_data.startswith('data:image/png;base64,'))
        self.assertEqual(len(settings.right_details.splitlines()), 4)
        response = self.client.get(self.report_url())
        for text in ('Momina Akter', 'Medical Technologist (Lab)', 'Prof. Dr. M. A. KHAN',
                     'MBBS, M Phil (Bio), Fellow (WHO)', 'Tangail Medical College &amp; Hospital',
                     'Consultant Pathologist In-Charge', 'data-signatory="left"', 'data-signatory="right"'):
            self.assertContains(response, text)
        self.assertContains(response, settings.left_signature_data, count=2)
        self.assertNotContains(response, 'Authorized Signatory')

    def test_reopening_a_report_uses_the_latest_saved_signatories(self):
        url = self.report_url()
        self.client.post(self.url, self.data())
        self.assertContains(self.client.get(url), 'Momina Akter')
        self.client.post(self.url, self.data(left_name='Updated lab signatory', right_name='Updated pathologist'))
        response = self.client.get(url)
        self.assertContains(response, 'Updated lab signatory')
        self.assertContains(response, 'Updated pathologist')
        self.assertNotContains(response, 'Momina Akter')
        self.assertIn('no-store', response['Cache-Control'])

    def test_edit_preserves_images_and_clear_removes_only_selected_image(self):
        self.client.post(self.url, self.data(left_image=self.image(), right_image=self.image()))
        original = PathologyPrintSettings.objects.get().right_signature_data
        self.client.post(self.url, self.data(left_name='Updated name'))
        self.assertEqual(PathologyPrintSettings.objects.count(), 1)
        self.assertTrue(PathologyPrintSettings.objects.get().left_signature_data)
        self.client.post(self.url, self.data(clear_left_image='on', left_name='', left_details='', left_designation=''))
        settings = PathologyPrintSettings.objects.get()
        self.assertEqual(settings.left_signature_data, '')
        self.assertEqual(settings.left_name, '')
        self.assertEqual(settings.right_signature_data, original)

    def test_invalid_input_does_not_change_saved_settings(self):
        self.client.post(self.url, self.data())
        response = self.client.post(self.url, self.data(right_details='Line\n' * 11))
        self.assertContains(response, 'Use up to 10 additional lines', status_code=400)
        response = self.client.post(self.url, self.data(left_image=SimpleUploadedFile('bad.png', b'invalid')))
        self.assertEqual(response.status_code, 400)
        self.assertEqual(PathologyPrintSettings.objects.get().right_details, self.data()['right_details'])
        self.assertEqual(PathologyPrintSettings.objects.count(), 1)

    def test_settings_are_admin_only_and_require_csrf(self):
        staff = User.objects.create(username='print-settings-staff', password='unused')
        client = Client()
        self.login(client, staff, 'user')
        self.assertIn(client.post(self.url, self.data()).status_code, (302, 403))
        self.assertEqual(Client().post(self.url, self.data()).status_code, 302)
        csrf_client = Client(enforce_csrf_checks=True)
        admin = Admin.objects.get(username='print-settings-admin')
        self.login(csrf_client, admin, 'admin')
        self.assertEqual(csrf_client.post(self.url, self.data()).status_code, 403)
        self.assertFalse(PathologyPrintSettings.objects.exists())

    def test_report_escapes_admin_supplied_text(self):
        self.client.post(self.url, self.data(left_name='<script>alert(1)</script>'))
        response = self.client.get(self.report_url())
        self.assertContains(response, '&lt;script&gt;alert(1)&lt;/script&gt;')
        self.assertNotContains(response, '<script>alert(1)</script>')
