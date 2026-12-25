"""Category names in the hospital and Administration sidebars."""
import re

from django.test import TestCase, override_settings
from django.urls import reverse

from .models import Admin, User, UserPermission


@override_settings(ROOT_URLCONF='pulse_hms.hospital_test_urls')
class SidebarCategoryTests(TestCase):
    def sidebar(self, account, role, endpoint):
        session = self.client.session
        session['user_id'], session['role'] = account.pk, role
        session.save()
        html = self.client.get(reverse(endpoint)).content.decode()
        nav = re.search(r'<nav class="ws-navigation"[^>]*>(.*?)</nav>', html, re.S).group(1)
        groups = []
        for name, link in re.findall(r'<p class="ws-nav-label">(.*?)</p>|<span>(.*?)</span>', nav):
            if name:
                groups.append((name.replace('&amp;', '&'), []))
            else:
                groups[-1][1].append(link.replace('&amp;', '&'))
        self.assertLessEqual(nav.count('aria-current="page"'), 1)
        return dict(groups)

    def test_administrator_sees_every_category(self):
        admin = Admin.objects.create(username='a', password='x')
        hospital = self.sidebar(admin, 'admin', 'dashboard')
        self.assertEqual(list(hospital), ['Main', 'Patients', 'Pathology', 'Admission', 'Doctors & Care', 'Medicine & Accounts', 'System'])
        self.assertEqual(sum(map(len, hospital.values())), 18)
        administration = self.sidebar(admin, 'admin', 'admin_portal')
        self.assertEqual(list(administration), ['Main', 'Reports & Money', 'Staff & Access', 'HR & Payroll', 'Doctors & Services', 'Patients & Display', 'Settings'])
        self.assertEqual(sum(map(len, administration.values())), 32)

    def test_staff_see_only_categories_with_their_pages(self):
        user = User.objects.create(username='s', password='x')
        for page in ('dashboard', 'test_return', 'test_billing', 'medicine_return'):
            UserPermission.objects.create(user=user, page_key=page)
        self.assertEqual(self.sidebar(user, 'user', 'dashboard'), {
            'Main': ['Dashboard'], 'Pathology': ['Pathology Test', 'Test Return'],
            'Medicine & Accounts': ['Medicine sales', 'Medicine Return']})
