from datetime import date
from decimal import Decimal

from django.test import TestCase, override_settings
from django.urls import reverse

from .models import (Admin, Admission, DailyExpense, DischargeBill, Doctor, DoctorFeeDueCollection, MedicineSale,
                     Patient, Service, TestBill, TestBillItem, TestBillReturn, User, UserPermission)
from . import owner_dashboard as od

START, END = date(2026, 10, 1), date(2026, 10, 31)


@override_settings(ROOT_URLCONF='pulse_hms.hospital_test_urls')
class OwnerDashboardTests(TestCase):
    def setUp(self):
        self.admin = Admin.objects.create(username='owner', password='unused')
        self.sign_in(self.admin.pk, 'admin')
        doctor = Doctor.objects.create(name='Dr One', department='Medicine', experience=5)
        self.ticket = Patient.objects.create(name='Ticket patient', age=30, phone='01700000000', doctor_name='Dr One',
                                             doctor_fee=1000, doctor_paid_amount=800, doctor_due_amount=200,
                                             doctor_payment_method='Bkash', created_at='2026-10-10 10:15:00')
        DoctorFeeDueCollection.objects.create(patient=self.ticket, previous_due=400, collection_amount=200, remaining_due=200,
                                              payment_method='Cash', created_at='2026-10-12 09:30:00')
        Patient.objects.create(name='Returning', age=40, phone='01800000000', doctor_name='Dr Two', doctor_fee=500,
                               doctor_paid_amount=500, source_patient_id=self.ticket.pk, created_at='2026-10-11 10:40:00')
        cbc = Service.objects.create(name='CBC', price=400)
        bill = TestBill.objects.create(patient=self.ticket, invoice_no='T-1', doctor_name='Dr One', total_amount=800,
                                       received_amount=800, due_amount=0, payment_method='Cash', created_at='2026-10-11 11:30:00')
        TestBillItem.objects.create(test_bill=bill, service=cbc, test_name='CBC', price=400)
        TestBillItem.objects.create(test_bill=bill, service=cbc, test_name='CBC', price=400)
        returned = TestBill.objects.create(patient=self.ticket, invoice_no='T-2', doctor_name='Dr One', total_amount=300,
                                           received_amount=300, due_amount=0, payment_method='Cash', created_at='2026-10-11 12:00:00')
        TestBillItem.objects.create(test_bill=returned, test_name='X-ray', price=300)
        TestBillReturn.objects.create(test_bill=returned, patient_id=self.ticket.pk, invoice_no='T-2', return_no='TR-1',
                                      original_total_amount=300, original_received_amount=300, refund_amount=300,
                                      return_date='2026-10-12', created_at='2026-10-12 12:00:00')
        admission = Admission.objects.create(patient=self.ticket, doctor=doctor, admission_date='2026-10-13', ward='Room',
                                             bed_number='', room_number='102', reason='Fever', admission_fee=500,
                                             created_at='2026-10-13 14:00:00')
        DischargeBill.objects.create(admission=admission, patient=self.ticket, bill_no='D-1', gross_amount=2000,
                                     paid_amount=1500, due_amount=500, payment_method='Card',
                                     created_at='2026-10-15 16:00:00', updated_at='2026-10-15 16:00:00')
        DailyExpense.objects.create(expense_date='2026-10-12', category='Supplies', amount=100, payment_method='Cash',
                                    created_at='2026-10-12 18:00:00')
        MedicineSale.objects.create(invoice_no='M-1', customer_name='Walk in', grand_total=250, sale_date='2026-10-14',
                                    created_at='2026-10-14 10:00:00')
        Patient.objects.create(name='Outside', age=20, doctor_fee=9000, doctor_paid_amount=9000, created_at='2026-09-30 10:00:00')

    def sign_in(self, user_id, role):
        session = self.client.session
        session['user_id'], session['role'] = user_id, role
        session.save()

    def test_every_breakdown_adds_up_to_the_all_transactions_totals(self):
        report = od.ledger(START, END)
        rows = report['transaction_rows']
        doctors, totals = od.doctor_income(rows)
        self.assertEqual(totals['total'], report['total_billing'])
        self.assertEqual(totals['collected'], report['total_collected'])
        methods, refunds = od.collections_by_method(rows)
        self.assertEqual(sum(m['amount'] for m in methods) - refunds, report['total_collected'])
        self.assertEqual(refunds, Decimal('300'))
        trend = od.trend(rows, START, END)
        self.assertEqual(len(trend['buckets']), 31)
        self.assertEqual(sum(b['billing'] for b in trend['buckets']), report['total_billing'])
        self.assertEqual(sum(b['collection'] for b in trend['buckets']), report['total_collected'])
        self.assertEqual(sum(b['expense'] for b in trend['buckets']), report['expense_total'])

    def test_doctor_columns_tests_hours_and_activity(self):
        rows = od.ledger(START, END)['transaction_rows']
        doctors = {row['name']: row for row in od.doctor_income(rows)[0]}
        one = doctors['Dr One']
        self.assertEqual(one['tickets'], 1)
        self.assertEqual(one['consultation'], Decimal('1000'))
        self.assertEqual(one['pathology'], Decimal('800'))  # The returned bill nets to zero.
        self.assertEqual(one['inpatient'], Decimal('2500'))
        self.assertEqual(doctors['Dr Two']['consultation'], Decimal('500'))
        tests = od.top_tests(START, END)
        self.assertEqual([(t['name'], t['uses']) for t in tests], [('CBC', 2)])
        heat = od.busiest_hours(rows)
        self.assertEqual(heat['busiest_hour'], '10 AM – 11 AM')
        self.assertEqual(heat['total'], 6)
        people = od.activity(START, END)
        self.assertEqual((people['visits'], people['new'], people['returning']), (2, 1, 1))
        self.assertEqual(od.pharmacy(START, END)['net'], Decimal('250'))
        self.assertEqual([u['ref'] for u in od.largest_unpaid()], ['D-1', 'Ticket ' + str(self.ticket.daily_patient_id or self.ticket.pk)])

    def test_periods(self):
        today = date(2026, 11, 22)
        self.assertEqual(od.choose_period({}, today), ('month', date(2026, 11, 1), today))
        self.assertEqual(od.choose_period({'period': 'last_month'}, today), ('last_month', START, END))
        self.assertEqual(od.choose_period({'period': 'custom', 'from': '2026-10-31', 'to': '2026-10-01'}, today), ('custom', START, END))
        self.assertEqual(od.choose_period({'period': 'custom', 'from': 'bad', 'to': '2026-10-01'}, today)[0], 'month')
        _, start, end = od.choose_period({'period': 'custom', 'from': '2020-01-01', 'to': '2026-10-31'}, today)
        self.assertEqual((end - start).days, 365)
        self.assertEqual(od.previous_period(START, END), (date(2026, 8, 31), date(2026, 9, 30)))

    def test_pages_render_for_admin(self):
        response = self.client.get(reverse('owner_dashboard'), {'period': 'custom', 'from': '2026-10-01', 'to': '2026-10-31'})
        self.assertEqual(response.status_code, 200)
        for marker in ('Owner Dashboard', 'Revenue trend', 'Income per doctor', 'Dr One', 'Busiest hours', 'CBC',
                       'Largest unpaid bills', 'Tk 4,800'):
            self.assertContains(response, marker)
        closing = self.client.get(reverse('daily_closing'), {'date': '2026-10-12'})
        self.assertEqual(closing.status_code, 200)
        for marker in ('Daily Closing', 'Old dues collected today', 'Tk 200', 'Refunds paid', 'Supplies'):
            self.assertContains(closing, marker)
        self.assertContains(self.client.get(reverse('daily_closing'), {'date': 'not-a-date'}), 'Daily Closing')

    def test_only_administrators(self):
        staff = User.objects.create(username='clerk', password='unused')
        UserPermission.objects.create(user=staff, page_key='all_transation')
        self.sign_in(staff.pk, 'user')
        self.assertEqual(self.client.get(reverse('owner_dashboard')).status_code, 403)
        self.assertEqual(self.client.get(reverse('daily_closing')).status_code, 403)
        self.client.session.flush()
        self.client.cookies.clear()
        self.assertEqual(self.client.get(reverse('owner_dashboard')).status_code, 302)
        self.assertEqual(self.client.post(reverse('owner_dashboard')).status_code, 302)
