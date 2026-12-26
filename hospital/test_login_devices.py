"""Login Devices page: who is signed in, on what, and who may see it."""
import re
import time

from django.test import Client, TestCase, override_settings

from .login_devices import _token, describe
from .models import Admin, Log, User, UserPermission

WINDOWS = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/143.0.0.0 Safari/537.36'
PHONE = 'Mozilla/5.0 (Linux; Android 14; SM-A155F Build/UP1A) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/143.0.0.0 Mobile Safari/537.36'


@override_settings(ROOT_URLCONF='pulse_hms.hospital_test_urls')
class LoginDeviceTests(TestCase):
    def setUp(self):
        self.owner = Admin.objects.create(username='owner', password='x')
        self.nurse = User.objects.create(username='nurse-rina', password='x')
        UserPermission.objects.create(user=self.nurse, page_key='patients_serial')

    def sign_in(self, person, role, agent, **values):
        client = Client(HTTP_USER_AGENT=agent)
        session = client.session
        session.update({'user_id': person.pk, 'role': role, **values})
        session.save()
        client.get('/login-devices')
        return client

    def test_administrator_sees_everyone_and_staff_only_themselves(self):
        owner = self.sign_in(self.owner, 'admin', WINDOWS)
        nurse = self.sign_in(self.nurse, 'user', PHONE)
        page = owner.get('/login-devices')
        for text in ('owner <span>(you)</span>', 'Windows computer', 'nurse-rina', 'Android phone, SM-A155F', '127.0.0.1'):
            self.assertContains(page, text)
        self.assertContains(page, 'This device', count=1)
        own = nurse.get('/login-devices')
        self.assertContains(own, 'nurse-rina <span>(you)</span>')
        self.assertNotContains(own, 'Windows computer')
        self.assertNotIn(owner.session.session_key, page.content.decode())  # a session key would let someone in

    def test_signed_out_and_idle_people_are_gone(self):
        owner, nurse = self.sign_in(self.owner, 'admin', WINDOWS), self.sign_in(self.nurse, 'user', PHONE)
        session = nurse.session
        session['idle:last'] = int(time.time()) - 31 * 60
        session.save()
        self.assertNotContains(owner.get('/login-devices'), 'nurse-rina')
        nurse = self.sign_in(self.nurse, 'user', PHONE)
        self.assertContains(owner.get('/login-devices'), 'nurse-rina')
        nurse.session.flush()
        self.assertNotContains(owner.get('/login-devices'), 'nurse-rina')
        self.assertEqual(Client().get('/login-devices').status_code, 302)

    def test_sign_in_time_starts_again_for_another_account(self):
        client = self.sign_in(self.nurse, 'user', PHONE)
        session = client.session
        session['login:device'] = {**session['login:device'], 'at': 1000}
        session.save()
        client.get('/login-devices')
        self.assertEqual(client.session['login:device']['at'], 1000)
        session = client.session
        session.update({'user_id': self.owner.pk, 'role': 'admin'})
        session.save()
        client.get('/login-devices')
        self.assertGreater(client.session['login:device']['at'], 1000)

    def test_administrator_logs_out_one_device(self):
        owner, phone, desk = self.sign_in(self.owner, 'admin', WINDOWS), self.sign_in(self.nurse, 'user', PHONE), self.sign_in(self.nurse, 'user', WINDOWS)
        page = owner.get('/login-devices')
        self.assertContains(page, 'name="device"', count=2)  # not on the device in use
        self.assertNotIn(phone.session.session_key, page.content.decode())
        token = re.search(r'value="(\w+)"><button[^>]*on Android phone', page.content.decode())[1]
        self.assertIn('saved=', owner.post('/login-devices', {'device': token}).url)
        self.assertEqual(phone.get('/login-devices').status_code, 302)
        self.assertEqual(desk.get('/login-devices').status_code, 200)
        self.assertEqual(owner.get('/login-devices').status_code, 200)
        self.assertTrue(Log.objects.filter(action__contains='Logged out a device of nurse-rina: Android phone').exists())
        self.assertIn('already', owner.post('/login-devices', {'device': token}).url)

    def test_staff_cannot_log_out_anyone_and_own_device_is_kept(self):
        owner, nurse = self.sign_in(self.owner, 'admin', WINDOWS), self.sign_in(self.nurse, 'user', PHONE)
        self.assertNotContains(nurse.get('/login-devices'), 'name="device"')
        for client, target in ((nurse, owner), (nurse, nurse), (owner, owner)):
            client.post('/login-devices', {'device': _token(target.session.session_key)})
            self.assertEqual(target.get('/login-devices').status_code, 200)
        strict = Client(enforce_csrf_checks=True, HTTP_USER_AGENT=WINDOWS)
        strict.cookies = owner.cookies
        self.assertEqual(strict.post('/login-devices', {'device': _token(nurse.session.session_key)}).status_code, 403)

    def test_device_names(self):
        for agent, device, browser in (
                (WINDOWS, 'Windows computer', 'Chrome'), (WINDOWS + ' Edg/143.0', 'Windows computer', 'Edge'),
                ('Mozilla/5.0 (Linux; Android 10; K) AppleWebKit/537.36 Chrome/143.0 Mobile Safari/537.36', 'Android phone', 'Chrome'),
                ('Mozilla/5.0 (Android 14; Mobile; rv:140.0) Gecko/140.0 Firefox/140.0', 'Android phone', 'Firefox'),
                ('Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1 Version/18.0 Mobile/15E148 Safari/604.1', 'iPhone', 'Safari'),
                ('Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1 Version/18.0 Safari/605.1', 'Mac computer', 'Safari'),
                ('', 'Unknown device', 'Unknown browser')):
            self.assertEqual(describe(agent)[1:], (device, browser), agent)
