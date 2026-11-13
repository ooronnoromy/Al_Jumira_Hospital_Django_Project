from datetime import datetime
from unittest.mock import patch

from django.test import Client, TestCase
from django.urls import reverse

from hospital.models import Admin, Doctor as HospitalDoctor, Patient, PatientVisitReturn
from .models import Account, Appointment, DayLimit, Doctor, Schedule
from .registration_capacity import registration_occupancy
from .patient_serials import next_daily_serial, next_desk_ticket
from .tests import seed_defaults


@patch('care.views.now', return_value=datetime(2026, 11, 4, 0, 30))
class RegistrationCapacityTests(TestCase):
    def setUp(self):
        seed_defaults()
        self.admin = Admin.objects.create(username='capacity-admin', password='unused')
        hms = HospitalDoctor.objects.create(name='Dr Shared', experience=5, consultation_fee=500)
        account = Account.objects.create(name='Dr Shared', email='shared@example.test',
            role='doctor', password_hash='unused')
        self.doctor = Doctor.objects.create(user=account, hms_doctor=hms,
            specialty='Maternity', qualification='MBBS', fee=500)
        self.morning = Schedule.objects.create(doctor=self.doctor, date='2026-11-04',
            start_time='10:00', end_time='14:00', interval=8, capacity=25, location='Room 1')
        self.evening = Schedule.objects.create(doctor=self.doctor, date='2026-11-04',
            start_time='16:00', end_time='19:00', interval=10, capacity=10, location='Room 1')
        DayLimit.objects.create(doctor=self.doctor, date='2026-11-04', shift='morning', max_patients=25)

    def registrations(self, count, stamp='2026-11-04 00:10:00', **values):
        return [Patient.objects.create(name=f'Walk in {i}', age=28, gender='Female',
            phone=f'01700000{i:03d}', daily_patient_id=i+1, doctor_name='Dr Shared',
            created_at=stamp, **values) for i in range(count)]

    def page(self, patient_type='pregnant'):
        return self.client.get(f'/doctor/{self.doctor.pk}',
            {'date': '2026-11-04', 'patient_type': patient_type})

    def booking(self, slot='auto', **values):
        return self.client.post(f'/book/{self.morning.pk}', {
            'patient_name': 'Online Patient', 'patient_type': 'pregnant',
            'patient_status': 'new', 'phone': '01912345678', 'age': '25',
            'patient_address': 'Tangail', 'slot': slot, **values,
        })

    def test_eight_registered_patients_leave_seventeen_of_twenty_five_places(self, _now):
        self.registrations(8)
        response = self.page()
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, '17 slots available')
        self.assertContains(response, 'aria-label="8 of 25 booked"')
        self.assertNotContains(response, f'value="{self.morning.pk}:0"')
        self.assertContains(response, f'value="{self.morning.pk}:8"')

    def test_booking_uses_remaining_capacity_and_rejects_occupied_registration_slot(self, _now):
        self.registrations(8)
        self.assertEqual(self.booking(slot='0').status_code, 200)
        self.assertFalse(Appointment.objects.exists())
        self.assertEqual(self.booking().status_code, 302)
        self.assertEqual(Appointment.objects.get().slot, 8)
        self.assertContains(self.page(), '16 slots available')

    def test_registration_of_online_patient_does_not_consume_a_second_place(self, _now):
        patients = self.registrations(8)
        Appointment.objects.create(token='matched-booking', guest_key='guest',
            schedule=self.morning, serial=1, slot=0, patient_name=patients[0].name.upper(),
            phone='+880' + patients[0].phone[1:], age=28, fee=500,
            doctor_name='Dr Shared', specialty='Maternity', location='Room 1')
        self.assertContains(self.page(), '17 slots available')
        self.assertContains(self.page(), 'aria-label="8 of 25 booked"')

    def test_returns_other_doctors_and_other_dates_do_not_use_capacity(self, _now):
        patients = self.registrations(8)
        PatientVisitReturn.objects.create(patient=patients[0], return_no='RETURN-CAPACITY',
            patient_name=patients[0].name, return_date='2026-11-04', created_at='2026-11-04 00:20:00')
        self.registrations(1, stamp='2026-11-03 10:00:00')
        Patient.objects.create(name='Other doctor visit', age=28, gender='Female', phone='01712345678',
            daily_patient_id=99, doctor_name='Dr Other', created_at='2026-11-04 00:10:00')
        self.assertContains(self.page(), '18 slots available')

    def test_morning_session_can_include_noon_and_evening_capacity_stays_separate(self, _now):
        self.registrations(8, stamp='2026-11-04 13:00:00')
        self.assertContains(self.page(), '17 slots available')
        self.assertContains(self.page('infertility'), '10 slots available')

    def test_full_registered_session_cannot_be_booked_online(self, _now):
        self.registrations(25)
        response = self.booking()
        self.assertEqual(response.status_code, 200)
        self.assertFalse(Appointment.objects.exists())
        self.assertContains(response, 'reached the patient limit for this shift')

    def test_evening_registration_uses_evening_session(self, _now):
        self.registrations(3, stamp='2026-11-04 15:00:00')
        occupancy = registration_occupancy(self.doctor.pk, day='2026-11-04')
        self.assertEqual(occupancy['sessions'][self.evening.pk], 3)
        self.assertEqual(occupancy['sessions'][self.morning.pk], 0)
        self.assertContains(self.page(), '25 slots available')
        self.assertContains(self.page('infertility'), '7 slots available')

    def test_online_serials_start_at_one_regardless_of_desk_tickets(self, _now):
        self.registrations(7)  # desk tickets 1-7 still use 7 of the 25 places
        first = self.booking()
        self.assertEqual(first.status_code, 302)
        self.assertContains(self.client.get(first.url), '<strong>01</strong>')
        second = self.booking(patient_name='Second Online', phone='01912345679')
        self.assertEqual(second.status_code, 302)
        self.assertContains(self.client.get(second.url), '<strong>02</strong>')
        self.assertEqual(list(Appointment.objects.order_by('id').values_list('serial', 'slot')), [(1, 7), (2, 8)])

    def desk_client(self):
        client = Client()
        session = client.session
        session['user_id'], session['role'] = self.admin.pk, 'admin'
        session.save()
        return client

    def desk_register(self, client, name, phone, appointment_id=''):
        return client.post(reverse('add_patient'), {
            'name': name, 'age': '28', 'gender': 'Female', 'phone': phone,
            'blood_group': 'A+', 'address': 'Tangail', 'patient_status': 'NEW',
            'doctor_name': 'Dr Shared', 'save_action': 'save_print', 'appointment_id': appointment_id,
        }, HTTP_X_REQUESTED_WITH='XMLHttpRequest')

    def test_desk_ticket_starts_at_one_and_booking_number_is_serial_no(self, _now):
        # Real hospital date: registrations are stamped with the real clock.
        from hospital.legacy_views import current_calendar_date_text
        today = current_calendar_date_text()
        session = Schedule.objects.create(doctor=self.doctor, date=today, start_time='10:00',
            end_time='14:00', interval=10, capacity=25, location='Room 1')
        booked = [Appointment.objects.create(token=f'booked-{index}', guest_key='guest',
            schedule=session, serial=index + 1, slot=index,
            patient_name=f'Online {index}', phone=f'0191234{index:04d}',
            age=28, fee=500, doctor_name='Dr Shared', specialty='Maternity', location='Room 1')
            for index in range(12)]
        client = self.desk_client()
        self.assertContains(client.get(reverse('patients_registration')), 'id="dailyTicketNo">1</div>')
        first = self.desk_register(client, 'Online 0', '01912340000', appointment_id=booked[0].pk)
        walk_in = self.desk_register(client, 'Walk in', '01812345678')
        fifth = self.desk_register(client, 'Online 4', '01912340004', appointment_id=booked[4].pk)
        self.assertEqual([r.json()['ticket_no'] for r in (first, walk_in, fifth)], [1, 2, 3])
        self.assertEqual(fifth.json()['next_daily_ticket_no'], 4)
        self.assertEqual({p.name: p.serial_no for p in Patient.objects.filter(created_at__startswith=today)},
                         {'Online 0': '1', 'Walk in': '', 'Online 4': '5'})

    def test_issued_numbers_are_not_reused_after_return_and_reset_next_day(self, _now):
        patients = self.registrations(7)
        PatientVisitReturn.objects.create(patient=patients[-1], return_no='RETURN-SERIAL',
            patient_name=patients[-1].name, return_date='2026-11-04', created_at='2026-11-04 00:20:00')
        self.assertEqual(next_desk_ticket('2026-11-04'), 8)
        self.assertEqual(next_desk_ticket('2026-11-05'), 1)
        self.assertEqual(next_daily_serial('2026-11-04'), 1)  # desk tickets do not use booking serials
