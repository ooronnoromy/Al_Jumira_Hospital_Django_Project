import io
import json
from unittest.mock import patch
from urllib.error import URLError

from django.test import Client, SimpleTestCase, TestCase, override_settings
from werkzeug.security import generate_password_hash

from .models import Account, LoginAttempt
from .tests import seed_defaults
from .turnstile import verify_turnstile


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

    def test_rate_limit_runs_before_cloudflare_verification(self):
        import time
        LoginAttempt.objects.create(key='127.0.0.1', count=10, until=time.time() + 900)
        with patch('care.views.verify_turnstile') as verify:
            response = self.client.post('/login', self.credentials())
            verify.assert_not_called()
        self.assertEqual(response.status_code, 429)
