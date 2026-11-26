"""One-click print frames must be allowed in production (X-Frame-Options DENY).

static/one-click-print.js loads a print document in a hidden same-origin frame with
?auto_print=1. A service worker that re-fetches navigations sends Sec-Fetch-Dest: empty, so
the frame cannot be recognised by that header; before this rule production answered DENY and
Chrome showed a grey "sad page" instead of the print dialog on the first print.
"""
from django.test import TestCase, override_settings
from django.urls import reverse

from .models import Admin, Admission, DischargeBill, Patient


@override_settings(ROOT_URLCONF='pulse_hms.hospital_test_urls', X_FRAME_OPTIONS='DENY')
class PrintFramePolicyTests(TestCase):
    def setUp(self):
        admin = Admin.objects.create(username='print-frame-admin', password='unused')
        session = self.client.session
        session['user_id'], session['role'] = admin.pk, 'admin'
        session.save()
        patient = Patient.objects.create(name='Frame Patient', age=30, gender='Female', phone='01700000001',
                                         daily_patient_id=1, created_at='2026-11-20 09:00:00')
        admission = Admission.objects.create(patient=patient, admission_date='2026-11-20',
                                             created_at='2026-11-20 10:00:00')
        bill = DischargeBill.objects.create(patient=patient, admission=admission, bill_no='FRAME-1',
                                            gross_amount=100, paid_amount=100, due_amount=0,
                                            created_at='2026-11-21 10:00:00', updated_at='2026-11-21 10:00:00')
        self.url = reverse('saved_discharge_bill_print', args=[bill.pk])

    def test_one_click_print_frame_is_same_origin_frameable_without_fetch_metadata(self):
        response = self.client.get(self.url, {'return_to': 'list', 'auto_print': '1'}, HTTP_SEC_FETCH_DEST='empty')
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'FRAME-1')
        self.assertEqual(response.headers['X-Frame-Options'], 'SAMEORIGIN')
        self.assertTrue(response.headers['Content-Security-Policy'].startswith("frame-ancestors 'self'"))

    def test_ordinary_load_keeps_deny(self):
        self.assertEqual(self.client.get(self.url, {'return_to': 'list'}).headers['X-Frame-Options'], 'DENY')

    def test_signed_out_print_frame_keeps_deny(self):
        self.client.session.flush()
        self.client.cookies.clear()
        response = self.client.get(self.url, {'auto_print': '1'})
        self.assertEqual(response.headers['X-Frame-Options'], 'DENY')
