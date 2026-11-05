import re
import io
import tempfile
from pathlib import Path
from unittest.mock import patch
from urllib.parse import urlsplit

from django.conf import settings as django_settings
from django.contrib.staticfiles.storage import staticfiles_storage
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import OperationalError
from django.test import Client, TestCase, override_settings


class ProductionStaticFilesTests(TestCase):
    """Exercise a clean build followed by requests with production asset storage."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        directory = tempfile.TemporaryDirectory()
        cls.addClassCleanup(directory.cleanup)
        settings = override_settings(
            STATIC_ROOT=Path(directory.name), DEBUG=False,
            WHITENOISE_USE_FINDERS=False,
            STORAGES={**django_settings.STORAGES, 'staticfiles': {
                'BACKEND': 'whitenoise.storage.CompressedManifestStaticFilesStorage',
            }},
        )
        settings.enable()
        cls.addClassCleanup(settings.disable)
        # Match Docker's DEBUG=0 collection, using an empty build directory.
        call_command('collectstatic', interactive=False, verbosity=0)

    def test_manifest_and_hashed_assets_are_served_without_debug(self):
        for filename in ('care/public.css', 'care/app.js', 'css/workspace-theme.css'):
            with self.subTest(filename=filename):
                url = staticfiles_storage.url(filename)
                self.assertNotEqual(url, '/static/' + filename)
                response = self.client.get(url)
                self.assertEqual(response.status_code, 200)
                self.assertTrue(b''.join(response.streaming_content))

    def test_public_and_staff_pages_render_with_production_manifest(self):
        from hospital.models import Admin

        admin = Admin.objects.create(username='release-check', password='unused')
        for path in ('/', '/login', '/find-doctor', '/hospital/admin_portal', '/hospital/dashboard', '/hospital/reports', '/hospital/admissions', '/hospital/patients-info', '/hospital/medicine', '/hospital/medicine/payments', '/hospital/medicine_return'):
            with self.subTest(path=path):
                if path.startswith('/hospital/'):
                    session = self.client.session
                    session['role'] = 'admin'
                    session['user_id'] = admin.pk
                    session.save()
                response = self.client.get(path)
                self.assertEqual(response.status_code, 200)
                for url in set(re.findall(r'(?:src|href)=[\"\'](/static/[^\"\']+)', response.content.decode())):
                    asset = self.client.get(urlsplit(url).path)
                    self.assertEqual(asset.status_code, 200, url)
                    self.assertTrue(b''.join(asset.streaming_content))


class DatabaseReadinessTests(TestCase):
    def test_schema_verification_succeeds_after_clean_migrations(self):
        output = io.StringIO()
        call_command('verify_database', stdout=output)
        self.assertIn('database permissions are ready', output.getvalue())

    def test_schema_verification_rejects_a_missing_table(self):
        from django.db import connection
        tables = connection.introspection.table_names()
        with patch.object(connection.introspection, 'table_names', return_value=[t for t in tables if t != 'medicine_returns']):
            with self.assertRaisesMessage(CommandError, 'Missing table: medicine_returns'):
                call_command('verify_database', stdout=io.StringIO())


@override_settings(ROOT_URLCONF="pulse_hms.hospital_test_urls", CSRF_FAILURE_VIEW="hospital.csrf.csrf_failure")
class DeploymentTests(TestCase):
    def test_healthcheck_reports_database_connection(self):
        response = self.client.get('/healthz/')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {'status': 'ok'})

    def test_healthcheck_returns_unavailable_without_error_details(self):
        with patch('hospital.health.connection.cursor', side_effect=OperationalError('private database details')):
            response = self.client.get('/healthz/')
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json(), {'status': 'unavailable'})

    @override_settings(SECURE_SSL_REDIRECT=True, SECURE_REDIRECT_EXEMPT=[r'^healthz/$'])
    def test_healthcheck_accepts_http_but_login_requires_https(self):
        self.assertEqual(self.client.get('/healthz/').status_code, 200)
        self.assertEqual(self.client.get('/login').status_code, 301)

    @override_settings(
        SECURE_PROXY_SSL_HEADER=('HTTP_X_FORWARDED_PROTO', 'https'),
        SECURE_SSL_REDIRECT=True,
        ALLOWED_HOSTS=['hospital.example.com'],
        CSRF_TRUSTED_ORIGINS=['https://hospital.example.com'],
        SESSION_COOKIE_SECURE=True,
        CSRF_COOKIE_SECURE=True,
    )
    def test_login_form_works_behind_https_proxy(self):
        client = Client(enforce_csrf_checks=True)
        headers = {'HTTP_HOST': 'hospital.example.com', 'HTTP_X_FORWARDED_PROTO': 'https'}
        response = client.get('/login', **headers)
        self.assertEqual(response.status_code, 200)
        token = response.cookies['csrftoken'].value
        self.assertTrue(response.cookies['csrftoken']['secure'])
        response = client.post('/login', {'username': 'invalid', 'password': 'invalid', 'csrfmiddlewaretoken': token}, HTTP_ORIGIN='https://hospital.example.com', **headers)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Invalid username or password.')

    def test_advertisements_are_served_from_persistent_directory(self):
        with tempfile.TemporaryDirectory() as directory:
            Path(directory, 'banner.png').write_bytes(b'persisted-image')
            with override_settings(ADVERTISEMENT_ROOT=Path(directory)):
                response = self.client.get('/assets/advertisements/banner.png')
                self.assertEqual(response.status_code, 200)
                self.assertEqual(b''.join(response.streaming_content), b'persisted-image')
                self.assertEqual(self.client.get('/assets/advertisements/missing.png').status_code, 404)
