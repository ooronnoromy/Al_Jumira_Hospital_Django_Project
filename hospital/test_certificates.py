from django.test import Client, TestCase, override_settings
from django.urls import reverse
from .models import Admin, Certificate, User, UserPermission


@override_settings(ROOT_URLCONF='pulse_hms.urls')
class CertificateTests(TestCase):
    def setUp(self):
        admin=Admin.objects.create(username='certificate-admin',password='unused')
        session=self.client.session
        session['user_id'],session['role']=admin.pk,'admin'
        session.save()

    def values(self, kind):
        return dict(type=kind, issued_date='2026-11-14', patient_name='Example Patient',
                    age='30 years', gender='Female',
                    document_text='This is the text entered by the hospital.\n\nSecond paragraph with advice and dates.')

    def test_sidebar_order_and_all_five_templates(self):
        response=self.client.get(reverse('certificates'))
        self.assertEqual(response.status_code,200)
        html=response.content.decode()
        self.assertLess(html.index('<span>View Tests</span>'),html.index('<span>Certificates</span>'))
        for kind in ('birth','fitness','sick_leave','medical','referral'):
            self.assertEqual(self.client.get(reverse('certificates'),{'type':kind}).status_code,200)
            response=self.client.get(reverse('certificate_demo',args=[kind]))
            self.assertContains(response,'DEMO')
            self.assertContains(response,'Al-Jumira Hospital logo')
            self.assertIn('no-store',response['Cache-Control'])
        self.assertFalse(Certificate.objects.exists())

    def test_generate_save_review_and_print_every_document(self):
        for kind in ('birth','fitness','sick_leave','medical','referral'):
            with self.subTest(kind=kind):
                response=self.client.post(reverse('certificates'),self.values(kind))
                self.assertEqual(response.status_code,302)
                record=Certificate.objects.filter(document_type=kind).get()
                self.assertEqual(record.created_by,'certificate-admin')
                self.assertEqual(record.details['document_text'], self.values(kind)['document_text'])
                self.assertContains(self.client.get(response.url),record.certificate_number)
                printed=self.client.get(reverse('certificate_print',args=[record.pk]))
                self.assertContains(printed,'data-auto-print')
                self.assertContains(printed,'Example Patient')
                self.assertContains(printed, self.values(kind)['document_text'])
                self.assertContains(printed, '30 years')
                self.assertContains(printed, 'Female')
                self.assertContains(printed, 'Authorized signatory')
                self.assertNotContains(printed,'DEMO - NOT ISSUED')
                self.assertIn('no-store',printed['Cache-Control'])
        self.assertEqual(Certificate.objects.count(),5)
        self.assertContains(self.client.get(reverse('certificates'),{'q':'AJH-C-000001'}),'AJH-C-000001')

    def test_only_five_fields_are_required_for_every_type(self):
        from .certificates import CertificateForm
        for kind in ('birth', 'fitness', 'sick_leave', 'medical', 'referral'):
            form = CertificateForm(kind, self.values(kind))
            self.assertEqual(set(form.fields), {'patient_name', 'issued_date', 'age', 'gender', 'document_text'})
            self.assertTrue(form.is_valid(), form.errors)

    def test_invalid_or_missing_fields_do_not_create_certificates(self):
        for field in ('patient_name', 'issued_date', 'age', 'gender', 'document_text'):
            data = self.values('medical'); data[field] = ''
            self.assertContains(self.client.post(reverse('certificates'), data), 'This field is required')
        data = self.values('medical'); data['issued_date'] = 'invalid-date'
        self.assertContains(self.client.post(reverse('certificates'), data), 'Enter a valid date')
        data = self.values('medical'); data['document_text'] = 'x' * 12001
        self.assertContains(self.client.post(reverse('certificates'), data), 'at most 12000 characters')
        self.assertFalse(Certificate.objects.exists())

    def test_long_document_and_embedded_preview(self):
        data = self.values('sick_leave')
        data['document_text'] = ('Long paragraph of leave advice. ' * 100) + '\n\nFinal paragraph.'
        response = self.client.post(reverse('certificates'), data)
        self.assertContains(self.client.get(response.url), data['document_text'])
        preview = self.client.get(reverse('certificate_demo', args=['sick_leave']), {'embedded': '1'})
        self.assertContains(preview, 'certificate-embedded-sample')
        self.assertNotContains(preview, '<nav class="certificate-print-actions"')
        self.assertFalse(Certificate.objects.exclude(document_type='sick_leave').exists())

    def test_existing_structured_documents_still_open(self):
        Certificate.objects.create(document_type='birth', patient_name='Existing Baby',
            issued_date='2026-11-14', created_by='admin',
            details={'patient_name': 'Existing Baby', 'birth_date': '2026-11-13', 'mother_name': 'Existing Mother'})
        record = Certificate.objects.get()
        response = self.client.get(reverse('certificate_detail', args=[record.pk]))
        self.assertContains(response, 'Existing Baby')
        self.assertContains(response, 'Existing Mother')

    def test_samples_and_form_escape_user_text(self):
        data=self.values('medical');data['document_text']='<script>alert(1)</script>'
        response=self.client.post(reverse('certificates'),data)
        page=self.client.get(response.url)
        self.assertContains(page,'&lt;script&gt;alert(1)&lt;/script&gt;')
        self.assertNotContains(page,'<script>alert(1)</script>')

    def test_staff_needs_page_and_separate_print_permission(self):
        self.client.post(reverse('certificates'),self.values('birth'))
        record=Certificate.objects.get()
        staff=User.objects.create(username='certificate-staff',password='unused')
        client=Client();session=client.session;session['user_id'],session['role']=staff.pk,'user';session.save()
        UserPermission.objects.create(user=staff,page_key='tests')
        self.assertEqual(client.get(reverse('certificates')).status_code,302)
        UserPermission.objects.create(user=staff,page_key='certificates')
        self.assertEqual(client.get(reverse('certificates')).status_code,200)
        self.assertEqual(client.get(reverse('certificate_print',args=[record.pk])).status_code,403)
        UserPermission.objects.create(user=staff,page_key='certificates_print')
        self.assertEqual(client.get(reverse('certificate_print',args=[record.pk])).status_code,200)

    def test_guests_unknown_types_missing_records_and_csrf(self):
        self.assertEqual(Client().get(reverse('certificates')).status_code,302)
        self.assertEqual(self.client.get(reverse('certificates'),{'type':'unknown'}).status_code,404)
        self.assertEqual(self.client.get(reverse('certificate_detail',args=[99999])).status_code,404)
        secure=Client(enforce_csrf_checks=True)
        session=secure.session;session['user_id'],session['role']=self.client.session['user_id'],'admin';session.save()
        rejected = secure.post(reverse('certificates'), self.values('birth'))
        self.assertEqual(rejected.status_code, 302)
        self.assertIn('security+token+expired', rejected.url)
        self.assertFalse(Certificate.objects.exists())
        secure.get(reverse('certificates'))
        data = self.values('birth')
        data['csrfmiddlewaretoken'] = secure.cookies['csrftoken'].value
        self.assertEqual(secure.post(reverse('certificates'), data).status_code, 302)
        self.assertEqual(Certificate.objects.count(), 1)
