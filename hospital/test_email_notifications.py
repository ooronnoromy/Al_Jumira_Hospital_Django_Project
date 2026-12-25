"""Owner emails: what is sent, only once, at the right time, without patient names."""
import smtplib
from datetime import datetime, timedelta
from io import StringIO
from unittest import mock

from django.core import mail
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.urls import reverse

from .email_notifications import change_state, read_state, run_check
from .legacy_views import current_app_datetime
from .models import (Admin, DailyExpense, DueSettlement, Log, MedicineReturn, MedicineSale, Patient, TestBill,
                     TestBillItem, TestBillReturn)
from .notification_settings import DEFAULTS, get_notification_settings

NOW = datetime(2026, 12, 25, 15, 0)


@override_settings(ROOT_URLCONF='pulse_hms.hospital_test_urls', EMAIL_HOST='smtp.example.com', EMAIL_HOST_USER='h@example.com',
                   EMAIL_HOST_PASSWORD='x', CARE_PUBLIC_BASE_URL='https://hospital.example.com')
class EmailNotificationTests(TestCase):
    def setUp(self):
        session = self.client.session
        session['user_id'], session['role'] = Admin.objects.create(username='mail-admin', password='x').pk, 'admin'
        session.save()
        self.patient = Patient.objects.create(name='Secret Person', age=40, gender='Male', phone='01711111111')
        self.save(email_on=True, email_to='owner@example.com, second@example.com')
        self.start(NOW)

    def start(self, moment):
        change_state(since=(moment - timedelta(hours=1)).strftime('%Y-%m-%d %H:%M:%S'), daily='2026-12-25')

    def save(self, action='save', **changes):
        data = {**DEFAULTS, 'tests_off': '', 'email_to': '', **changes, 'action': action}
        return self.client.post(reverse('notification_settings'), {k: '1' if v is True else v for k, v in data.items() if v is not False})

    def at(self, minutes=-5):
        return (NOW + timedelta(minutes=minutes)).strftime('%Y-%m-%d %H:%M:%S')

    def bill(self, number, minutes=-5, **values):
        return TestBill.objects.create(invoice_no=number, patient=self.patient, created_at=self.at(minutes), **values)

    def refund(self, number='INV-1', minutes=-5):
        bill = self.bill(number, minutes, sample_status='Returned')
        return TestBillReturn.objects.create(return_no='R-' + number, test_bill=bill, invoice_no=number, patient_id=self.patient.pk,
            patient_name='Secret Person', refund_amount=500, reason='Wrong test', return_date='2026-12-25', created_at=self.at(minutes))

    def test_refund_is_emailed_once_without_patient_details(self):
        self.refund()
        self.assertIn('1 refund', run_check(NOW))
        run_check(NOW + timedelta(minutes=5))
        self.assertEqual(len(mail.outbox), 1)
        message = mail.outbox[0]
        self.assertEqual(message.subject, 'Al-Jumira Hospital: 1 refund')
        self.assertEqual((message.to, message.bcc), (['owner@example.com'], ['second@example.com']))
        for body in (message.body, message.alternatives[0][0]):
            for text in ('INV-1', 'Tk 500.00', 'Wrong test', 'https://hospital.example.com'):
                self.assertIn(text, body)
            self.assertNotIn('Secret', body)
            self.assertNotIn('01711111111', body)

    def test_only_events_after_email_was_turned_on(self):
        self.refund(minutes=-120)
        self.assertEqual(run_check(NOW), 'nothing new')
        self.assertEqual(mail.outbox, [])

    def test_late_result_uses_the_waiting_time_and_is_sent_once(self):
        TestBillItem.objects.create(test_bill=self.bill('INV-9', -61), test_name='CBC')
        TestBillItem.objects.create(test_bill=self.bill('INV-10', -30), test_name='TSH')
        run_check(NOW)
        run_check(NOW + timedelta(minutes=10))
        self.assertEqual([m.subject for m in mail.outbox], ['Al-Jumira Hospital: 1 late test result'])
        self.assertIn('INV-9: CBC', mail.outbox[0].body)
        self.assertNotIn('Secret', mail.outbox[0].body)

    def test_limits_and_switches(self):
        self.save(email_on=True, email_to='owner@example.com', discount_limit=300, expense_limit=2000, email_access=False)
        self.start(NOW)
        self.bill('INV-SMALL', discount_amount=299)
        big = self.bill('INV-BIG', discount_amount=700)
        DueSettlement.objects.create(source='pathology', source_id=big.pk, previous_due=400, collection_amount=0, discount_amount=350,
                                     remaining_due=50, payment_method='Cash', collected_by='x', created_at=self.at())
        for amount in (1999, 2500):
            DailyExpense.objects.create(expense_date='2026-12-25', category='Oxygen', amount=amount, created_at=self.at())
        Log.objects.create(role='admin', action='Employee account deleted: rina (r@example.com)', timestamp=self.at())
        run_check(NOW)
        body = mail.outbox[0].body
        self.assertEqual(mail.outbox[0].subject, 'Al-Jumira Hospital: 2 large discounts, 1 large expense')
        self.assertEqual(body.count('Tk 350.00'), 2)  # the bill's own part and the later due discount
        self.assertIn('Tk 2,500.00', body)
        self.assertNotIn('INV-SMALL', body)
        self.assertNotIn('rina', body)
        # Turning a kind on later does not bring up what happened while it was off.
        self.save(email_on=True, email_to='owner@example.com')
        self.assertEqual(run_check(NOW + timedelta(minutes=5)), 'nothing new')

    def test_account_and_deletion_alerts_hide_personal_details(self):
        for action in ('Employee account deleted: rina (r@example.com)', 'Patient deleted: Secret Person (01711111111)', 'Patient created: Secret Person'):
            Log.objects.create(role='admin', actor_name='boss', action=action, timestamp=self.at())
        run_check(NOW)
        body = mail.outbox[0].body
        self.assertIn('Employee account deleted: rina', body)
        self.assertIn('A patient record was deleted', body)
        self.assertIn('By boss', body)
        for text in ('Secret', 'r@example.com', '01711111111'):
            self.assertNotIn(text, body)

    def test_daily_statement_time_figures_and_once_a_day(self):
        self.bill('INV-1', total_amount=1000, received_amount=800, due_amount=200, payment_method='Bkash')
        sale = MedicineSale.objects.create(invoice_no='MS-1', customer_name='Secret', grand_total=338, received_amount=500, sale_date='2026-12-25', created_at=self.at())
        MedicineReturn.objects.create(return_no='MR-1', sale=sale, invoice_no='MS-1', customer_name='Secret', refund_amount=38, return_date='2026-12-25', created_at=self.at())
        DailyExpense.objects.create(expense_date='2026-12-25', category='Tea', amount=100, created_at=self.at())
        change_state(daily='2026-12-24')
        run_check(NOW)
        mail.outbox.clear()
        run_check(NOW.replace(hour=20, minute=59))
        self.assertEqual(mail.outbox, [])
        run_check(NOW.replace(hour=21, minute=2))
        run_check(NOW.replace(hour=21, minute=7))
        self.assertEqual([m.subject for m in mail.outbox], ['Al-Jumira Hospital: Daily cash statement, 25 Dec 2026'])
        body = mail.outbox[0].body
        for text in ('Received by Bkash: Tk 800.00', 'Net cash: Tk 700.00', 'All unpaid dues to date: Tk 200.00', 'until 9:02 PM',
                     'Net sales (1 sale): Tk 300.00', 'Money received after refunds: Tk 300.00', 'daily-closing?date=2026-12-25'):
            self.assertIn(text, body)

    def test_missed_statement_is_sent_later_and_morning_time_covers_the_day_before(self):
        change_state(daily='2026-12-24')
        run_check(datetime(2026, 12, 26, 8, 0))  # the server was off at 21:00
        self.assertIn('25 Dec 2026', mail.outbox[0].subject)
        self.assertNotIn('until', mail.outbox[0].body)
        self.save(email_on=True, email_to='owner@example.com', daily_time='08:30')
        run_check(datetime(2026, 12, 27, 8, 31))
        self.assertIn('26 Dec 2026', mail.outbox[1].subject)

    def test_failed_email_is_tried_again_and_the_page_explains(self):
        self.refund()
        with mock.patch('hospital.email_notifications.EmailMultiAlternatives.send', side_effect=smtplib.SMTPAuthenticationError(535, b'raw reply')):
            self.assertIn('not sent', run_check(NOW))
        page = self.client.get(reverse('notification_settings'))
        self.assertContains(page, 'refused the sign-in')
        self.assertNotContains(page, 'raw reply')
        self.assertEqual(run_check(NOW + timedelta(minutes=5)), 'waiting before trying again')
        run_check(NOW + timedelta(minutes=31))
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(read_state()['problem'], '')

    def test_off_or_not_set_up_sends_nothing(self):
        self.refund()
        with override_settings(EMAIL_HOST_PASSWORD=''):
            self.assertIn('not set up', run_check(NOW))
            self.assertContains(self.client.get(reverse('notification_settings')), 'Email account not set up')
        self.save(email_on=False, email_to='owner@example.com')
        self.assertEqual(run_check(NOW), 'email is off')
        self.assertEqual(mail.outbox, [])

    def test_settings_validation_and_test_email(self):
        for address in ('', 'wrong', 'a@b.com\nBcc: x', ','.join(f'a{i}@example.com' for i in range(6))):
            with self.subTest(address=address):
                self.assertEqual(self.save(email_on=True, email_to=address).status_code, 400)
        self.assertEqual(self.save('test', email_to='').status_code, 400)
        self.assertEqual(self.save(daily_time='25:00').status_code, 400)
        response = self.save('test', email_to='new@example.com')
        self.assertContains(self.client.get(response['Location']), 'The test email was sent')
        self.assertEqual(mail.outbox[0].to, ['new@example.com'])
        self.assertEqual(get_notification_settings()['email_to'], ['new@example.com'])
        with mock.patch('hospital.email_notifications.EmailMultiAlternatives.send', side_effect=TimeoutError):
            response = self.save('test', email_to='new@example.com')
        self.assertContains(self.client.get(response['Location']), 'could not be reached')

    def test_command_runs_one_check(self):
        out = StringIO()
        change_state(daily=current_app_datetime().strftime('%Y-%m-%d'))
        call_command('send_notification_emails', stdout=out)
        self.assertIn('nothing new', out.getvalue())
