import io
import json
from unittest.mock import patch
from urllib.error import URLError

from django.test import Client, SimpleTestCase, TestCase, override_settings
from werkzeug.security import generate_password_hash

from .models import Account, LoginAttempt
from .tests import seed_defaults
from .turnstile import turnstile_required, verify_turnstile


class TurnstileLocalPolicyTests(SimpleTestCase):
    @override_settings(DEBUG=True, PRODUCTION=False)
    def test_only_loopback_host_and_client_skip_verification(self):
        for hostname, remote_addr, expected in [
            ('localhost', '127.0.0.1', False),
            ('127.0.0.1', '127.0.0.1', False),
            ('::1', '::1', False),
            ('clinic.example', '127.0.0.1', True),
            ('localhost', '192.0.2.1', True),
            ('127.0.0.1', None, True),
        ]:
            with self.subTest(hostname=hostname, remote_addr=remote_addr):
                self.assertEqual(turnstile_required(hostname, remote_addr), expected)

    def test_production_or_disabled_debug_always_requires_verification(self):
        for debug, production in [(False, False), (False, True), (True, True)]:
            with self.subTest(debug=debug, production=production):
                with override_settings(DEBUG=debug, PRODUCTION=production):
                    self.assertTrue(turnstile_required('127.0.0.1', '127.0.0.1'))


    @override_settings(DEBUG=False, PRODUCTION=True, LAN_SIGN_IN_HOSTS=['hms.lan'])
    def test_lan_server_skips_only_for_its_name_and_private_clients(self):
        for hostname, remote_addr, expected in [
            ('hms.lan', '192.168.1.25', False),
            ('HMS.LAN', '10.0.0.4', False),
            ('hms.lan', '127.0.0.1', False),
            ('hms.lan', '8.8.8.8', True),
            ('hms.lan', None, True),
            ('hms.lan', 'not-an-address', True),
            ('hospital.example', '192.168.1.25', True),
            (None, '192.168.1.25', True),
        ]:
            with self.subTest(hostname=hostname, remote_addr=remote_addr):
                self.assertEqual(turnstile_required(hostname, remote_addr), expected)

    @override_settings(DEBUG=False, PRODUCTION=True, LAN_SIGN_IN_HOSTS=[])
    def test_lan_exemption_is_off_unless_configured(self):
        self.assertTrue(turnstile_required('hms.lan', '192.168.1.25'))


@override_settings(TURNSTILE_SECRET_KEY='test-secret')
class TurnstileVerificationTests(SimpleTestCase):
    def test_success_requires_login_action_and_matching_hostname(self):
        for result, expected in [
            ({'success': True, 'action': 'login', 'hostname': 'testserver'}, True),
            ({'success': False, 'action': 'login', 'hostname': 'testserver'}, False),
            ({'success': True, 'action': 'register', 'hostname': 'testserver'}, False),
            ({'success': True, 'action': 'login', 'hostname': 'other.example'}, False),
            ({'success': True}, False),
            ([], False),
        ]:
            with self.subTest(result=result), patch('care.turnstile.urlopen', return_value=io.BytesIO(json.dumps(result).encode())):
                self.assertEqual(verify_turnstile('token', 'testserver'), expected)

    def test_empty_and_oversized_tokens_do_not_contact_cloudflare(self):
        with patch('care.turnstile.urlopen') as call:
            self.assertFalse(verify_turnstile('', 'testserver'))
            self.assertFalse(verify_turnstile('x' * 2049, 'testserver'))
            call.assert_not_called()

    @override_settings(TURNSTILE_SECRET_KEY='')
    def test_missing_configuration_blocks_verification(self):
        with patch('care.turnstile.urlopen') as call:
            self.assertFalse(verify_turnstile('token', 'testserver'))
            call.assert_not_called()

    def test_network_failure_and_invalid_json_block_verification(self):
        for error in (URLError('unavailable'), TimeoutError(), ValueError('invalid JSON')):
            with self.subTest(error=error), patch('care.turnstile.urlopen', side_effect=error):
                self.assertFalse(verify_turnstile('token', 'testserver'))
        with patch('care.turnstile.urlopen', return_value=io.BytesIO(b'not json')):
            self.assertFalse(verify_turnstile('token', 'testserver'))


@override_settings(TURNSTILE_SITE_KEY='public-test-key', TURNSTILE_SECRET_KEY='test-secret')
class TurnstileLoginTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        seed_defaults()
        Account.objects.create(name='Patient', email='turnstile@example.test', role='patient',
                               password_hash=generate_password_hash('StrongPass123!'))

    def credentials(self, **extra):
        return {'email': 'turnstile@example.test', 'password': 'StrongPass123!', **extra}

    def test_both_login_tabs_render_widget_and_allow_cloudflare(self):
        for url in ('/login', '/login?workspace=hospital'):
            response = self.client.get(url)
            self.assertContains(response, 'data-sitekey="public-test-key"')
            self.assertContains(response, 'data-action="login"')
            self.assertNotContains(response, 'test-secret')
            self.assertIn("script-src 'self' https://challenges.cloudflare.com;", response['Content-Security-Policy'])
            self.assertIn('frame-src', response['Content-Security-Policy'])

    def test_missing_token_blocks_valid_password_without_network_request(self):
        with patch('care.turnstile.urlopen') as call:
            response = self.client.post('/login', self.credentials())
            call.assert_not_called()
        self.assertEqual(response.status_code, 400)
        self.assertNotIn('care:uid', self.client.session)

    def test_rejected_token_preserves_workspace_and_renders_retry(self):
        with patch('care.views.verify_turnstile', return_value=False):
            response = self.client.post('/login', self.credentials(workspace='hospital', **{'cf-turnstile-response': 'bad'}))
        self.assertContains(response, 'name="workspace" value="hospital"', status_code=400)
        self.assertContains(response, 'data-sitekey="public-test-key"', status_code=400)
        self.assertNotIn('care:uid', self.client.session)

    def test_verified_token_still_requires_correct_password(self):
        with patch('care.views.verify_turnstile', return_value=True) as verify:
            response = self.client.post('/login', self.credentials(**{'cf-turnstile-response': 'valid'}))
            verify.assert_called_once_with('valid', 'testserver')
        self.assertEqual(response.status_code, 302)
        self.assertIn('care:uid', self.client.session)
        client = Client()
        with patch('care.views.verify_turnstile', return_value=True):
            response = client.post('/login', {'email': 'turnstile@example.test', 'password': 'wrong'})
        self.assertEqual(response.status_code, 200)
        self.assertNotIn('care:uid', client.session)

    def test_registration_does_not_load_widget_or_relax_csp(self):
        response = self.client.get('/register')
        self.assertNotContains(response, 'class="cf-turnstile"')
        self.assertNotIn('challenges.cloudflare.com', response['Content-Security-Policy'])

    @override_settings(DEBUG=True, PRODUCTION=False, ALLOWED_HOSTS=['127.0.0.1', 'localhost'])
    def test_local_login_tabs_skip_widget_and_allow_valid_credentials(self):
        for host in ('127.0.0.1', 'localhost'):
            for url in ('/login', '/login?workspace=hospital'):
                with self.subTest(host=host, url=url):
                    client = Client(HTTP_HOST=host)
                    response = client.get(url)
                    self.assertNotContains(response, 'class="cf-turnstile"')
                    self.assertNotContains(response, 'turnstile/v0/api.js')
                    with patch('care.views.verify_turnstile') as verify:
                        response = client.post(url, self.credentials())
                        verify.assert_not_called()
                    self.assertEqual(response.status_code, 302)
                    self.assertIn('care:uid', client.session)

    @override_settings(DEBUG=True, PRODUCTION=False, ALLOWED_HOSTS=['127.0.0.1'])
    def test_local_login_still_requires_password_and_enforces_rate_limit(self):
        client = Client(HTTP_HOST='127.0.0.1')
        with patch('care.views.verify_turnstile') as verify:
            response = client.post('/login', {**self.credentials(), 'password': 'wrong'})
            self.assertEqual(response.status_code, 200)
            self.assertNotIn('care:uid', client.session)
            import time
            LoginAttempt.objects.update_or_create(key='127.0.0.1', defaults={'count': 10, 'until': time.time() + 900})
            response = client.post('/login', self.credentials())
            self.assertEqual(response.status_code, 429)
            verify.assert_not_called()

    @override_settings(DEBUG=False, PRODUCTION=False, ALLOWED_HOSTS=['127.0.0.1'])
    def test_local_host_requires_turnstile_when_debug_is_off(self):
        client = Client(HTTP_HOST='127.0.0.1')
        self.assertContains(client.get('/login'), 'class="cf-turnstile"')
        response = client.post('/login', self.credentials())
        self.assertEqual(response.status_code, 400)
        self.assertNotIn('care:uid', client.session)

    @override_settings(DEBUG=False, PRODUCTION=True, LAN_SIGN_IN_HOSTS=['hms.lan'], ALLOWED_HOSTS=['hms.lan'])
    def test_lan_login_works_offline_and_keeps_password_and_rate_limit(self):
        import time
        client = Client(HTTP_HOST='hms.lan', REMOTE_ADDR='192.168.1.25')
        self.assertNotContains(client.get('/login?workspace=hospital'), 'turnstile/v0/api.js')
        with patch('care.turnstile.urlopen') as call:
            client.post('/login', {**self.credentials(), 'password': 'wrong'})
            self.assertNotIn('care:uid', client.session)
            self.assertEqual(client.post('/login', self.credentials()).status_code, 302)
            self.assertIn('care:uid', client.session)
            LoginAttempt.objects.update_or_create(key='192.168.1.25', defaults={'count': 10, 'until': time.time() + 900})
            other = Client(HTTP_HOST='hms.lan', REMOTE_ADDR='192.168.1.25')
            self.assertEqual(other.post('/login', self.credentials()).status_code, 429)
            call.assert_not_called()

    def test_rate_limit_runs_before_cloudflare_verification(self):
        import time
        LoginAttempt.objects.create(key='127.0.0.1', count=10, until=time.time() + 900)
        with patch('care.views.verify_turnstile') as verify:
            response = self.client.post('/login', self.credentials())
            verify.assert_not_called()
        self.assertEqual(response.status_code, 429)
