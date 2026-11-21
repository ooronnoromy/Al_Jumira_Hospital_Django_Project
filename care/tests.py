from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from unittest.mock import patch
import json
import re

from django.core.management import call_command
from django.db import connection, connections
from django.test import Client, TestCase, TransactionTestCase, override_settings
from django.test.utils import CaptureQueriesContext
from werkzeug.security import generate_password_hash, check_password_hash
from hospital.models import Admin, User, UserPermission, Doctor as HospitalDoctor
from .models import Account, Doctor, Schedule, Appointment, DayLimit, ClinicSetting, WriteLock, HospitalIdentity, Routine, RoutineSession, AppointmentDetail
from .views import now
from .patient_types import PATIENT_TYPE_DEFAULTS

PASSWORD = 'StrongPass123!'


def seed_defaults():
    WriteLock.objects.get_or_create(pk=1)
    for key, value in {'clinic_name': 'Test Clinic', 'address': 'Dhaka', 'phone': '01712345678', 'receipt_note': 'Arrive early', **PATIENT_TYPE_DEFAULTS}.items():
        ClinicSetting.objects.get_or_create(key=key, defaults={'value': value})


@override_settings(CARE_PUBLIC_BASE_URL='https://clinic.example')
class AppointmentTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        seed_defaults()

    def setUp(self):
        self.admin = Client()
        response = self.admin.post('/setup', {'name': 'Clinic Admin', 'email': 'admin@example.test', 'password': PASSWORD})
        self.assertEqual(response.status_code, 302)
        response = self.admin.post('/workspace/doctors', {'name': 'Dr Ayesha', 'email': 'doctor@example.test',
                                  'password': PASSWORD, 'specialty': 'Obstetrics', 'qualification': 'MBBS', 'bio': '', 'fee': 1200})
        self.assertEqual(response.status_code, 302)
        self.day = (now() + timedelta(days=1)).date().isoformat()
        self.schedule = {'doctor_id': Doctor.objects.get().pk, 'date': self.day, 'start_time': '16:00',
                         'end_time': '17:00', 'interval': 15, 'patient_limit': 25, 'location': 'Room 1'}
        self.admin.post('/workspace/schedules', self.schedule)
        self.sid = Schedule.objects.get().pk
        self.guest = Client()

    def book(self, client=None, sid=None, **values):
        data = {'patient_status': 'new', 'patient_type': 'infertility', 'patient_name': 'Private Patient', 'phone': '01712345678', 'age': 30,
                'patient_address': 'House 12, Tangail', 'reason': '<script>alert(1)</script>', 'slot': 'auto', **values}
        return (client or self.guest).post(f'/book/{sid or self.sid}', data)

    def test_homepage_and_namespaced_hospital_routes(self):
        response = self.guest.get('/')
        self.assertContains(response, 'Safe Motherhood.')
        self.assertContains(response, '/hospital/admin_portal')
        self.assertContains(response, 'Hospital Workspace')
        self.assertContains(response, '/static/care/app.css')
        self.assertEqual(self.admin.get('/hospital/admin_portal').status_code, 200)
        self.assertEqual(self.guest.get('/hospital/login').url, '/login?workspace=hospital')

    def test_admin_can_control_homepage_sliding_text(self):
        receipt_note = ClinicSetting.objects.get(key='receipt_note').value
        self.assertContains(self.admin.get('/workspace/settings'), 'Homepage sliding text')
        self.assertContains(self.guest.get('/'), '<span>NORMAL FIRST</span>')
        response = self.admin.post('/workspace/settings', {
            'action': 'homepage_ticker', 'homepage_ticker_text': 'WELCOME TO AL-JUMIRA\n\nAppointments available today\n<script>alert(1)</script>',
        })
        self.assertEqual(response.status_code, 200)
        homepage = self.guest.get('/')
        self.assertContains(homepage, '<span>WELCOME TO AL-JUMIRA</span>', count=3)
        self.assertContains(homepage, '<span>Appointments available today</span>', count=3)
        self.assertContains(homepage, '&lt;script&gt;alert(1)&lt;/script&gt;')
        self.assertNotContains(homepage, '<script>alert(1)</script>')
        self.assertNotContains(homepage, '<span>NORMAL FIRST</span>')
        self.assertEqual(ClinicSetting.objects.get(key='receipt_note').value, receipt_note)
        self.admin.post('/workspace/settings', {'action': 'homepage_ticker', 'homepage_ticker_text': ''})
        self.assertNotContains(self.guest.get('/'), 'class="hospital-ticker"')

    def test_admin_can_add_edit_and_remove_faq(self):
        homepage = self.guest.get('/')
        self.assertContains(homepage, 'id="faq-dialog"')
        self.assertContains(homepage, 'data-open-faq')
        self.assertContains(self.admin.get('/workspace/settings'), 'FAQ · questions')
        response = self.admin.post('/workspace/settings', {
            'action': 'faq', 'faq_question': ['Is there parking?', 'Old question', '<b>New?</b>', ''],
            'faq_answer': ['Yes, beside the hospital.', 'Old answer', 'Line one\nLine two', ''], 'faq_remove': ['1'],
        })
        self.assertEqual(response.status_code, 200)
        homepage = self.guest.get('/')
        self.assertContains(homepage, 'Is there parking?')
        self.assertNotContains(homepage, 'Old question')
        self.assertContains(homepage, '&lt;b&gt;New?&lt;/b&gt;')
        self.assertContains(homepage, 'Line one<br>Line two')
        self.assertEqual(len(json.loads(ClinicSetting.objects.get(key='faq_items').value)), 2)
        response = self.admin.post('/workspace/settings', {'action': 'faq', 'faq_question': ['Question only'], 'faq_answer': ['']})
        self.assertContains(response, 'Each FAQ needs both a question and an answer.')
        self.assertContains(self.guest.get('/'), 'Is there parking?')
        self.admin.post('/workspace/settings', {'action': 'faq', 'faq_question': ['Is there parking?'], 'faq_answer': ['Yes'], 'faq_remove': ['0']})
        self.assertNotContains(self.guest.get('/'), 'id="faq-dialog"')

    def test_setup_creates_shared_staff_login(self):
        account = Account.objects.get(role='admin')
        link = HospitalIdentity.objects.get(account=account)
        self.assertTrue(check_password_hash(link.administrator.password, PASSWORD))
        self.assertEqual(self.admin.session['role'], 'admin')
        self.assertEqual(self.admin.session['user_id'], link.administrator_id)
        self.assertEqual(Client().get('/setup').status_code, 302)

    def test_hospital_test_navigation_uses_combined_routes(self):
        dashboard = self.admin.get('/hospital/dashboard')
        self.assertContains(dashboard, 'href="/hospital/test-billing"')
        self.assertNotContains(dashboard, 'href="/test-billing"')
        billing = self.admin.get('/hospital/test-billing')
        # The billing sidebar keeps its group via ?workspace=pathology-billing.
        self.assertRegex(billing.content.decode(), r'href="/hospital/test-billing/due-collection[?"]')
        due = self.admin.get('/hospital/test-billing/due-collection')
        self.assertContains(due, 'action="/hospital/test-billing/due-collection"')
        self.assertContains(due, 'href="/hospital/test-billing/due-collection"')
        self.assertContains(self.admin.get('/hospital/tests'), 'Available Tests')

    def test_hospital_button_returns_staff_to_hospital_after_login(self):
        client = Client()
        response = client.get('/hospital/admin_portal', follow=True)
        self.assertEqual(response.status_code, 200)
        response = client.post('/login', {'email': 'admin@example.test', 'password': PASSWORD, 'workspace': 'hospital'})
        self.assertEqual(response.url, '/hospital/admin_portal')
        self.assertEqual(client.get(response.url).status_code, 200)

    def test_hospital_login_keeps_patients_in_patient_portal(self):
        Account.objects.create(name='Patient', email='patient-login@example.test',
                               password_hash=generate_password_hash(PASSWORD), role='patient')
        client = Client()
        client.get('/hospital/login')
        response = client.post('/login', {'email': 'patient-login@example.test', 'password': PASSWORD, 'workspace': 'hospital'})
        self.assertEqual(response.url, '/portal')
        self.assertNotIn('role', client.session)

    def test_hms_admin_credentials_work_on_shared_login(self):
        Admin.objects.create(username='legacy-admin', email='legacy@example.test', password=generate_password_hash(PASSWORD))
        client = Client()
        response = client.post('/login', {'email': 'legacy-admin', 'password': PASSWORD})
        self.assertEqual(response.status_code, 302)
        self.assertEqual(client.session['role'], 'admin')
        self.assertEqual(client.get('/workspace').status_code, 200)
        self.assertEqual(client.get('/hospital/admin_portal').status_code, 200)

    def test_hms_staff_permissions_are_preserved(self):
        staff = User.objects.create(username='reception', email='reception@example.test', password=generate_password_hash(PASSWORD))
        UserPermission.objects.create(user=staff, page_key='patients_serial')
        client = Client()
        self.assertEqual(client.post('/login', {'email': 'reception', 'password': PASSWORD}).status_code, 302)
        account = Account.objects.get(pk=client.session['care:uid'])
        self.assertEqual(account.role, 'staff')
        self.assertEqual(json.loads(account.permissions), ['appointments'])
        self.assertEqual(client.get('/workspace/appointments').status_code, 200)
        self.assertEqual(client.get('/workspace/users').status_code, 403)
        self.assertEqual(client.get('/hospital/registered_users').status_code, 302)

    def test_email_collision_does_not_claim_existing_hms_identity(self):
        Account.objects.create(name='Separate Admin', email='collision@example.test', password_hash=generate_password_hash(PASSWORD), role='admin')
        other = Admin.objects.create(username='other', email='collision@example.test', password=generate_password_hash('DifferentPass123!'))
        client = Client()
        client.post('/login', {'email': 'collision@example.test', 'password': PASSWORD})
        self.assertNotEqual(client.session['user_id'], other.pk)

    def test_guest_booking_private_receipt_and_public_qr(self):
        self.assertEqual(self.book().status_code, 302)
        appointment = Appointment.objects.get()
        response = self.guest.get(f'/receipt/{appointment.pk}')
        self.assertContains(response, 'Private Patient')
        self.assertContains(response, 'data:image/png;base64,')
        self.assertNotContains(response, '<script>alert(1)</script>')
        public = Client().get('/verify/' + appointment.token)
        self.assertContains(public, 'Dr Ayesha')
        self.assertNotContains(public, 'Private Patient')
        self.assertNotContains(public, '01712345678')
        self.assertEqual(Client().get(f'/receipt/{appointment.pk}').status_code, 403)

    def test_account_booking_and_receipt_ownership(self):
        client = Client()
        client.post('/register', {'name': 'Patient One', 'email': 'patient@example.test', 'password': PASSWORD})
        self.assertEqual(self.book(client).status_code, 302)
        appointment = Appointment.objects.get()
        self.assertIsNotNone(appointment.patient_id)
        self.assertIsNone(appointment.guest_key)
        self.assertEqual(Client().get(f'/receipt/{appointment.pk}').status_code, 302)
        self.assertEqual(client.get(f'/receipt/{appointment.pk}').status_code, 200)

    def test_duplicate_patient_and_occupied_slot(self):
        self.book(slot=0)
        self.assertEqual(self.book(Client(), slot=1).status_code, 200)
        self.assertEqual(self.book(Client(), patient_name='Another Patient', slot=0).status_code, 200)
        self.assertEqual(Appointment.objects.count(), 1)

    def test_cancellation_releases_slot_but_preserves_receipt(self):
        self.book(slot=0)
        appointment = Appointment.objects.get()
        self.guest.post(f'/appointment/{appointment.pk}/cancel')
        appointment.refresh_from_db()
        self.assertEqual(appointment.status, 'cancelled')
        self.assertEqual(self.book(Client(), slot=0).status_code, 302)
        self.assertEqual(list(Appointment.objects.order_by('serial').values_list('serial', flat=True)), [1, 2])
        self.assertContains(Client().get('/verify/' + appointment.token), 'cancelled')

    def test_shared_daily_limit_across_sessions(self):
        self.admin.post('/workspace/schedules', {**self.schedule, 'start_time': '18:00', 'end_time': '19:00', 'patient_limit': 1})
        second = Schedule.objects.exclude(pk=self.sid).get()
        self.book()
        response = self.book(Client(), sid=second.pk, patient_name='Second Patient')
        self.assertContains(response, 'daily patient limit')
        self.assertEqual(Appointment.objects.count(), 1)

    def test_patient_type_server_enforcement(self):
        self.assertContains(self.book(patient_type='pregnant'), 'matching session')
        self.assertEqual(Appointment.objects.count(), 0)
        self.assertEqual(self.guest.get(f'/book/{self.sid}?patient_type=pregnant').status_code, 302)

    def test_admin_booking_does_not_assign_guest_cookie(self):
        self.assertEqual(self.book(self.admin).status_code, 302)
        self.assertNotIn('care:guest_key', self.admin.session)
        self.assertIsNone(Appointment.objects.get().patient_id)
        self.assertEqual(Client().get('/receipt/' + str(Appointment.objects.get().pk)).status_code, 403)

    def test_serial_swap_does_not_move_appointment_times(self):
        self.book(slot=0)
        self.book(Client(), patient_name='Second Patient', slot=1)
        first, second = Appointment.objects.order_by('id')
        self.admin.post('/workspace/appointments', {'id': first.pk, 'action': 'serial', 'serial': 2})
        first.refresh_from_db(); second.refresh_from_db()
        self.assertEqual((first.serial, second.serial, first.slot, second.slot), (2, 1, 0, 1))

    def test_fee_snapshot_and_linked_hms_profile(self):
        self.book()
        doctor = Doctor.objects.get()
        self.assertEqual(doctor.hms_doctor.consultation_fee, 1200)
        self.admin.post('/workspace/doctors', {'id': doctor.pk, 'name': 'Dr Ayesha', 'email': 'doctor@example.test',
                        'password': '', 'specialty': 'Obstetrics', 'qualification': 'MBBS', 'bio': '', 'fee': 1500, 'active': 'on'})
        doctor.refresh_from_db()
        self.assertEqual(doctor.hms_doctor.consultation_fee, 1500)
        self.assertEqual(Appointment.objects.get().fee, 1200)

    def test_receipt_download_embeds_fonts_and_qr(self):
        self.book()
        response = self.guest.get('/receipt/' + str(Appointment.objects.get().pk) + '/download')
        self.assertEqual(response.status_code, 200)
        html = b''.join(response.streaming_content)
        self.assertIn(b'data:font/woff2;base64,', html)
        self.assertIn(b'data:image/png;base64,', html)

    def test_doctor_scope_and_staff_booking_denial(self):
        doctor = Client()
        doctor.post('/login', {'email': 'doctor@example.test', 'password': PASSWORD})
        self.assertEqual(doctor.get('/workspace/schedules').status_code, 200)
        self.assertEqual(doctor.get('/workspace/users').status_code, 403)
        self.assertEqual(self.book(doctor).status_code, 403)

    def test_password_changes_revoke_old_shared_sessions(self):
        other = Client()
        other.post('/login', {'email': 'admin@example.test', 'password': PASSWORD})
        response = self.admin.post('/account', {'current_password': PASSWORD, 'password': 'NewStrongPass123!'})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(other.get('/workspace').status_code, 302)
        self.assertNotIn('user_id', other.session)
        self.assertEqual(self.admin.get('/hospital/admin_portal').status_code, 200)
        linked = HospitalIdentity.objects.get(account__role='admin')
        self.assertTrue(check_password_hash(linked.administrator.password, 'NewStrongPass123!'))

    def test_disabled_account_cannot_reenter_through_hms_login(self):
        linked = HospitalIdentity.objects.get(account__role='admin')
        Account.objects.filter(pk=linked.account_id).update(active=0)
        self.assertEqual(self.admin.get('/workspace').status_code, 302)
        client = Client()
        self.assertEqual(client.post('/login', {'email': linked.administrator.username, 'password': PASSWORD}).status_code, 200)
        self.assertNotIn('user_id', client.session)

    def test_logout_preserves_guest_receipts_and_clears_both_staff_sessions(self):
        self.book()
        key = self.guest.session['care:guest_key']
        self.guest.post('/login', {'email': 'admin@example.test', 'password': PASSWORD})
        self.guest.post('/logout')
        self.assertEqual(self.guest.session['care:guest_key'], key)
        self.assertNotIn('user_id', self.guest.session)
        self.assertNotIn('care:uid', self.guest.session)
        self.assertContains(self.guest.get('/my-appointments'), 'Private Patient')

    def test_schedule_overlap_and_receipt_edit_protection(self):
        self.admin.post('/workspace/schedules', {**self.schedule, 'start_time': '16:30', 'end_time': '17:30'})
        self.assertEqual(Schedule.objects.count(), 1)
        self.book()
        self.admin.post('/workspace/schedules', {**self.schedule, 'id': self.sid, 'start_time': '17:00', 'end_time': '18:00'})
        self.assertEqual(Schedule.objects.get().start_time.hour, 16)

    def test_weekly_morning_evening_and_holiday_preservation(self):
        self.admin.post('/workspace/schedules', {'action': 'routine_shifts', 'doctor_id': Doctor.objects.get().pk,
                        'weekdays': [str(n) for n in range(7)], 'start_date': self.day, 'end_date': '',
                        'morning_enabled': '1', 'morning_start_time': '09:00', 'morning_end_time': '11:00',
                        'evening_enabled': '1', 'evening_start_time': '18:00', 'evening_end_time': '20:00',
                        'patient_limit': 25, 'location': 'Room 1'})
        self.assertEqual(Routine.objects.count(), 2)
        response = self.guest.get('/doctor/' + str(Doctor.objects.get().pk) + '?patient_type=pregnant')
        self.assertContains(response, 'Morning')
        self.admin.post('/workspace/schedules', {'action': 'day_pause', 'doctor_id': Doctor.objects.get().pk, 'date': self.day})
        self.assertFalse(Schedule.objects.filter(date=self.day, active=1).exists())

    def test_delete_routine_preserves_receipts_history_and_independent_sessions(self):
        doctor = Doctor.objects.get()
        routine = Routine.objects.create(doctor=doctor, weekdays='[0,1,2,3,4,5,6]',
            start_date=now().date(), start_time='16:00', end_time='17:00', interval=15,
            capacity=4, max_patients=25, location='Room 1', generated_until=(now()+timedelta(days=60)).date())
        booked = Schedule.objects.get(pk=self.sid)
        RoutineSession.objects.create(routine=routine, date=booked.date, schedule=booked)
        self.assertEqual(self.book().status_code, 302)
        future_date = (now()+timedelta(days=2)).date()
        empty = Schedule.objects.create(doctor=doctor, date=future_date, start_time='16:00',
            end_time='17:00', interval=15, capacity=4, location='Room 1')
        RoutineSession.objects.create(routine=routine, date=future_date, schedule=empty)
        DayLimit.objects.create(doctor=doctor, date=future_date, shift='evening', max_patients=25)
        historical = Schedule.objects.create(doctor=doctor, date=(now()-timedelta(days=1)).date(),
            start_time='16:00', end_time='17:00', interval=15, capacity=4, location='Room 1')
        RoutineSession.objects.create(routine=routine, date=historical.date, schedule=historical)
        independent = Schedule.objects.create(doctor=doctor, date=future_date, start_time='09:00',
            end_time='10:00', interval=15, capacity=4, location='Room 1')
        self.assertContains(self.admin.get('/workspace/schedules'), 'Delete routine')
        response = self.admin.post('/workspace/schedules', {'action': 'routine_delete', 'id': routine.pk}, follow=True)
        self.assertContains(response, 'Weekly routine deleted.')
        self.assertFalse(Routine.objects.filter(pk=routine.pk).exists())
        self.assertFalse(RoutineSession.objects.filter(routine_id=routine.pk).exists())
        self.assertFalse(Schedule.objects.filter(pk=empty.pk).exists())
        self.assertTrue(Schedule.objects.filter(pk=historical.pk, active=1).exists())
        self.assertTrue(Schedule.objects.filter(pk=independent.pk, active=1).exists())
        booked.refresh_from_db()
        self.assertEqual(booked.active, 0)
        self.assertFalse(DayLimit.objects.filter(date=future_date, shift='evening').exists())
        self.assertTrue(DayLimit.objects.filter(date=booked.date, shift='evening').exists())
        appointment = Appointment.objects.get()
        self.assertEqual(appointment.status, 'booked')
        self.assertEqual(self.guest.get(f'/receipt/{appointment.pk}').status_code, 200)
        self.guest.get(f'/doctor/{doctor.pk}?patient_type=infertility')
        self.assertFalse(Schedule.objects.filter(pk=empty.pk).exists())

    def test_doctor_cannot_delete_another_doctors_routine(self):
        other = Account.objects.create(name='Other doctor', email='other-doctor@example.test',
            password_hash=generate_password_hash(PASSWORD), role='doctor')
        profile = Doctor.objects.create(user=other, specialty='Care', qualification='MBBS', fee=1000)
        routine = Routine.objects.create(doctor=profile, weekdays='[0]', start_date=now().date(),
            start_time='09:00', end_time='10:00', interval=15, capacity=4, max_patients=25, location='Room 2')
        doctor = Client()
        doctor.post('/login', {'email': 'doctor@example.test', 'password': PASSWORD})
        self.assertEqual(doctor.post('/workspace/schedules', {'action': 'routine_delete', 'id': routine.pk}).status_code, 403)
        self.assertTrue(Routine.objects.filter(pk=routine.pk).exists())

    def test_finished_routine_can_be_deleted(self):
        routine = Routine.objects.create(doctor=Doctor.objects.get(), weekdays='[0]',
            start_date=(now()-timedelta(days=7)).date(), end_date=(now()-timedelta(days=1)).date(),
            start_time='09:00', end_time='10:00', interval=15, capacity=4, max_patients=25,
            location='Room 1', active=0)
        self.assertContains(self.admin.get('/workspace/schedules'), f'value="{routine.pk}"')
        self.assertEqual(self.admin.post('/workspace/schedules', {'action': 'routine_delete', 'id': routine.pk}).status_code, 302)
        self.assertFalse(Routine.objects.filter(pk=routine.pk).exists())

    def test_morning_and_evening_limits_are_independent(self):
        self.admin.post('/workspace/schedules', {**self.schedule, 'start_time': '09:00', 'end_time': '10:00', 'patient_limit': 1})
        morning = Schedule.objects.get(start_time='09:00')
        self.admin.post('/workspace/schedules', {'action': 'limit', 'id': self.sid, 'patient_limit': 2})
        self.assertEqual(DayLimit.objects.get(shift='morning').max_patients, 1)
        self.assertEqual(DayLimit.objects.get(shift='evening').max_patients, 2)
        self.assertEqual(self.book(sid=morning.pk, patient_type='pregnant').status_code, 302)
        self.assertEqual(self.book(Client(), sid=morning.pk, patient_type='pregnant', patient_name='Morning Full').status_code, 200)
        self.assertEqual(self.book(Client(), patient_name='Evening One').status_code, 302)
        self.assertEqual(self.book(Client(), patient_name='Evening Two').status_code, 302)
        self.assertEqual(self.book(Client(), patient_name='Evening Full').status_code, 200)
        self.assertEqual(Appointment.objects.count(), 3)
        self.admin.post('/workspace/schedules', {'action': 'limit', 'id': self.sid, 'patient_limit': 1})
        self.assertEqual(DayLimit.objects.get(shift='evening').max_patients, 2)
        self.admin.post('/workspace/schedules', {'action': 'limit', 'id': morning.pk, 'patient_limit': 2})
        self.assertEqual(DayLimit.objects.get(shift='evening').max_patients, 2)
        self.assertEqual(DayLimit.objects.get(shift='morning').max_patients, 2)

    def test_availability_counter_uses_actual_capacity_for_each_shift(self):
        Schedule.objects.filter(pk=self.sid).update(capacity=10, interval=5)
        self.admin.post('/workspace/schedules', {**self.schedule, 'start_time': '09:00', 'end_time': '10:00', 'interval': 10, 'patient_limit': 6})
        morning = Schedule.objects.get(start_time='09:00')
        path = f'/doctor/{self.schedule["doctor_id"]}?date={self.day}'
        evening_page = self.guest.get(path + '&patient_type=infertility')
        self.assertContains(evening_page, 'aria-label=\"0 of 10 booked\"')
        self.assertNotContains(evening_page, 'aria-label=\"0 of 25 booked\"')
        self.assertContains(evening_page, '10 places left / 10 evening places')
        morning_page = self.guest.get(path + '&patient_type=pregnant')
        self.assertContains(morning_page, 'aria-label=\"0 of 6 booked\"')
        self.assertEqual(self.book(slot=0).status_code, 302)
        evening_page = self.guest.get(path + '&patient_type=infertility')
        self.assertContains(evening_page, 'aria-label=\"1 of 10 booked\"')
        self.assertContains(evening_page, '9 places left / 10 evening places')
        self.assertContains(self.guest.get(path + '&patient_type=pregnant'), 'aria-label=\"0 of 6 booked\"')
        self.admin.post('/workspace/schedules', {'action': 'limit', 'id': self.sid, 'patient_limit': 3})
        self.assertContains(self.guest.get(path + '&patient_type=infertility'), 'aria-label=\"1 of 3 booked\"')

    def test_patient_limit_accepts_whole_numeric_values(self):
        for value in ('25', '25.0', ' 25 '):
            response = self.admin.post('/workspace/schedules', {'action': 'limit', 'id': self.sid, 'patient_limit': value})
            self.assertEqual(response.status_code, 302)
            self.assertEqual(DayLimit.objects.get(shift='evening').max_patients, 25)
        for value, message in (('', 'Patient Limit is required.'), ('25.5', 'Patient Limit must be a whole number.'),
                               ('201', 'Patient Limit must be between 1 and 200.')):
            response = self.admin.post('/workspace/schedules', {'action': 'limit', 'id': self.sid, 'patient_limit': value}, follow=True)
            self.assertContains(response, message)
            self.assertEqual(DayLimit.objects.get(shift='evening').max_patients, 25)

    def test_separate_limits_accept_25_without_shared_field(self):
        response = self.admin.post('/workspace/schedules', {
            'action': 'routine_shifts', 'doctor_id': self.schedule['doctor_id'],
            'weekdays': [str(n) for n in range(7)], 'start_date': self.day, 'end_date': self.day,
            'morning_enabled': '1', 'morning_start_time': '09:00', 'morning_end_time': '11:00',
            'evening_enabled': '1', 'evening_start_time': '18:00', 'evening_end_time': '20:00',
            'morning_patient_limit': '25', 'evening_patient_limit': '25', 'location': 'Room 1',
        }, follow=True)
        self.assertContains(response, 'Morning and evening patient limits are separate.')
        self.assertEqual(Routine.objects.count(), 2)
        self.assertEqual(list(Routine.objects.values_list('max_patients', flat=True)), [25, 25])

    def test_weekly_shifts_publish_separate_patient_limits(self):
        next_day = (now() + timedelta(days=2)).date().isoformat()
        response = self.admin.post('/workspace/schedules', {
            'action': 'routine_shifts', 'doctor_id': self.schedule['doctor_id'],
            'weekdays': [str(n) for n in range(7)], 'start_date': self.day, 'end_date': next_day,
            'morning_enabled': '1', 'morning_start_time': '09:00', 'morning_end_time': '11:00',
            'evening_enabled': '1', 'evening_start_time': '18:00', 'evening_end_time': '20:00',
            'morning_patient_limit': 3, 'evening_patient_limit': 7, 'location': 'Room 1',
        })
        self.assertEqual(response.status_code, 302)
        self.assertEqual(Routine.objects.get(start_time='09:00').max_patients, 3)
        self.assertEqual(Routine.objects.get(start_time='18:00').max_patients, 7)
        self.assertEqual(DayLimit.objects.get(date=self.day, shift='morning').max_patients, 3)
        # The one-time evening exception retains its existing limit.
        self.assertEqual(DayLimit.objects.get(date=self.day, shift='evening').max_patients, 25)
        self.assertEqual(DayLimit.objects.get(date=next_day, shift='morning').max_patients, 3)
        self.assertEqual(DayLimit.objects.get(date=next_day, shift='evening').max_patients, 7)
        page = self.admin.get('/workspace/schedules')
        self.assertContains(page, 'name="morning_patient_limit"')
        self.assertContains(page, 'name="evening_patient_limit"')

    def test_existing_daily_limit_is_copied_to_both_shifts(self):
        from django.apps import apps
        from importlib import import_module
        from types import SimpleNamespace
        migration = import_module('care.migrations.0003_shift_patient_limits')
        migration.separate_existing_limits(apps, SimpleNamespace(connection=connection))
        self.assertEqual(DayLimit.objects.get(shift='morning').max_patients, 25)
        self.assertEqual(DayLimit.objects.get(shift='evening').max_patients, 25)
        DayLimit.objects.filter(shift='morning').update(max_patients=3)
        migration.separate_existing_limits(apps, SimpleNamespace(connection=connection))
        self.assertEqual(DayLimit.objects.get(shift='morning').max_patients, 3)

    def test_django_csrf_and_security_headers(self):
        client = Client(enforce_csrf_checks=True)
        self.assertEqual(client.post('/login', {'email': 'admin@example.test', 'password': PASSWORD}).status_code, 403)
        response = client.get('/login')
        token = re.search(rb'name="csrfmiddlewaretoken" value="([^"]+)"', response.content)[1].decode()
        self.assertEqual(client.post('/login', {'email': 'admin@example.test', 'password': PASSWORD, 'csrfmiddlewaretoken': token}).status_code, 302)
        self.assertEqual(response.headers['X-Frame-Options'], 'DENY')
        self.assertEqual(response.headers['Cache-Control'], 'no-store')

    def test_sync_hms_doctors_is_idempotent(self):
        profile = HospitalDoctor.objects.create(name='Dr New', email='new@example.test', phone='', specialization='Obstetrics',
                  designation='MBBS', department='Obstetrics', license_number='', availability='', experience=1, room_number='2')
        call_command('sync_hms_doctors', verbosity=0)
        call_command('sync_hms_doctors', verbosity=0)
        self.assertEqual(Doctor.objects.filter(hms_doctor=profile).count(), 1)

    def test_doctor_initials_handle_titles_and_extra_spaces(self):
        doctor = Doctor.objects.get(pk=self.schedule['doctor_id'])
        doctor.user.name = '  Dr Jannatul Fardous  '
        doctor.user.save(update_fields=['name'])
        for path in ('/find-doctor',):
            response = self.guest.get(path)
            self.assertContains(response, '<span class="art-initials">JF</span>')
            self.assertNotContains(response, 'NO SUCH')

    def test_public_hospital_homepage_has_care_sections_and_scroll_navigation(self):
        from django.contrib.staticfiles import finders
        response = self.guest.get('/')
        for text in ('Normal Delivery First', 'SAFETY', 'Safe Motherhood.', 'Hospital Workspace', 'mx-quick', 'aria-label="Mobile navigation"', 'id="hospital-story-viewer"'):
            self.assertContains(response, text)
        # Step-by-step Bangla normal delivery guide and the modern stylesheet.
        self.assertContains(response, 'id="normal-delivery-steps"')
        for anchor in ('nd-pregnancy', 'nd-signs', 'nd-when', 'nd-bag', 'nd-during', 'nd-family', 'nd-after', 'nd-danger', 'nd-myths'):
            self.assertContains(response, f'id="{anchor}"')
            self.assertContains(response, f'href="#{anchor}"')
        self.assertContains(response, '/static/care/modern.css')
        self.assertIsNotNone(finders.find('care/modern.css'))
        for anchor in ('our-care', 'our-hospital', 'stories', 'contact'):
            self.assertContains(response, f'id="{anchor}"')
            self.assertContains(response, f'href="/#{anchor}"')
        self.assertContains(response, '/book-appointment')
        self.assertNotContains(response, 'data-patient-type-url=')
        self.assertContains(response, '/static/care/public.js')
        self.assertContains(response, '/static/care/public.css')
        for filename in ('hospital-reception', 'hospital-building', 'maternity-care', 'mother-support', 'child-friendly-room', 'birth-announcement', 'normal-first-campaign', 'birth-preparation-campaign'):
            # The two large photos are served as compressed JPEG copies.
            extension = 'jpg' if filename in ('hospital-reception', 'hospital-building') else 'jpeg'
            self.assertContains(response, f'/static/care/images/{filename}.{extension}')
            self.assertIsNotNone(finders.find(f'care/images/{filename}.{extension}'))

    def test_shared_hospital_header_footer_and_account_navigation(self):
        ClinicSetting.objects.filter(key='phone').update(value='01712345678')
        for path in ('/', '/find-doctor', '/login'):
            response = self.guest.get(path)
            self.assertContains(response, 'id="site-header"')
            self.assertContains(response, 'id="site-navigation"')
            self.assertContains(response, 'aria-label="Mobile navigation"')
            self.assertContains(response, 'aria-label="Our services"')
            self.assertContains(response, 'aria-label="Quick links"')
            self.assertContains(response, 'tel:01712345678')
            self.assertContains(response, 'Back to top')
        signed_in = self.admin.get('/')
        self.assertContains(signed_in, 'My account')
        self.assertContains(signed_in, 'method="post" action="/logout"')

    def test_public_booking_combines_calendar_times_and_patient_form_without_header(self):
        path = f'/doctor/{self.schedule["doctor_id"]}'
        initial = self.guest.get(path)
        self.assertContains(initial, 'Choose a consultation type to see available times.')
        selected = self.guest.get(path + '?patient_type=infertility')
        for marker in ('id="visit-calendar"', 'id="available-times"', 'id="checkout-name"', 'Appointment Summary'):
            self.assertContains(selected, marker)
        self.assertNotContains(selected, 'id="site-header"')
        self.assertContains(self.guest.get('/find-doctor'), 'id="site-header"')
        self.assertContains(selected, f'value="{self.sid}:0"')
        self.assertContains(selected, f'value="{self.sid}:3"')
        self.assertContains(selected, f'data-booking-url="/book/{self.sid}"')
        legacy = self.guest.get(f'/book/{self.sid}?patient_type=infertility&slot=0', follow=True)
        self.assertEqual(legacy.status_code, 200)
        self.assertContains(legacy, 'checked')
        response = self.guest.post(path, {'appointment_time': f'{self.sid}:2', 'patient_type': 'infertility',
                                        'patient_status': 'new', 'patient_name': 'Single Page Patient', 'phone': '01712345678', 'age': 28, 'patient_address': 'House 12, Tangail'})
        self.assertEqual(response.status_code, 302)
        self.assertEqual(Appointment.objects.get().slot, 2)
        self.assertContains(self.guest.get(response.url), 'Single Page Patient')

    def test_booking_entry_opens_complete_dashboard_without_shared_style_overrides(self):
        response = self.guest.get('/book-appointment')
        self.assertEqual(response.status_code, 200)
        for marker in ('booking-header', 'Al-Jumira Hospital logo', 'id="visit-options"',
                       'id="visit-calendar"', 'id="available-times"', 'patient-details-card',
                       'Appointment Summary', 'appointment-dashboard.css', 'name="blood_group"'):
            self.assertContains(response, marker)
        self.assertNotContains(response, 'new-look.css')
        self.assertNotContains(response, 'public.css')
        self.assertNotContains(response, 'front-end mockup')

    def test_booking_validates_preserves_and_saves_gender(self):
        response = self.book(gender='invalid')
        self.assertContains(response, 'Choose a valid gender.')
        self.assertFalse(Appointment.objects.exists())
        response = self.book(gender='female', age='invalid')
        self.assertRegex(response.content.decode(), r'value="female"\s+selected')
        self.assertFalse(Appointment.objects.exists())
        self.assertEqual(self.book(gender='female').status_code, 302)
        self.assertEqual(AppointmentDetail.objects.get().gender, 'female')

    def test_booking_validates_and_saves_blood_group(self):
        response = self.book(blood_group='invalid')
        self.assertContains(response, 'Choose a valid blood group.')
        self.assertFalse(Appointment.objects.exists())
        self.assertEqual(self.book(blood_group='AB+').status_code, 302)
        self.assertEqual(AppointmentDetail.objects.get().blood_group, 'AB+')

    def test_single_page_confirmation_posts_to_booking_endpoint(self):
        response = self.guest.post(f'/book/{self.sid}', {
            'appointment_time': f'{self.sid}:2', 'schedule_id': str(self.sid), 'slot': '2',
            'patient_status': 'returning', 'patient_type': 'infertility', 'patient_name': 'Direct Booking Patient',
            'phone': '01712345678', 'age': 28, 'patient_address': 'House 12, Tangail',
        })
        self.assertEqual(response.status_code, 302)
        appointment = Appointment.objects.get()
        self.assertEqual(appointment.schedule_id, self.sid)
        self.assertEqual(appointment.slot, 2)
        self.assertEqual(AppointmentDetail.objects.get(appointment=appointment).patient_status, 'returning')
        self.assertContains(self.guest.get(response.url), 'Direct Booking Patient')
        self.assertContains(self.guest.get(response.url), 'Returning patient')

    def test_patient_status_is_required_and_validated(self):
        for value in ('', 'invalid'):
            response = self.book(patient_status=value)
            self.assertContains(response, 'Choose whether the patient is new or returning.')
            self.assertFalse(Appointment.objects.exists())
        self.assertEqual(self.book(patient_status='new').status_code, 302)
        self.assertEqual(AppointmentDetail.objects.get().patient_status, 'new')
        self.assertContains(self.admin.get('/workspace/appointments?date=' + self.day), 'New patient')

    def test_single_page_validation_preserves_patient_details(self):
        path = f'/doctor/{self.schedule["doctor_id"]}'
        response = self.guest.post(path, {'appointment_time': f'{self.sid}:0', 'patient_type': 'infertility',
                                        'patient_status': 'returning', 'patient_name': 'Keep My Name', 'phone': 'invalid', 'age': 28})
        self.assertContains(response, 'Enter a valid phone number.')
        self.assertContains(response, 'value="Keep My Name"')
        self.assertRegex(response.content.decode(), r'value="returning"\s+required\s+checked')
        self.assertContains(response, 'id="visit-calendar"')
        self.assertNotContains(response, 'id="site-header"')
        self.assertFalse(Appointment.objects.exists())
        response = self.guest.post(path, {'patient_type': 'infertility', 'patient_name': 'Keep My Name'})
        self.assertContains(response, 'Choose an available appointment time.')
        self.assertContains(response, 'value="Keep My Name"')

    def test_public_visit_selection_handles_empty_and_full_sessions(self):
        path = f'/doctor/{self.schedule["doctor_id"]}'
        empty = self.guest.get(path + '?patient_type=pregnant')
        self.assertContains(empty, 'No sessions available on this date.')
        self.assertNotContains(empty, 'name="appointment_time"')
        for slot in range(Schedule.objects.get(pk=self.sid).capacity):
            self.assertEqual(self.book(Client(), slot=slot, patient_name=f'Guest {slot}').status_code, 302)
        full = self.guest.get(path + '?patient_type=infertility')
        self.assertContains(full, '0 slots available')
        self.assertContains(full, 'This session is full or has ended.')
        self.assertNotContains(full, 'name="appointment_time"')

    def staff_client(self, permissions='["appointments"]'):
        account = Account.objects.create(name='Reception Staff', email='reception-booking@example.test',
            role='staff', password_hash=generate_password_hash(PASSWORD), permissions=permissions)
        client = Client()
        client.post('/login', {'email': account.email, 'password': PASSWORD})
        return client, account

    def test_reception_staff_can_book_multiple_patients_and_view_receipts(self):
        client, account = self.staff_client()
        self.assertContains(client.get('/workspace/appointments'), 'Book for a patient')
        page = client.get(f'/doctor/{self.schedule["doctor_id"]}?patient_type=infertility')
        self.assertContains(page, 'Create Patient Appointment')
        self.assertNotContains(page, 'value="Reception Staff"')
        first = self.book(client, slot=0)
        self.assertEqual(first.status_code, 302)
        self.assertEqual(self.book(client, patient_name='Another Patient', slot=1).status_code, 302)
        self.assertNotIn('care:guest_key', client.session)
        self.assertFalse(Appointment.objects.filter(patient_id=account.pk).exists())
        self.assertEqual(AppointmentDetail.objects.filter(booked_by_user=account).count(), 2)
        self.assertContains(client.get(first.url), 'House 12, Tangail')
        self.assertEqual(Client().get(first.url).status_code, 403)

    def test_staff_booking_requires_appointment_permission(self):
        client, account = self.staff_client('[]')
        self.assertEqual(self.book(client).status_code, 403)
        self.assertFalse(Appointment.objects.exists())

    def test_address_is_required_limited_and_preserved_on_error(self):
        for value in ('', '   ', 'a' * 501):
            response = self.book(patient_address=value)
            self.assertContains(response, 'Patient Address is required')
            self.assertFalse(Appointment.objects.exists())
        response = self.book(age=121, patient_address='Village A, Tangail')
        self.assertContains(response, 'Village A, Tangail')
        self.assertContains(response, 'id="checkout-address"')
        self.assertFalse(Appointment.objects.exists())

    def test_address_is_stored_and_private_in_queue_receipt_and_download(self):
        value = 'Village A, Tangail <script>alert(2)</script>'
        response = self.book(patient_address=value)
        appointment = Appointment.objects.get()
        self.assertEqual(appointment.patient_address, value)
        for page in (self.guest.get(response.url), self.guest.get(response.url + '/download'),
                     self.admin.get('/workspace/appointments?date=' + self.day)):
            self.assertContains(page, 'Village A, Tangail &lt;script&gt;')
            self.assertNotContains(page, '<script>alert(2)</script>')
        self.assertNotContains(Client().get('/verify/' + appointment.token), 'Village A')

    def test_legacy_receipt_without_address_still_opens(self):
        response = self.book()
        Appointment.objects.update(patient_address='')
        self.assertEqual(self.guest.get(response.url).status_code, 200)

    def test_duplicate_check_handles_phone_formats_and_patient_account(self):
        client = Client()
        client.post('/register', {'name': 'Patient One', 'email': 'patient-one@example.test', 'password': PASSWORD})
        self.assertEqual(self.book(client, patient_name='Same Patient', slot=0).status_code, 302)
        response = self.book(Client(), patient_name='  SAME   PATIENT ', phone='+880 1712-345678', slot=1)
        self.assertContains(response, 'already booked in this session')
        self.assertEqual(Appointment.objects.count(), 1)
        self.assertEqual(self.book(Client(), patient_name='Family Member', phone='+8801712345678', slot=1).status_code, 302)

    def test_bangla_phone_digits_are_normalized(self):
        self.assertEqual(self.book(phone='০১৭১২৩৪৫৬৭৮').status_code, 302)
        self.assertEqual(Appointment.objects.get().phone, '01712345678')

    def test_invalid_phones_cannot_create_appointments(self):
        for phone in ('1234567', '00000000000', '0171234567', '+880171234567', '()-----'):
            self.assertEqual(self.book(phone=phone).status_code, 200)
            self.assertFalse(Appointment.objects.exists())

    def test_conflicting_submitted_time_or_schedule_cannot_book_wrong_time(self):
        response = self.book(slot=0, appointment_time=f'{self.sid}:1')
        self.assertContains(response, 'does not match this session')
        response = self.book(slot=0, schedule_id=str(self.sid + 1))
        self.assertContains(response, 'session changed')
        self.assertFalse(Appointment.objects.exists())

    def test_paused_session_and_past_slots_cannot_be_booked(self):
        Schedule.objects.filter(pk=self.sid).update(active=0)
        self.assertEqual(self.book().status_code, 404)
        Schedule.objects.filter(pk=self.sid).update(active=1)
        with patch('care.views.now', return_value=datetime.fromisoformat(self.day + 'T16:31')):
            self.assertContains(self.book(slot=2), 'no longer available')
            self.assertEqual(self.book(slot=3).status_code, 302)
        self.assertEqual(Appointment.objects.get().slot, 3)

    def test_availability_never_offers_slots_past_session_end(self):
        # Protect bookings even if an imported session has inconsistent capacity.
        Schedule.objects.filter(pk=self.sid).update(capacity=10)
        page = self.guest.get(f'/doctor/{self.schedule["doctor_id"]}?patient_type=infertility')
        self.assertContains(page, f'value="{self.sid}:3"')
        self.assertNotContains(page, f'value="{self.sid}:4"')
        self.assertContains(self.book(slot=4), 'no longer available')
        self.assertFalse(Appointment.objects.exists())

    def test_morning_sessions_can_continue_after_noon_with_automatic_or_manual_spacing(self):
        for offset, manual in enumerate(({}, {'interval': 15})):
            with self.subTest(manual=manual):
                day = (datetime.fromisoformat(self.day) + timedelta(days=offset)).date()
                values = {**self.schedule, 'date': day.isoformat(),
                          'start_time': '10:00', 'end_time': '14:00'}
                values.pop('interval')
                response = self.admin.post('/workspace/schedules', {**values, **manual})
                self.assertEqual(response.status_code, 302)
                session = Schedule.objects.get(date=day, start_time='10:00')
                self.assertEqual(str(session.end_time), '14:00:00')
                self.assertEqual(DayLimit.objects.get(date=day, shift='morning').max_patients, 25)
        self.assertEqual(Schedule.objects.count(), 3)

    def test_publish_morning_routine_10_am_to_2_pm_and_book_afternoon_slot(self):
        day = datetime.fromisoformat(self.day).date()
        response = self.admin.post('/workspace/schedules', {
            'action': 'routine_shifts', 'doctor_id': self.schedule['doctor_id'],
            'weekdays': [str(day.weekday())], 'start_date': self.day, 'end_date': self.day,
            'morning_enabled': '1', 'morning_start_time': '10:00', 'morning_end_time': '14:00',
            'morning_patient_limit': 25, 'location': 'Room 1',
        }, follow=True)
        self.assertContains(response, 'Morning schedules saved.')
        routine = Routine.objects.get()
        session = Schedule.objects.get(routinesession__routine=routine)
        self.assertEqual((str(session.start_time), str(session.end_time)), ('10:00:00', '14:00:00'))
        page = self.guest.get(f'/doctor/{session.doctor_id}?patient_type=pregnant&date={self.day}')
        self.assertContains(page, f'value="{session.pk}:{session.capacity - 1}"')
        self.assertEqual(self.book(sid=session.pk, patient_type='pregnant', slot=session.capacity - 1).status_code, 302)
        self.assertEqual(Appointment.objects.get().schedule_id, session.pk)

    def test_extended_morning_routine_still_rejects_overlapping_evening_hours(self):
        day = datetime.fromisoformat(self.day).date()
        response = self.admin.post('/workspace/schedules', {
            'action': 'routine_shifts', 'doctor_id': self.schedule['doctor_id'],
            'weekdays': [str(day.weekday())], 'start_date': self.day, 'end_date': self.day,
            'morning_enabled': '1', 'morning_start_time': '10:00', 'morning_end_time': '17:00',
            'morning_patient_limit': 25, 'evening_enabled': '1', 'evening_start_time': '16:00',
            'evening_end_time': '19:00', 'evening_patient_limit': 25, 'location': 'Room 1',
        }, follow=True)
        self.assertContains(response, 'Morning and evening hours cannot overlap.')
        self.assertFalse(Routine.objects.exists())
        self.assertEqual(Schedule.objects.count(), 1)

    def test_patient_cannot_cancel_another_patients_booking(self):
        self.book()
        appointment = Appointment.objects.get()
        self.assertEqual(Client().post(f'/appointment/{appointment.pk}/cancel').status_code, 403)
        appointment.refresh_from_db()
        self.assertEqual(appointment.status, 'booked')

    def test_booking_rechecks_displayed_session_and_fee(self):
        for changes in ({'start_time': '16:10'}, {'location': 'Room 2'}, {'fee': 1800}):
            page = self.guest.get(f'/doctor/{self.schedule["doctor_id"]}?patient_type=infertility')
            version = re.search(r'name="session_version_' + str(self.sid) + r'"\s+value="([a-f0-9]+)"', page.content.decode()).group(1)
            if 'fee' in changes:
                Doctor.objects.filter(pk=self.schedule['doctor_id']).update(**changes)
            else:
                Schedule.objects.filter(pk=self.sid).update(**changes)
            response = self.book(**{f'session_version_{self.sid}': version})
            self.assertContains(response, 'Review the updated appointment')
            self.assertContains(response, 'House 12, Tangail')
            self.assertFalse(Appointment.objects.exists())

    def test_malformed_session_version_returns_validation_error(self):
        response = self.book(**{f'session_version_{self.sid}': 'অবৈধ'})
        self.assertContains(response, 'Review the updated appointment')
        self.assertFalse(Appointment.objects.exists())

    def test_empty_session_edit_recalculates_automatic_times(self):
        values = {**self.schedule, 'id': self.sid, 'end_time': '18:00'}
        values.pop('interval')
        self.admin.post('/workspace/schedules', values)
        schedule = Schedule.objects.get(pk=self.sid)
        self.assertEqual((schedule.interval, schedule.capacity), (5, 24))

    def test_sixty_day_availability_uses_bounded_database_queries(self):
        doctor = Doctor.objects.get()
        Schedule.objects.bulk_create([Schedule(doctor=doctor, date=(now()+timedelta(days=index)).date(),
            start_time='16:00', end_time='17:00', interval=15, capacity=4, location='Room 1')
            for index in range(2, 61)])
        with CaptureQueriesContext(connection) as queries:
            response = self.guest.get(f'/doctor/{doctor.pk}?patient_type=infertility')
        self.assertEqual(response.status_code, 200)
        self.assertLessEqual(len(queries), 20)

    def test_hms_password_change_works_at_shared_login(self):
        identity = HospitalIdentity.objects.get(account__role='admin').administrator
        identity.password = generate_password_hash('ChangedFromHospital123!')
        identity.save(update_fields=['password'])
        client = Client()
        self.assertEqual(client.post('/login', {'email': 'admin@example.test', 'password': 'ChangedFromHospital123!'}).status_code, 302)
        self.assertEqual(client.get('/hospital/admin_portal').status_code, 200)

    def test_old_password_is_rejected_after_hospital_password_change(self):
        identity = HospitalIdentity.objects.get(account__role='admin').administrator
        identity.password = generate_password_hash('ChangedFromHospital123!')
        identity.save(update_fields=['password'])
        client = Client()
        self.assertEqual(client.post('/login', {'email': 'admin@example.test', 'password': PASSWORD}).status_code, 200)
        self.assertNotIn('care:uid', client.session)

    def test_hospital_destination_does_not_leak_into_appointment_login(self):
        client = Client()
        self.assertContains(client.get('/hospital/login', follow=True), 'name="workspace" value="hospital"')
        self.assertContains(client.get('/login'), 'name="workspace" value="appointments"')
        response = client.post('/login', {'email': 'admin@example.test', 'password': PASSWORD})
        self.assertEqual(response.url, '/portal')

    def test_signed_in_admin_can_switch_workspaces_without_logging_in_again(self):
        self.assertEqual(self.admin.get('/hospital/login', follow=True).request['PATH_INFO'], '/hospital/admin_portal')
        self.assertEqual(self.admin.get('/login').url, '/portal')

    def test_queue_allows_one_serving_patient_per_session(self):
        self.book(slot=0)
        self.book(Client(), patient_name='Second Patient', slot=1)
        first, second = Appointment.objects.order_by('id')
        with patch('care.views.now', return_value=datetime.fromisoformat(self.day + 'T16:01')):
            self.admin.post('/workspace/appointments', {'id': first.pk, 'action': 'status', 'status': 'serving'})
            self.admin.post('/workspace/appointments', {'id': second.pk, 'action': 'status', 'status': 'serving'})
            self.assertEqual(Appointment.objects.filter(status='serving').count(), 1)
            self.admin.post('/workspace/appointments', {'id': first.pk, 'action': 'status', 'status': 'completed'})
            self.admin.post('/workspace/appointments', {'id': second.pk, 'action': 'status', 'status': 'serving'})
        first.refresh_from_db(); second.refresh_from_db()
        self.assertEqual((first.status, second.status), ('completed', 'serving'))

    def test_staff_revocation_is_checked_on_next_request(self):
        account = Account.objects.create(name='Staff', email='staff@example.test', role='staff', password_hash=generate_password_hash(PASSWORD), permissions='["appointments"]')
        client = Client()
        client.post('/login', {'email': account.email, 'password': PASSWORD})
        self.assertEqual(client.get('/workspace/appointments').status_code, 200)
        Account.objects.filter(pk=account.pk).update(permissions='[]')
        self.assertEqual(client.get('/workspace/appointments').status_code, 403)

    def test_hospital_logout_requires_post_and_clears_shared_login(self):
        self.assertEqual(self.admin.get('/hospital/logout').status_code, 405)
        self.assertEqual(self.admin.post('/hospital/logout').status_code, 302)
        self.assertNotIn('care:uid', self.admin.session)
        self.assertNotIn('user_id', self.admin.session)

    def test_login_throttle_applies_to_shared_staff_login(self):
        client = Client()
        for attempt in range(10):
            client.post('/login', {'email': 'missing@example.test', 'password': 'incorrect'})
        self.assertEqual(client.post('/login', {'email': 'admin@example.test', 'password': PASSWORD}).status_code, 429)

    def test_deleted_hms_staff_account_cannot_recreate_access(self):
        from hospital.compat import db
        account = Account.objects.create(name='Staff', email='staff@example.test', role='staff', password_hash=generate_password_hash(PASSWORD), permissions='["appointments"]')
        client = Client()
        client.post('/login', {'email': account.email, 'password': PASSWORD})
        link = HospitalIdentity.objects.get(account=account)
        db.execute('DELETE FROM users WHERE id=?', (link.staff_id,))
        account.refresh_from_db()
        self.assertEqual(account.active, 0)
        self.assertFalse(HospitalIdentity.objects.filter(account=account).exists())
        self.assertEqual(client.get('/workspace/appointments').status_code, 302)

    def test_hms_doctor_pause_updates_booking_profile(self):
        from hospital.compat import db
        doctor = Doctor.objects.get()
        db.execute('UPDATE doctors SET is_active=0 WHERE id=?', (doctor.hms_doctor_id,))
        doctor.refresh_from_db()
        self.assertEqual(doctor.active, 0)
        self.assertEqual(self.book().status_code, 404)


class PostgreSQLConcurrencyTests(TransactionTestCase):
    reset_sequences = True

    def setUp(self):
        seed_defaults()
        account = Account.objects.create(name='Admin', email='admin@example.test', role='admin', password_hash=generate_password_hash(PASSWORD))
        user = Account.objects.create(name='Dr Race', email='race@example.test', role='doctor', password_hash=generate_password_hash(PASSWORD))
        doctor = Doctor.objects.create(user=user, specialty='Obstetrics', qualification='MBBS', fee=1000)
        day = (now() + timedelta(days=1)).date()
        self.schedule = Schedule.objects.create(doctor=doctor, date=day, start_time='16:00', end_time='17:00', interval=15, capacity=4, location='Room 1')
        DayLimit.objects.create(doctor=doctor, date=day, max_patients=1)

    def test_last_daily_place_is_atomic_on_postgresql(self):
        if connection.vendor != 'postgresql':
            self.skipTest('Requires real PostgreSQL row locking')
        def book(index):
            try:
                return Client().post(f'/book/{self.schedule.pk}', {'patient_type': 'infertility', 'patient_name': f'Race {index}',
                       'phone': f'0171234567{index}', 'age': 30, 'patient_status': 'new', 'patient_address': 'Tangail', 'slot': 'auto'}).status_code
            finally:
                connections.close_all()
        with ThreadPoolExecutor(max_workers=2) as pool:
            statuses = list(pool.map(book, range(2)))
        self.assertEqual(statuses.count(302), 1)
        self.assertEqual(Appointment.objects.count(), 1)

    def test_two_patients_cannot_reserve_the_same_explicit_time(self):
        if connection.vendor != 'postgresql':
            self.skipTest('Requires real PostgreSQL row locking')
        DayLimit.objects.update(max_patients=2)
        def book(index):
            try:
                return Client().post(f'/book/{self.schedule.pk}', {
                    'patient_type': 'infertility', 'patient_status': 'new',
                    'patient_name': f'Patient {index}', 'phone': f'0171234567{index}',
                    'patient_address': 'Tangail', 'age': 30, 'slot': 0,
                }).status_code
            finally:
                connections.close_all()
        with ThreadPoolExecutor(max_workers=2) as pool:
            statuses = list(pool.map(book, range(2)))
        self.assertEqual(sorted(statuses), [200, 302])
        self.assertEqual(Appointment.objects.get().slot, 0)
        self.assertEqual(AppointmentDetail.objects.count(), 1)

    def test_staff_and_guest_cannot_duplicate_the_same_patient(self):
        if connection.vendor != 'postgresql':
            self.skipTest('Requires real PostgreSQL row locking')
        DayLimit.objects.update(max_patients=2)
        staff = Account.objects.create(name='Reception', email='reception@example.test', role='staff',
            permissions='["appointments"]', password_hash=generate_password_hash(PASSWORD))
        staff_client = Client()
        staff_client.post('/login', {'email': staff.email, 'password': PASSWORD})
        def book(index):
            try:
                client = Client()
                if index == 0:
                    client.cookies = staff_client.cookies.copy()
                return client.post(f'/book/{self.schedule.pk}', {
                    'patient_type': 'infertility', 'patient_status': 'new',
                    'patient_name': 'Same Patient' if index == 0 else ' SAME  PATIENT ',
                    'phone': '01712345678' if index == 0 else '+8801712345678',
                    'patient_address': 'Tangail', 'age': 30, 'slot': 'auto',
                }).status_code
            finally:
                connections.close_all()
        with ThreadPoolExecutor(max_workers=2) as pool:
            statuses = list(pool.map(book, range(2)))
        self.assertEqual(sorted(statuses), [200, 302])
        self.assertEqual(Appointment.objects.count(), 1)
        self.assertEqual(AppointmentDetail.objects.count(), 1)

    def test_concurrent_next_available_allocates_distinct_slots(self):
        if connection.vendor != 'postgresql':
            self.skipTest('Requires real PostgreSQL row locking')
        DayLimit.objects.update(max_patients=2)
        def book(index):
            try:
                return Client().post(f'/book/{self.schedule.pk}', {'patient_type': 'infertility', 'patient_name': f'Race {index}',
                       'phone': f'0171234567{index}', 'age': 30, 'patient_status': 'new', 'patient_address': 'Tangail', 'slot': 'auto'}).status_code
            finally:
                connections.close_all()
        with ThreadPoolExecutor(max_workers=2) as pool:
            statuses = list(pool.map(book, range(2)))
        self.assertEqual(statuses, [302, 302])
        self.assertEqual(set(Appointment.objects.values_list('slot', flat=True)), {0, 1})

    def test_daily_limit_is_atomic_across_two_sessions(self):
        if connection.vendor != 'postgresql':
            self.skipTest('Requires real PostgreSQL row locking')
        second = Schedule.objects.create(doctor=self.schedule.doctor, date=self.schedule.date, start_time='18:00',
                    end_time='19:00', interval=15, capacity=4, location='Room 1')
        ids = [self.schedule.pk, second.pk]
        def book(index):
            try:
                return Client().post(f'/book/{ids[index]}', {'patient_type': 'infertility', 'patient_name': f'Race {index}',
                       'phone': f'0171234567{index}', 'age': 30, 'patient_status': 'new', 'patient_address': 'Tangail', 'slot': 'auto'}).status_code
            finally:
                connections.close_all()
        with ThreadPoolExecutor(max_workers=2) as pool:
            statuses = list(pool.map(book, range(2)))
        self.assertEqual(statuses.count(302), 1)
        self.assertEqual(Appointment.objects.count(), 1)
