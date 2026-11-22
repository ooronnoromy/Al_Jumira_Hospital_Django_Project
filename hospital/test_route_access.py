"""Security regression checks: route access, sign-in limits and response headers."""
import re

from django.contrib.auth import get_user_model
from django.test import RequestFactory, TestCase
from django.urls import URLPattern, URLResolver, get_resolver

from care.models import LoginAttempt
from hospital.models import Admin, User
from pulse_hms.security import ForwardedClientIPMiddleware

# Pages that are intentionally open to everyone.
PUBLIC_PAGES = {'/', '/login', '/register', '/find-doctor', '/healthz/', '/patient-portal/',
                '/hospital/app.webmanifest', '/hospital/app-worker.js'}


def routes(patterns, prefix=''):
    for pattern in patterns:
        if isinstance(pattern, URLResolver):
            yield from routes(pattern.url_patterns, prefix + str(pattern.pattern))
        elif isinstance(pattern, URLPattern):
            yield prefix + str(pattern.pattern)


def example_url(route):
    route = re.sub(r'<int:[^>]+>', '1', route)
    route = re.sub(r'<path:[^>]+>', 'x.txt', route)
    return '/' + re.sub(r'<(str:)?[^>]+>', 'x', route)


class RouteAccessTests(TestCase):
    def setUp(self):
        Admin.objects.create(username='seed-admin', email='seed@example.com', password='unused')

    def open_pages(self):
        found = set()
        for route in routes(get_resolver().url_patterns):
            url = example_url(route)
            if url.startswith('/admin/') or '(?P' in url:
                continue
            for method in (self.client.get, self.client.post):
                if method(url).status_code == 200 and url not in PUBLIC_PAGES:
                    found.add(url)
        return found

    def test_signed_out_visitors_reach_only_public_pages(self):
        self.assertEqual(self.open_pages(), set())

    def test_staff_without_page_permissions_reach_only_public_pages(self):
        user = User.objects.create(username='no-pages', email='no-pages@example.com', password='unused')
        session = self.client.session
        session['user_id'], session['role'] = user.pk, 'user'
        session.save()
        self.assertEqual(self.open_pages(), set())


class SignInLimitTests(TestCase):
    def test_django_admin_sign_in_is_limited_per_address(self):
        get_user_model().objects.create_superuser('root', 'root@example.com', 'correct-horse-battery')
        for _ in range(10):
            self.assertEqual(self.client.post('/admin/login/', {'username': 'root', 'password': 'wrong'}).status_code, 200)
        blocked = self.client.post('/admin/login/', {'username': 'root', 'password': 'correct-horse-battery'})
        self.assertEqual(blocked.status_code, 429)
        LoginAttempt.objects.all().delete()
        self.assertEqual(self.client.post('/admin/login/', {'username': 'root', 'password': 'correct-horse-battery'}).status_code, 302)
        self.assertFalse(LoginAttempt.objects.exists())

    def test_public_sign_up_is_limited_per_address(self):
        Admin.objects.create(username='seed-admin', email='seed@example.com', password='unused')
        for _ in range(20):
            self.client.post('/register', {'name': 'x', 'email': 'not-an-email', 'password': 'short'})
        response = self.client.post('/register', {'name': 'Real Person', 'email': 'person@example.com',
                                                  'password': 'a-long-enough-password'})
        self.assertEqual(response.status_code, 429)


class SecurityHeaderTests(TestCase):
    def test_permissions_policy_and_django_headers_are_sent(self):
        response = self.client.get('/healthz/')
        self.assertIn('camera=()', response['Permissions-Policy'])
        self.assertEqual(response['X-Content-Type-Options'], 'nosniff')
        self.assertEqual(response['Referrer-Policy'], 'same-origin')

    def test_html_pages_get_baseline_policy_and_care_keeps_its_strict_policy(self):
        portal = self.client.get('/patient-portal/')
        self.assertIn("object-src 'none'", portal['Content-Security-Policy'])
        self.assertIn("form-action 'self'", portal['Content-Security-Policy'])
        Admin.objects.create(username='seed-admin', email='seed@example.com', password='unused')
        care = self.client.get('/login')['Content-Security-Policy']
        self.assertIn("script-src 'self'", care)
        self.assertNotIn("object-src", care)

    def test_forwarded_address_uses_only_the_proxy_written_entry(self):
        seen = {}
        middleware = ForwardedClientIPMiddleware(lambda request: seen.setdefault('ip', request.META['REMOTE_ADDR']))
        factory = RequestFactory()
        middleware(factory.get('/', HTTP_X_FORWARDED_FOR='1.1.1.1, 203.0.113.9', REMOTE_ADDR='10.0.0.2'))
        self.assertEqual(seen.pop('ip'), '203.0.113.9')
        middleware(factory.get('/', HTTP_X_FORWARDED_FOR='not-an-ip', REMOTE_ADDR='10.0.0.2'))
        self.assertEqual(seen.pop('ip'), '10.0.0.2')
