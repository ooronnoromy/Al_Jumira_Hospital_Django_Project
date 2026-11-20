from unittest.mock import patch

from django.test import Client, TestCase, override_settings
from django.urls import reverse

from hospital.models import Admin, Patient, Service, TestBill, TestBillItem, TestBillReturn, User
from hospital.service_usage import build_report


@override_settings(ROOT_URLCONF='pulse_hms.hospital_test_urls')
@patch('hospital.legacy_views.current_calendar_date_text', return_value='2026-11-20')
class ServiceUsageReportTests(TestCase):
    def setUp(self):
        admin = Admin.objects.create(username='usage-admin', password='unused')
        session = self.client.session
        session['user_id'], session['role'] = admin.pk, 'admin'
        session.save()
        self.patient = Patient.objects.create(name='Usage Patient', age=30, gender='Female',
                                              phone='01000000000', created_at='2026-10-01 09:00:00')
        self.cbc = Service.objects.create(name='CBC', type='test', price=500, test_category='Haematology')
        self.rbs = Service.objects.create(name='RBS', type='test', price=200, test_category='Biochemistry')
        self.esr = Service.objects.create(name='ESR', type='test', price=150)
        self.bill('2026-11-03 09:10:00', self.cbc, self.rbs)
        self.bill('2026-11-03 17:45:00', self.cbc)
        self.bill('2026-11-15 11:00:00', self.cbc)
        self.bill('2026-10-20 10:00:00', self.cbc)
        returned = self.bill('2026-11-03 12:00:00', self.cbc)
        TestBillReturn.objects.create(return_no='RET-1', test_bill=returned, invoice_no=returned.invoice_no,
                                      patient_id=self.patient.pk, patient_name='Usage Patient',
                                      return_date='2026-11-03', created_at='2026-11-03 13:00:00')
        outside = self.bill('2026-11-15 12:00:00')
        TestBillItem.objects.create(test_bill=outside, test_name='Outside test', price=300)

    def bill(self, created_at, *services):
        bill = TestBill.objects.create(patient=self.patient, invoice_no=f'USE-{TestBill.objects.count() + 1}',
                                       created_at=created_at)
        for service in services:
            TestBillItem.objects.create(test_bill=bill, service=service, test_name=service.name, price=service.price)
        return bill

    def rows(self, view, prefix, columns, **extra):
        rows, totals = build_report(view, prefix, columns, **extra)
        return {row['name']: row for row in rows}, totals

    def test_day_wise_counts_each_billed_service_and_skips_returned_bills(self, _date):
        rows, totals = self.rows('day', '2026-11-', [str(day) for day in range(1, 31)])
        self.assertEqual(rows['CBC']['total'], 3)  # the returned bill's CBC is not counted
        self.assertEqual(rows['CBC']['counts'][2], 2)
        self.assertEqual(rows['CBC']['counts'][14], 1)
        self.assertEqual(rows['CBC']['amount'], 1500)
        self.assertEqual(rows['RBS']['total'], 1)
        self.assertFalse(rows['Outside test']['linked'])
        self.assertNotIn('ESR', rows)
        self.assertEqual(totals[2], 3)
        self.assertEqual(sum(totals), 5)

    def test_month_wise_counts_across_the_year(self, _date):
        rows, totals = self.rows('month', '2026-', [str(month) for month in range(1, 13)])
        self.assertEqual(rows['CBC']['counts'][9], 1)
        self.assertEqual(rows['CBC']['counts'][10], 3)
        self.assertEqual(rows['CBC']['total'], 4)
        self.assertEqual(sum(totals), 6)

    def test_search_and_unused_services(self, _date):
        rows, _ = self.rows('day', '2026-11-', ['1'] * 30, query='rbs')
        self.assertEqual(list(rows), ['RBS'])
        rows, _ = self.rows('day', '2026-11-', ['1'] * 30, query='haemat')
        self.assertEqual(list(rows), ['CBC'])
        rows, _ = self.rows('day', '2026-11-', ['1'] * 30, include_unused=True)
        self.assertEqual(rows['ESR']['total'], 0)

    def test_page_renders_both_views_with_summary_and_navigation(self, _date):
        url = reverse('service_usage_report')
        response = self.client.get(url, {'view': 'day', 'month': '2026-11'})
        self.assertEqual(response.status_code, 200)
        for text in ('Service Usage', 'ws-banner', 'Day wise service count', 'November 2026', 'Most used service',
                     'Not in service catalog', 'su-today', 'Service Usage</span>'):
            self.assertContains(response, text)
        self.assertContains(response, 'data-workspace-group="administration"')
        response = self.client.get(url, {'view': 'month', 'year': '2026'})
        self.assertContains(response, 'Month wise service count')
        self.assertContains(response, '<th scope="col" class="su-num ">Oct</th>', html=False)
        # Invalid periods fall back to the current month instead of failing.
        self.assertEqual(self.client.get(url, {'month': '2026-13'}).status_code, 200)

    def test_reload_keeps_the_sidebar_content_viewport(self, _date):
        url = reverse('service_usage_report')
        filters = {'view': 'month', 'year': '2026', 'q': 'cbc'}
        for headers in ({'HTTP_SEC_FETCH_DEST': 'document'},
                        {'HTTP_ACCEPT': 'text/html,application/xhtml+xml'}):
            with self.subTest(headers=headers):
                response = self.client.get(url, filters, **headers)
                self.assertContains(response, 'data-workspace-shell')
                self.assertContains(response, 'data-workspace-group="administration"')
                self.assertNotContains(response, '<main class="su-page"')
                self.assertIn('Accept', response['Vary'])
                self.assertIn('X-Requested-With', response['Vary'])
                framed = self.client.get(url, {**filters, '_workspace': 'content'}, **headers)
                self.assertContains(framed, 'data-workspace-navigation')
                self.assertContains(framed, 'Month wise service count')
                self.assertNotContains(framed, 'data-workspace-shell')
        ajax = self.client.get(url, filters, HTTP_ACCEPT='text/html',
                               HTTP_X_REQUESTED_WITH='XMLHttpRequest')
        self.assertNotContains(ajax, 'data-workspace-shell')

    def test_csv_export_matches_the_table(self, _date):
        response = self.client.get(reverse('service_usage_report'),
                                   {'view': 'month', 'year': '2026', 'q': 'cbc', 'export': 'csv'})
        self.assertEqual(response['Content-Type'], 'text/csv; charset=utf-8')
        lines = response.content.decode('utf-8-sig').splitlines()
        self.assertTrue(lines[0].startswith('Service,Category,Jan,'))
        self.assertEqual(lines[1], 'CBC,Haematology,0,0,0,0,0,0,0,0,0,1,3,0,4,2000.00')

    def test_only_administrators_can_open_the_report(self, _date):
        user = User.objects.create(username='usage-staff', password='unused')
        staff = Client()
        session = staff.session
        session['user_id'], session['role'] = user.pk, 'user'
        session.save()
        for client in (Client(), staff):
            # The shared permission layer may redirect to login before the view's own 403.
            response = client.get(reverse('service_usage_report'))
            self.assertIn(response.status_code, (302, 403))
            self.assertNotContains(response, 'Service Usage', status_code=response.status_code)
        self.assertEqual(self.client.post(reverse('service_usage_report')).status_code, 405)
