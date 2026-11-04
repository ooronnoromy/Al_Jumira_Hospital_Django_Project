from unittest.mock import patch

from django.test import TestCase, override_settings
from django.urls import reverse

from hospital.models import Admin, Patient, Service, TestBill, TestBillItem


@override_settings(ROOT_URLCONF='pulse_hms.hospital_test_urls')
class PathologyResultDesignTests(TestCase):
    def setUp(self):
        admin = Admin.objects.create(username='result-design', password='unused')
        session = self.client.session
        session['user_id'], session['role'] = admin.pk, 'admin'
        session.save()
        self.patient = Patient.objects.create(name='Example Patient', age=30, gender='Female',
                                              phone='01000000000', created_at='2026-10-30 10:00:00')
        self.service = Service.objects.create(name='ABO', type='test', price=100,
                                              reference_ranges='A+, A-, B+, B-, AB+, AB-, O+, O-',
                                              test_category='Blood Grouping')
        self.bill = TestBill.objects.create(patient=self.patient, invoice_no='TB-RESULT-DESIGN',
                                           created_at='2026-10-30 16:15:00', sample_status='Collected',
                                           doctor_name='Dr. Example', delivery_time='17:00')
        self.item = TestBillItem.objects.create(test_bill=self.bill, service=self.service,
                                               test_name='ABO', price=100)

    @patch('hospital.legacy_views.current_calendar_date_text', return_value='2026-10-30')
    def test_three_step_layout_uses_recorded_data_and_named_routes(self, _date):
        response = self.client.get(reverse('pathology_dashboard'))
        self.assertEqual(response.status_code, 200)
        for label in ('Daily Patients', 'Patient Details &amp; Tests', 'Test Value Entry',
                      'Report Workflow Status', 'Reference Range / Normal Value', 'Save Value',
                      'Blood Grouping', 'A+, A-, B+',
                      'css/pathology-result-workspace.css', 'pathology-result-workspace.js',
                      'data-workspace-page="pathology_dashboard"', 'data-workspace-layout="full-width"'):
            self.assertContains(response, label)
        self.assertNotContains(response, 'Daily result progress')
        self.assertNotContains(response, 'results saved')
        self.assertContains(response, f'data-action="{reverse("save_pathology_result", args=[self.item.pk])}"')
        self.assertContains(response, f'data-print-url="{reverse("pathology_result_print", args=[self.item.pk])}"')

    def test_save_value_returns_to_selected_result_without_opening_report(self):
        response = self.client.post(reverse('save_pathology_result', args=[self.item.pk]), {
            'result_value': 'A positive (A+)', 'result_note': 'Reviewed',
            'selected_date': '2026-10-30', 'result_action': 'save',
        })
        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse('pathology_dashboard'), response.url)
        self.assertIn(f'selected_item={self.item.pk}', response.url)
        self.item.refresh_from_db()
        self.assertEqual(self.item.result_value, 'A positive (A+)')
        self.assertEqual(self.item.result_note, 'Reviewed')
        self.assertEqual(self.item.result_updated_by, 'result-design')

    def test_save_and_print_keeps_report_redirect_and_saved_result_protection(self):
        url = reverse('save_pathology_result', args=[self.item.pk])
        response = self.client.post(url, {'result_value': 'A positive', 'result_action': 'print'})
        self.assertEqual(response.url, reverse('pathology_result_print', args=[self.item.pk]))
        self.client.post(url, {'result_value': 'Changed value', 'result_action': 'save'})
        self.item.refresh_from_db()
        self.assertEqual(self.item.result_value, 'A positive')

    def test_empty_date_and_embedded_workspace_render_cleanly(self):
        response = self.client.get(reverse('pathology_dashboard'), {'date': '2026-10-31', '_workspace': 'content'})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'No pathology patients found for this date.')
        self.assertNotContains(response, 'data-patient="Example Patient"')
        self.assertNotContains(response, 'id="ws-sidebar"')
        self.assertContains(response, 'data-workspace-page="pathology_dashboard"')

    def test_live_request_includes_new_tests_sample_status_and_results(self):
        params = {'date': '2026-10-30', '_workspace': 'content'}
        response = self.client.get(reverse('pathology_dashboard'), params)
        self.assertContains(response, 'data-patient-live="pathology"')
        self.assertContains(response, 'patient-live-updates.js')
        new_item = TestBillItem.objects.create(test_bill=self.bill, test_name='Live added test', price=50)
        TestBill.objects.filter(pk=self.bill.pk).update(sample_status='Delivered')
        TestBillItem.objects.filter(pk=self.item.pk).update(result_value='A positive')
        response = self.client.get(reverse('pathology_dashboard'), params,
                                   HTTP_X_REQUESTED_WITH='XMLHttpRequest')
        self.assertContains(response, f'data-item-id="{new_item.pk}"')
        self.assertContains(response, 'data-status="Delivered"')
        self.assertContains(response, 'data-result="A positive"')
        self.assertNotContains(response, 'id="ws-sidebar"')
