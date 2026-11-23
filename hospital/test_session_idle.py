"""Inactivity sign-out (pulse_hms/session_idle.py and static/session-idle.js wiring)."""
import time

from django.contrib.messages import get_messages
from django.test import TestCase, override_settings

from hospital.models import Admin
from pulse_hms.session_idle import LAST_ACTIVITY_KEY


@override_settings(SESSION_IDLE_SECONDS=1800)
class SessionIdleTests(TestCase):
    def setUp(self):
        self.admin = Admin.objects.create(username='boss', email='boss@example.com', password='unused')

    def sign_in(self, last_activity=None, guest_key=None):
        session = self.client.session
        session['user_id'], session['role'], session['username'] = self.admin.pk, 'admin', 'boss'
        if last_activity is not None:
            session[LAST_ACTIVITY_KEY] = last_activity
        if guest_key:
            session['care:guest_key'] = guest_key
        session.save()

    def test_idle_session_is_ended_but_guest_receipts_are_kept(self):
        self.sign_in(last_activity=int(time.time()) - 1801, guest_key='guest-123')
        response = self.client.get('/session/keep-alive')
        self.assertEqual(response.status_code, 401)
        session = self.client.session
        self.assertNotIn('user_id', session)
        self.assertNotIn('role', session)
        self.assertEqual(session.get('care:guest_key'), 'guest-123')
        self.assertIn('without activity', ' '.join(str(m) for m in get_messages(response.wsgi_request)))

    def test_recent_activity_keeps_the_session_and_refreshes_the_clock(self):
        before = int(time.time()) - 600
        self.sign_in(last_activity=before)
        response = self.client.get('/session/keep-alive')
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertTrue(data['ok'])
        self.assertEqual(data['idle_seconds'], 1800)
        self.assertTrue(data['csrf_token'])
        self.assertGreater(self.client.session[LAST_ACTIVITY_KEY], before)

    def test_signed_out_visitors_are_not_tracked(self):
        self.client.get('/session/keep-alive')
        self.assertNotIn(LAST_ACTIVITY_KEY, self.client.session)

    def test_browser_sign_out_requires_post_and_ends_the_session(self):
        self.sign_in(last_activity=int(time.time()))
        self.assertEqual(self.client.get('/session/idle-sign-out').status_code, 405)
        self.assertEqual(self.client.post('/session/idle-sign-out').status_code, 204)
        self.assertNotIn('user_id', self.client.session)
        self.assertEqual(self.client.post('/session/idle-sign-out').status_code, 204)

    def test_browser_sign_out_is_csrf_protected(self):
        from django.test import Client
        client = Client(enforce_csrf_checks=True)
        session = client.session
        session['user_id'], session['role'] = self.admin.pk, 'admin'
        session.save()
        self.assertEqual(client.post('/session/idle-sign-out').status_code, 403)
        self.assertIn('user_id', client.session)

    @override_settings(SESSION_IDLE_SECONDS=0)
    def test_zero_disables_the_limit(self):
        self.sign_in(last_activity=int(time.time()) - 999999)
        self.assertEqual(self.client.get('/session/keep-alive').status_code, 200)
        self.assertIn('user_id', self.client.session)

    def test_workspace_pages_load_the_idle_script(self):
        self.sign_in(last_activity=int(time.time()))
        response = self.client.get('/hospital/administration/ui-kit', HTTP_SEC_FETCH_DEST='iframe')
        self.assertContains(response, 'session-idle.js')
        self.assertContains(response, 'data-idle-seconds="1800"')
        self.assertContains(response, 'data-signout-url="/session/idle-sign-out"')
        self.assertContains(response, 'workspace=hospital')
