from django.test import TestCase, override_settings
from django.urls import reverse

from hospital.models import Admin, Doctor, Patient


@override_settings(ROOT_URLCONF='pulse_hms.hospital_test_urls')
class RegistrationPrintTests(TestCase):
    def setUp(self):
        admin = Admin.objects.create(username='registration-print', password='unused')
        session = self.client.session
        session['user_id'], session['role'] = admin.pk, 'admin'
        session.save()
        self.doctor = Doctor.objects.create(name='Dr Receipt', experience=5,
            designation='MBBS', consultation_fee=500)
        self.values = {
            'name': 'Receipt Patient', 'age': '28', 'age_unit': 'Y',
            'gender': 'Female', 'phone': '01712345678', 'blood_group': 'A+',
            'address': 'Receipt address', 'patient_status': 'NEW',
            'doctor_name': self.doctor.name, 'doctor_paid_amount': '300',
            'referer_name': 'Self', 'save_action': 'save_print',
        }

    def test_background_save_returns_receipt_without_redirecting_registration(self):
        for paper in ('a5', 'thermal'):
            with self.subTest(paper=paper):
                response = self.client.post(reverse('add_patient'),
                    {**self.values, 'print_format': paper},
                    HTTP_X_REQUESTED_WITH='XMLHttpRequest')
                self.assertEqual(response.status_code, 200)
                self.assertNotIn('Location', response)
                data = response.json()
                self.assertTrue(data['success'])
                self.assertEqual(data['next_daily_ticket_no'], data['ticket_no'] + 1)
                self.assertIn(f'print_format={paper}', data['print_url'])
                patient = Patient.objects.get(pk=data['patient_id'])
                self.assertEqual(patient.doctor_fee, 500)
                self.assertEqual(patient.doctor_due_amount, 200)
                receipt = self.client.get(data['print_url'] + '&registration_print=1')
                self.assertContains(receipt, 'Receipt Patient')
                self.assertContains(receipt, 'window.close()')

    def test_ticket_seven_advances_to_eight_for_both_save_actions(self):
        from hospital.legacy_views import current_calendar_date_text

        for action in ('register', 'save_print'):
            with self.subTest(action=action):
                Patient.objects.all().delete()
                Patient.objects.create(name='Previous patient', age=28, gender='Female',
                    phone='01712345678', daily_patient_id=6,
                    created_at=current_calendar_date_text() + ' 00:00:00')
                page = self.client.get(reverse('patients_registration'))
                self.assertContains(page, 'id="dailyTicketNo">7</div>')
                response = self.client.post(reverse('add_patient'),
                    {**self.values, 'save_action': action},
                    HTTP_X_REQUESTED_WITH='XMLHttpRequest')
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.json()['ticket_no'], 7)
                self.assertEqual(response.json()['next_daily_ticket_no'], 8)
                page = self.client.get(reverse('patients_registration'))
                self.assertContains(page, 'id="dailyTicketNo">8</div>')

    def test_regular_save_redirect_shows_next_ticket(self):
        response = self.client.post(reverse('add_patient'),
            {**self.values, 'save_action': 'register'}, follow=True)
        self.assertContains(response, 'id="dailyTicketNo">2</div>')

    def test_daily_list_due_badge_tracks_current_and_earlier_visit_dues(self):
        from hospital.models import TestBill, TestBillReturn

        original = Patient.objects.create(name='Due Patient', age=28, gender='Female',
            phone='01712345678', created_at='2026-10-29 10:00:00', doctor_due_amount=200)
        Patient.objects.create(name='Due Patient', age=28, gender='Female',
            phone=original.phone, source_patient_id=original.pk,
            created_at='2026-10-30 10:00:00')
        query = {'view': 'list', 'date': '2026-10-30'}
        url = reverse('patients_registration')
        badge = 'class="patient-due-indicator"'
        self.assertContains(self.client.get(url, query), badge, count=1)
        Patient.objects.filter(pk=original.pk).update(doctor_due_amount=0)
        self.assertNotContains(self.client.get(url, query), badge)
        bill = TestBill.objects.create(patient=original, invoice_no='LIST-DUE',
            due_amount=50, created_at='2026-10-29 11:00:00')
        self.assertContains(self.client.get(url, query), badge, count=1)
        TestBillReturn.objects.create(test_bill=bill, return_no='LIST-RETURN',
            invoice_no=bill.invoice_no, patient_id=original.pk, patient_name=original.name,
            return_date='2026-10-30', created_at='2026-10-30 12:00:00')
        self.assertNotContains(self.client.get(url, query), badge)

    def test_uhid_stays_serial_after_failed_or_rolled_back_inserts(self):
        from django.db import connection

        start = (Patient.objects.order_by('-id').values_list('id', flat=True).first() or 0)
        # Burn sequence numbers, as rolled-back registrations or test runs do.
        if connection.vendor == 'postgresql':
            with connection.cursor() as cursor:
                cursor.execute("SELECT nextval(pg_get_serial_sequence('patients', 'id')) "
                               "FROM generate_series(1, 25)")
        ids = []
        for name in ('First New', 'Second New'):
            response = self.client.post(reverse('add_patient'), {**self.values, 'name': name},
                                        HTTP_X_REQUESTED_WITH='XMLHttpRequest')
            ids.append(response.json()['patient_id'])
        self.assertEqual(ids, [start + 1, start + 2])
        # Other inserts that use the sequence continue after the serial ids.
        other = Patient.objects.create(name='Sequence user', age=1, gender='Male', phone='0170000000')
        self.assertGreater(other.pk, start + 2)

    def test_invalid_background_save_returns_message_without_creating_patient(self):
        response = self.client.post(reverse('add_patient'), {**self.values, 'phone': 'invalid'},
            HTTP_X_REQUESTED_WITH='XMLHttpRequest')
        self.assertEqual(response.status_code, 400)
        self.assertFalse(response.json()['success'])
        self.assertEqual(response.json()['error'], 'Please enter a valid phone number.')
        self.assertFalse(Patient.objects.exists())
