import re

from django.test import SimpleTestCase, TestCase, override_settings
from unittest.mock import patch
from django.urls import reverse
from hospital.models import Admin, Log, User, UserPermission
from hospital.compat import url_for


class StaticAssetVersionTests(SimpleTestCase):
    def test_static_links_keep_cache_version_and_other_query_parameters(self):
        with patch('hospital.compat.staticfiles_storage.url', return_value='/static/css/due.css'):
            self.assertEqual(url_for('static', filename='css/due.css', v='reference-6'),
                             '/static/css/due.css?v=reference-6')
            self.assertEqual(url_for('static', filename='css/due.css'), '/static/css/due.css')
        with patch('hospital.compat.staticfiles_storage.url', return_value='/static/due.css?existing=1'):
            self.assertEqual(url_for('static', filename='due.css', v='layout-3'),
                             '/static/due.css?existing=1&v=layout-3')

    @override_settings(DEBUG=True)
    def test_development_asset_revision_changes_when_source_changes(self):
        from tempfile import TemporaryDirectory
        from pathlib import Path
        from urllib.parse import urlparse, parse_qs
        import os
        with TemporaryDirectory() as directory:
            source = Path(directory) / 'expenses.css'
            source.write_text('body { display: grid; }')
            with patch('hospital.compat.staticfiles_storage.url', return_value='/static/css/expenses.css'), patch('django.contrib.staticfiles.finders.find', return_value=str(source)):
                first = parse_qs(urlparse(url_for('static', filename='css/expenses.css', v='expense-2')).query)
                stamp = source.stat().st_mtime_ns + 1000000000
                os.utime(source, ns=(stamp, stamp))
                second = parse_qs(urlparse(url_for('static', filename='css/expenses.css', v='expense-2')).query)
                self.assertEqual(first['v'], ['expense-2'])
                self.assertNotEqual(first['rev'], second['rev'])


@override_settings(ROOT_URLCONF='pulse_hms.hospital_test_urls')
class AccountsNavigationTests(TestCase):
    def setUp(self):
        admin = Admin.objects.create(username='accounts-admin', password='unused')
        session = self.client.session
        session['user_id'], session['role'] = admin.pk, 'admin'
        session.save()

    def test_accounts_entry_and_module_navigation(self):
        response = self.client.get(reverse('dashboard'))
        self.assertContains(response, 'href="' + reverse('due_collection_hub') + '"')
        self.assertRedirects(self.client.get(reverse('accounts_dashboard')), reverse('due_collection_hub'))
        for endpoint in ('due_collection_hub', 'collection_history', 'daily_expenses', 'all_transation'):
            with self.subTest(endpoint=endpoint):
                response = self.client.get(reverse(endpoint))
                self.assertEqual(response.status_code, 200)
                nav = re.search(r'<nav class="ws-navigation"[^>]*>(.*?)</nav>', response.content.decode(), re.S).group(1)
                self.assertEqual(re.findall(r'<span>(.*?)</span>', nav),
                                 ['Dashboard', 'Due Collection', 'Collection History', 'Daily Expenses', 'All Transactions', 'HR Reports'])
                if endpoint != 'accounts_dashboard':
                    self.assertEqual(nav.count('aria-current="page"'), 1)
        response = self.client.get(reverse('accounts_dashboard'), {'_workspace': 'content'}, follow=True)
        self.assertContains(response, 'data-workspace-navigation')
        self.assertNotContains(response, 'id="ws-sidebar"')

    def test_expense_only_staff_can_open_accounts_without_other_financial_grants(self):
        staff = User.objects.create(username='expenses-clerk', password='unused')
        UserPermission.objects.create(user=staff, page_key='daily_expenses')
        session = self.client.session
        session['user_id'], session['role'] = staff.pk, 'user'
        session.save()
        response = self.client.get(reverse('accounts_dashboard'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Daily Expenses')
        self.assertNotContains(response, 'href="' + reverse('all_transation') + '"')
        self.assertNotContains(response, 'href="' + reverse('collection_history') + '"')
        self.assertEqual(self.client.get(reverse('collection_history')).status_code, 302)

    def test_history_filters_settlements_by_date_and_escapes_audit_details(self):
        for action in ('Doctor fee due collected: Ticket 1, collected 100.00',
                       'Test due settled: INV-1 (collected 200.00, discount 0.00)',
                       'Discharge due settled: DIS-1 <script>alert(1)</script>'):
            Log.objects.create(action=action, timestamp='2026-10-29 12:00:00', role='admin', actor_name='Cashier')
        Log.objects.create(action='Test due settled: OLD', timestamp='2026-10-28 12:00:00', role='admin')
        Log.objects.create(action='Private unrelated activity', timestamp='2026-10-29 12:00:00', role='admin')
        response = self.client.get(reverse('collection_history'), {'date': '2026-10-29'})
        self.assertContains(response, '3 records')
        self.assertContains(response, 'Doctor fee due collected:')
        self.assertNotContains(response, 'Test due settled: OLD')
        self.assertNotContains(response, 'Private unrelated activity')
        self.assertContains(response, '&lt;script&gt;')
        self.assertNotContains(response, '<script>alert(1)</script>')

    def test_anonymous_accounts_requests_require_login(self):
        self.client.session.flush()
        for endpoint in ('accounts_dashboard', 'collection_history'):
            self.assertEqual(self.client.get(reverse(endpoint)).status_code, 302)
