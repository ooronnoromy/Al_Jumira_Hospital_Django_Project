from datetime import datetime, timedelta, timezone
from unittest.mock import patch

from django.test import Client, SimpleTestCase, TestCase
from django.utils.crypto import salted_hmac

from hospital.models import Admin
from .appointment_export import appointment_ical
from .models import Account, Appointment, Doctor, Schedule
from .tests import seed_defaults


class CalendarFormatTests(SimpleTestCase):
    def setUp(self):
        self.appointment = {'id': 12, 'token': 'private-booking-token', 'doctor_name': 'Dr Example',
                            'serial': 3, 'interval': 15, 'location': 'Room 1'}
        self.start = datetime(2030, 1, 2, 16, 30, tzinfo=timezone(timedelta(hours=6)))

    def content(self):
        return appointment_ical(self.appointment, self.start, {'clinic_name': 'Al-Jumira Hospital'})

    def test_utc_times_duration_and_one_hour_alarm(self):
        data = self.content()
        self.assertIn(b'DTSTART:20300102T103000Z\r\n', data)
        self.assertIn(b'DTEND:20300102T104500Z\r\n', data)
        self.assertIn(b'TRIGGER:-PT1H\r\n', data)
        self.assertIn(b'CLASS:PRIVATE\r\n', data)
        self.assertTrue(data.endswith(b'END:VCALENDAR\r\n'))

    def test_text_is_escaped_and_cannot_inject_calendar_properties(self):
        self.appointment['location'] = 'Room, A; B\\C\r\nBEGIN:VEVENT\x00'
        data = self.content().decode().replace('\r\n ', '')
        self.assertIn(r'LOCATION:Room\, A\; B\\C\nBEGIN:VEVENT', data)
        self.assertEqual(data.count('\r\nBEGIN:VEVENT\r\n'), 1)
        self.assertNotIn('\x00', data)

    def test_unicode_lines_fold_on_utf8_boundaries(self):
        self.appointment['location'] = '\u09a2\u09be\u0995\u09be ' * 40
        data = self.content()
        for line in data.split(b'\r\n'):
            self.assertLessEqual(len(line), 75)
            line.decode('utf-8')
        self.assertIn(self.appointment['location'], data.decode().replace('\r\n ', ''))

    def test_uid_is_stable_without_exposing_booking_token(self):
        first, second = self.content().decode(), self.content().decode()
        self.assertNotIn(self.appointment['token'], first)
        self.assertEqual(next(line for line in first.splitlines() if line.startswith('UID:')),
                         next(line for line in second.splitlines() if line.startswith('UID:')))


class CalendarDownloadTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        seed_defaults()
        Admin.objects.create(username='setup-complete', password='unused')
        cls.patient = Account.objects.create(name='Private Patient', email='calendar-patient@example.test', role='patient', password_hash='unused')
        cls.doctor_user = Account.objects.create(name='Dr Example', email='calendar-doctor@example.test', role='doctor', password_hash='unused')
        cls.doctor = Doctor.objects.create(user=cls.doctor_user, specialty='Obstetrics', qualification='MBBS', fee=1200)
        cls.schedule = Schedule.objects.create(doctor=cls.doctor, date='2030-01-02', start_time='16:00',
                                              end_time='17:00', interval=15, capacity=4, location='Room 1')
        cls.visit = Appointment.objects.create(token='private-calendar-token', patient=cls.patient, schedule=cls.schedule,
            serial=1, slot=1, patient_name='Private Patient', phone='01712345678', age=30,
            patient_address='Private address', reason='Private health concern', fee=1200,
            doctor_name='Dr Example', specialty='Obstetrics', location='Room 1')

    def setUp(self):
        clock = patch('care.views.now', return_value=datetime(2030, 1, 1, 12))
        clock.start()
        self.addCleanup(clock.stop)
        self.url = f'/receipt/{self.visit.pk}/calendar'

    def signed_in(self, account):
        client = Client()
        session = client.session
        session['care:uid'] = account.pk
        session['care:credential'] = salted_hmac('care.shared-login', account.password_hash).hexdigest()
        session.save()
        return client

    def test_owner_can_download_private_calendar_without_patient_details(self):
        response = self.signed_in(self.patient).get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response['Content-Type'].startswith('text/calendar'))
        self.assertIn('.ics', response['Content-Disposition'])
        self.assertEqual(response['Cache-Control'], 'no-store')
        data = b''.join(response.streaming_content)
        self.assertIn(b'DTSTART:20300102T101500Z', data)
        for private in ('Private Patient', '01712345678', 'Private address', 'Private health concern', self.visit.token):
            self.assertNotIn(private.encode(), data)

    def test_anonymous_and_other_patient_cannot_download(self):
        self.assertEqual(self.client.get(self.url).status_code, 302)
        stranger = Account.objects.create(name='Other', email='other-calendar@example.test', role='patient', password_hash='unused')
        self.assertEqual(self.signed_in(stranger).get(self.url).status_code, 403)

    def test_guest_session_ownership_is_required(self):
        Appointment.objects.filter(pk=self.visit.pk).update(patient=None, guest_key='guest-calendar-session')
        self.assertEqual(self.client.get(self.url).status_code, 403)
        session = self.client.session
        session['care:guest_key'] = 'guest-calendar-session'
        session.save()
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        response.close()

    def test_doctor_scope_is_enforced(self):
        response = self.signed_in(self.doctor_user).get(self.url)
        self.assertEqual(response.status_code, 200)
        response.close()
        other = Account.objects.create(name='Other doctor', email='other-doctor-calendar@example.test', role='doctor', password_hash='unused')
        Doctor.objects.create(user=other, specialty='Paediatrics', qualification='MBBS', fee=800)
        self.assertEqual(self.signed_in(other).get(self.url).status_code, 403)

    def test_cancelled_completed_and_past_visits_cannot_be_exported(self):
        client = self.signed_in(self.patient)
        for status in ('cancelled', 'completed', 'no-show', 'serving'):
            Appointment.objects.filter(pk=self.visit.pk).update(status=status)
            self.assertEqual(client.get(self.url).status_code, 409)
        Appointment.objects.filter(pk=self.visit.pk).update(status='booked')
        with patch('care.views.now', return_value=datetime(2030, 1, 3, 12)):
            self.assertEqual(client.get(self.url).status_code, 409)

    def test_links_only_appear_for_upcoming_confirmed_appointments(self):
        client = self.signed_in(self.patient)
        for url in (f'/receipt/{self.visit.pk}', '/my-appointments'):
            self.assertContains(client.get(url), self.url)
        Appointment.objects.filter(pk=self.visit.pk).update(status='cancelled')
        for url in (f'/receipt/{self.visit.pk}', '/my-appointments'):
            self.assertNotContains(client.get(url), self.url)

    def test_unknown_appointment_returns_not_found(self):
        self.assertEqual(self.client.get('/receipt/999999/calendar').status_code, 404)
