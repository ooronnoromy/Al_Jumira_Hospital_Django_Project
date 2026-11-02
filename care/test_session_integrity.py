from django.test import Client, TestCase
from werkzeug.security import generate_password_hash

from care.models import Account
from hospital.models import Admin


class PatientSessionIntegrityTests(TestCase):
    def setUp(self):
        Admin.objects.create(username='setup-complete', password='unused')
        self.password = 'PatientPassword123!'
        self.account = Account.objects.create(name='Patient', email='patient@example.test',
            role='patient', password_hash=generate_password_hash(self.password))
        self.first, self.second = Client(), Client()
        for client in (self.first, self.second):
            self.assertEqual(client.post('/login', {'email': self.account.email,
                                                   'password': self.password}).status_code, 302)

    def test_password_change_revokes_other_sessions_and_retains_current_session(self):
        response = self.first.post('/account', {'current_password': self.password,
                                               'password': 'ChangedPassword123!'})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.first.get('/account').status_code, 200)
        self.assertEqual(self.second.get('/account').status_code, 302)
        self.assertNotIn('care:uid', self.second.session)

    def test_administrator_password_reset_revokes_patient_session(self):
        self.account.password_hash = generate_password_hash('ResetPassword123!')
        self.account.save(update_fields=['password_hash'])
        self.assertEqual(self.first.get('/account').status_code, 302)
        self.assertNotIn('care:uid', self.first.session)
