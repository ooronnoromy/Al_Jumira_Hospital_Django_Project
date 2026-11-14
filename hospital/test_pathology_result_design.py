from unittest.mock import patch

from django.test import TestCase, override_settings
from django.urls import reverse

from hospital.models import Admin, Patient, Service, TestBill, TestBillItem


@override_settings(ROOT_URLCONF='pulse_hms.hospital_test_urls')
class PathologyResultDesignTests(TestCase):
    def test_report_barcode_uses_the_actual_lab_number(self):
        response = self.client.get(reverse('pathology_result_print', args=[self.item.pk]), {'preview': '1'})
        self.assertContains(response, 'data:image/svg+xml;base64,')
        self.assertContains(response, 'alt="Barcode for lab TB-RESULT-DESIGN"')
        self.assertContains(response, '<figcaption>TB-RESULT-DESIGN</figcaption>')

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

    def test_print_dialog_records_count_actor_and_time_without_changing_result(self):
        TestBillItem.objects.filter(pk=self.item.pk).update(result_value='B+')
        url = reverse('pathology_result_print', args=[self.item.pk])
        self.assertEqual(self.client.get(url).status_code, 200)
        self.item.refresh_from_db()
        self.assertEqual(self.item.result_print_count, 0)
        for count in (1, 2):
            response = self.client.post(url)
            self.assertEqual(response.status_code, 200)
            self.assertTrue(response.json()['printed'])
            self.item.refresh_from_db()
            self.assertEqual(self.item.result_print_count, count)
            self.assertEqual(self.item.result_printed_by, 'result-design')
            self.assertTrue(self.item.result_printed_at)
            self.assertEqual(self.item.result_value, 'B+')
        response = self.client.get(reverse('pathology_dashboard'), {'date': '2026-10-30'})
        self.assertContains(response, 'data-print-count="2"')
        self.assertContains(response, 'data-printed-by="result-design"')

    def test_pending_or_missing_results_cannot_be_marked_printed(self):
        for item_id in (self.item.pk, self.item.pk + 1000):
            response = self.client.post(reverse('pathology_result_print', args=[item_id]))
            self.assertEqual(response.status_code, 400)
        self.item.refresh_from_db()
        self.assertEqual(self.item.result_print_count, 0)

    def test_reports_show_print_status_and_saved_print_details(self):
        url = reverse('patient_reports')
        params = {'date': '2026-10-30'}
        response = self.client.get(url, params)
        self.assertContains(response, '<th>Print Status</th>')
        self.assertContains(response, 'Not Printed')
        self.assertNotContains(response, 'Printed (1)')
        TestBillItem.objects.filter(pk=self.item.pk).update(result_value='A+')
        self.client.post(reverse('pathology_result_print', args=[self.item.pk]))
        self.item.refresh_from_db()
        response = self.client.get(url, params)
        self.assertContains(response, 'Printed (1)')
        self.assertContains(response, 'data-print-count="1"')
        self.assertContains(response, f'data-printed-at="{self.item.result_printed_at}"')
        self.assertContains(response, 'data-printed-by="result-design"')
        self.assertContains(response, 'Last printed:')
        self.assertContains(response, f'data-item-id="{self.item.pk}"')

    def test_reports_eye_opens_preview_without_printing_and_has_no_edit_action(self):
        url = reverse('pathology_result_print', args=[self.item.pk])
        response = self.client.get(reverse('patient_reports'), {'date': '2026-10-30'})
        self.assertContains(response, f'href="{url}?preview=1"')
        self.assertContains(response, 'aria-label="View ABO report"')
        self.assertNotContains(response, 'fa-pen-to-square')
        preview = self.client.get(url, {'preview': '1'})
        self.assertEqual(preview.status_code, 200)
        self.assertContains(preview, 'onclick="window.print()">Print Report</button>')
        self.assertNotContains(preview, 'window.setTimeout(() => window.print()')
        self.assertContains(preview, "window.addEventListener('beforeprint', recordPrint)")
        self.item.refresh_from_db()
        self.assertEqual(self.item.result_print_count, 0)
        self.assertContains(self.client.get(url), 'window.setTimeout(() => window.print()')

    def test_print_return_keeps_selected_patient_and_test_with_other_pending_patients(self):
        from html.parser import HTMLParser
        from urllib.parse import parse_qs, urlsplit

        patient = Patient.objects.create(name='Laila', age=28, gender='Female',
                                         created_at='2026-10-30 11:00:00')
        bill = TestBill.objects.create(patient=patient, invoice_no='TB-LAILA',
                                      created_at='2026-10-30 17:00:00')
        TestBillItem.objects.create(test_bill=bill, test_name='CBC', price=500)
        item = TestBillItem.objects.create(test_bill=bill, test_name='RBS', price=100)
        saved = self.client.post(reverse('save_pathology_result', args=[item.pk]), {
            'result_value': '5.4', 'result_action': 'print', 'selected_date': '2026-10-30',
        })

        class Links(HTMLParser):
            href = None

            def handle_starttag(self, tag, attrs):
                if tag == 'a':
                    self.href = dict(attrs).get('href')

        parser = Links()
        parser.feed(self.client.get(saved.url).content.decode())
        self.assertEqual(urlsplit(parser.href).path, reverse('pathology_dashboard'))
        self.assertEqual(parse_qs(urlsplit(parser.href).query), {
            'date': ['2026-10-30'], 'selected_item': [str(item.pk)],
        })
        returned = self.client.get(parser.href)
        self.assertContains(returned, f'data-selected-item="{item.pk}"')
        self.assertContains(returned, 'data-patient="Laila"')
        self.assertContains(returned, 'data-result="5.4"')

    def test_print_record_requires_authentication_and_csrf(self):
        from django.test import Client
        url = reverse('pathology_result_print', args=[self.item.pk])
        self.assertEqual(Client().post(url).status_code, 302)
        csrf_client = Client(enforce_csrf_checks=True)
        csrf_client.cookies = self.client.cookies
        self.assertEqual(csrf_client.post(url).status_code, 403)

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
