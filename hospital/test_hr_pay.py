"""HR & Payroll stage 3: payroll, payslips, payments, loans, bonus, provident fund and the locks."""
from datetime import date, time, timedelta
from decimal import Decimal

from django.db.models import Sum
from django.test import Client, TestCase, override_settings
from django.utils import timezone

from .hr_pay import loan_rows
from .models import (Admin, AttendanceDay, DailyExpense, Employee, EmployeeSalary, LeaveRequest, LeaveType, Log, PayrollMonth,
                     Payslip, ProvidentFundEntry, RosterDay, SalaryPayment, StaffLoan, User, UserPermission, WorkShift)

BASE, URL = '/administration/hr', '/administration/hr/payroll?month=2026-06'


@override_settings(ROOT_URLCONF='pulse_hms.hospital_test_urls')
class PayTests(TestCase):
    def setUp(self):
        self.admin = Admin.objects.create(username='owner', password='x')
        self.client = self.sign_in(self.admin.pk, 'admin')
        self.rina, self.kamal = (self.person(name) for name in ('Rina Das', 'Kamal Hossain'))
        self.pay_row(self.rina, basic=20000, house_rent=10000, overtime_rate=100)
        self.pay_row(self.kamal, basic=15000, payment_method='bkash', account_no='017')

    def sign_in(self, pk, role):
        client = Client()
        session = client.session
        session['user_id'], session['role'] = pk, role
        session.save()
        return client

    def person(self, name, joined=date(2026, 1, 1)):
        return Employee.objects.create(full_name=name, designation='Nurse', department='Ward', phone='017', joining_date=joined,
                                       employment_type='full_time', status='active')

    def pay_row(self, person, start=date(2026, 1, 1), **values):
        return EmployeeSalary.objects.create(employee=person, effective_from=start, **values)

    def mark(self, person, day, status, **extra):
        return AttendanceDay.objects.create(employee=person, day=date(2026, 6, day), status=status, **extra)

    def act(self, action, url=URL, client=None, **data):
        response = (client or self.client).post(url, {'action': action, **data})
        self.assertEqual(response.status_code, 302, response.content[:300])
        return response['Location']

    def slip(self, person=None, month=date(2026, 6, 1)):
        return Payslip.objects.get(employee=person or self.rina, payroll__month=month)

    def lines(self, person=None):
        return {line.kind: line.amount for line in self.slip(person).lines.all()}

    def approve(self, url=URL, month=date(2026, 6, 1)):
        total = Payslip.objects.filter(payroll__month=month).aggregate(t=Sum('net'))['t']
        return self.act('approve', url, total=f'{total:.2f}')

    def ready(self):
        self.act('prepare')
        self.approve()
        self.assertEqual(PayrollMonth.objects.get().status, 'approved')

    def slip_url(self, person=None):
        return f'{BASE}/payslips/{self.slip(person).pk}'

    def spent(self):
        return DailyExpense.objects.aggregate(t=Sum('amount'))['t'] or 0

    def test_absence_half_days_and_overtime(self):
        self.mark(self.rina, 1, 'absent')
        self.mark(self.rina, 2, 'half_day')
        self.mark(self.rina, 3, 'present', late_minutes=30, overtime_minutes=90)
        self.act('prepare')
        self.assertEqual(self.lines(), {'basic': 20000, 'house_rent': 10000, 'overtime': 150, 'absent': 1500})
        self.assertEqual(self.slip().net, 28650)
        self.assertEqual(self.slip().attendance['unmarked'], 27)
        self.act('rules', absent_divisor=25, overtime_rate=0, fund_staff=0, fund_hospital=0)
        self.act('prepare')
        self.assertEqual(self.lines()['absent'], 1800)

    def test_joining_and_a_raise_inside_the_month(self):
        new = self.person('New Person', date(2026, 6, 16))
        self.pay_row(new, date(2026, 6, 16), basic=30000)
        self.pay_row(self.kamal, date(2026, 6, 21), basic=30000, tax=500)
        self.act('prepare')
        self.assertEqual(self.lines(new), {'basic': 15000})
        self.assertEqual(self.lines(self.kamal), {'basic': 20000, 'tax': 500})

    def test_unpaid_leave_is_the_last_part_and_half_leave_is_not_absence(self):
        kind = LeaveType.objects.create(name='Casual', days_per_year=10)
        values = {'employee': self.rina, 'leave_type': kind, 'status': 'approved'}
        # 5 days from 30 May, the last 3 unpaid: those are 1, 2 and 3 June.
        LeaveRequest.objects.create(starts_on=date(2026, 5, 30), ends_on=date(2026, 6, 3), days=5, unpaid_days=3, **values)
        LeaveRequest.objects.create(starts_on=date(2026, 6, 10), ends_on=date(2026, 6, 10), half_day=True, days=Decimal('.5'), **values)
        self.mark(self.rina, 10, 'half_day')
        self.act('prepare')
        self.assertEqual(self.lines(), {'basic': 20000, 'house_rent': 10000, 'unpaid_leave': 3000})
        self.mark(self.rina, 2, 'present')  # came to work after all
        self.act('prepare')
        self.assertEqual(self.lines()['unpaid_leave'], 2000)

    def test_bonus_for_everyone_except_one(self):
        self.act('prepare', bonus_percent='50', bonus_name='Eid bonus')
        self.assertEqual((self.lines()['bonus'], self.lines(self.kamal)['bonus']), (10000, 7500))
        self.act('bonus', self.slip_url(self.kamal))
        self.act('prepare')
        self.assertEqual(self.lines()['bonus'], 10000)
        self.assertNotIn('bonus', self.lines(self.kamal))
        self.assertEqual(self.slip(self.kamal).net, 15000)

    def test_typed_lines_stay_and_totals_follow(self):
        self.act('prepare')
        self.act('add', self.slip_url(), type='plus', label='Night duty', amount='500')
        self.act('add', self.slip_url(), type='minus', label='Lost keys', amount='200.50')
        self.act('add', self.slip_url(), type='minus', label='', amount='5')
        self.act('add', self.slip_url(), type='minus', label='x', amount='-5')
        self.act('prepare')
        self.assertEqual(self.slip().net, Decimal('30299.50'))
        self.act('remove', self.slip_url(), line=self.slip().lines.get(label='Night duty').pk)
        self.assertEqual(self.slip().net, Decimal('29799.50'))

    def test_approval_shows_changes_first_and_needs_an_administrator(self):
        self.act('prepare')
        self.mark(self.rina, 1, 'absent')
        self.assertIn('problem=', self.approve())
        self.assertEqual((PayrollMonth.objects.get().status, self.slip().net), ('draft', 29000))
        self.assertIn('problem=', self.act('approve', total='1.00'))
        staff = User.objects.create(username='clerk', password='x')
        UserPermission.objects.create(user=staff, page_key='payroll')
        clerk = self.sign_in(staff.pk, 'user')
        self.act('approve', client=clerk, total='44000.00')
        self.act('rules', client=clerk, absent_divisor=20)
        self.assertEqual(PayrollMonth.objects.get().status, 'draft')
        self.approve()
        self.assertEqual(PayrollMonth.objects.get().status, 'approved')
        self.assertEqual(clerk.get(URL).status_code, 200)
        self.assertNotEqual(clerk.get(f'{BASE}/payroll/print?month=2026-06').status_code, 200)

    def test_a_payslip_below_zero_is_not_approved(self):
        self.act('prepare')
        self.act('add', self.slip_url(), type='minus', label='Damage', amount='99999')
        self.approve()
        self.assertEqual(PayrollMonth.objects.get().status, 'draft')

    def test_part_payment_double_click_and_reversal(self):
        self.act('prepare')
        pay = {'amount': '10000', 'method': 'cash', 'paid_on': '2026-07-01', 'was': '0'}
        self.act('pay', self.slip_url(), **pay)
        self.assertFalse(SalaryPayment.objects.exists())  # not approved yet
        self.approve()
        was = self.client.get(self.slip_url()).content.decode().split('name="was" value="')[1].split('"')[0]
        pay['was'] = was
        self.act('pay', self.slip_url(), **pay)
        self.assertIn('problem=', self.act('pay', self.slip_url(), **pay))
        self.assertEqual((SalaryPayment.objects.count(), self.spent()), (1, 10000))
        was = self.client.get(self.slip_url()).content.decode().split('name="was" value="')[1].split('"')[0]
        self.act('pay', self.slip_url(), **{**pay, 'was': was, 'amount': '20000.01'})
        self.assertEqual(SalaryPayment.objects.count(), 1)
        self.act('reverse', self.slip_url(), payment=SalaryPayment.objects.get().pk, reason=' ')
        self.assertEqual(self.spent(), 10000)
        for _ in range(2):
            self.act('reverse', self.slip_url(), payment=SalaryPayment.objects.get().pk, reason='Wrong person')
        self.assertEqual((self.spent(), DailyExpense.objects.count()), (0, 2))

    def test_paying_everyone_once_and_expenses_are_locked(self):
        self.ready()
        data = {'was': '45000.00', 'method': '', 'paid_on': '2026-07-02'}
        self.act('pay', **{**data, 'paid_on': (timezone.localdate() + timedelta(days=1)).isoformat()})
        self.act('pay', **{**data, 'was': '1.00'})
        self.assertFalse(SalaryPayment.objects.exists())
        for _ in range(2):
            self.act('pay', **data)
        self.assertEqual((SalaryPayment.objects.count(), self.spent()), (2, 45000))
        self.assertEqual(set(DailyExpense.objects.values_list('category', 'payment_method')), {('Salary', 'Cash'), ('Salary', 'Bkash')})
        row = DailyExpense.objects.first()
        self.client.post('/daily_expenses', {'form_action': 'delete', 'expense_id': row.pk})
        self.client.post('/daily_expenses', {'form_action': 'save', 'expense_id': row.pk, 'expense_date': '2026-07-02', 'category': 'Other', 'amount': '1', 'payment_method': 'Cash'})
        self.assertEqual(self.client.post('/daily_expenses/delete/' + str(row.pk) + '').status_code, 302)
        self.assertEqual((DailyExpense.objects.count(), self.spent()), (2, 45000))
        other = DailyExpense.objects.create(expense_date='2026-07-02', category='Food', amount=5, created_at='2026-07-02 10:00:00')
        self.client.post('/daily_expenses', {'form_action': 'delete', 'expense_id': other.pk})
        self.assertFalse(DailyExpense.objects.filter(pk=other.pk).exists())  # ordinary entries still work
        self.assertIn('problem=', self.act('reopen', reason='x'))
        self.assertFalse(any('45000' in text or '30000' in text for text in Log.objects.values_list('action', flat=True)))

    def test_one_methods_staff_can_be_paid_alone(self):
        self.ready()
        self.act('pay', was='45000.00', method='bkash', paid_on='2026-07-02')
        self.assertEqual(SalaryPayment.objects.get().payslip.employee, self.kamal)

    def give(self, **changes):
        return self.client.post(f'{BASE}/loans', {'employee': self.rina.pk, 'kind': 'loan', 'amount': '5000', 'instalment': '2000', 'given_on': '2026-05-20',
                                                  'first_month': '2026-06', 'payment_method': 'cash', **changes})

    def left(self):
        row = loan_rows().get()
        return row.amount - row.taken

    def test_loan_is_taken_back_skipped_and_finished(self):
        for changes in ({'instalment': '6000'}, {'amount': '0'}, {'first_month': '2026-04'}, {'given_on': '2099-01-01'}):
            self.assertEqual(self.give(**changes).status_code, 400, changes)
        self.give()
        self.give()  # double click
        self.assertEqual((StaffLoan.objects.count(), self.spent()), (1, 5000))
        self.act('prepare')
        self.assertEqual((self.lines()['loan'], self.left()), (2000, 5000))
        self.approve()
        self.assertEqual(self.left(), 3000)
        loan = StaffLoan.objects.get()
        self.act('cancel', f'{BASE}/loans', loan=loan.pk, reason='x')
        self.act('skip', f'{BASE}/loans', loan=loan.pk, month='2026-06')
        self.act('skip', f'{BASE}/loans', loan=loan.pk, month='2026-07')
        loan.refresh_from_db()
        self.assertEqual((loan.cancelled_at, loan.skipped_months), (None, ['2026-07']))
        for number, expected in ((7, 3000), (8, 1000), (9, 0)):
            url, month = f'{BASE}/payroll?month=2026-{number:02d}', date(2026, number, 1)
            self.act('prepare', url)
            self.approve(url, month)
            self.assertEqual(self.left(), expected, month)

    def test_loan_never_takes_more_than_the_pay(self):
        self.give(amount='90000', instalment='90000')
        self.act('prepare')
        self.assertEqual((self.lines()['loan'], self.slip().net), (30000, 0))

    def test_cancelled_and_older_loans(self):
        self.give(before_system='1', given_on='2025-01-01')
        self.assertEqual(self.spent(), 0)
        self.give()
        self.act('cancel', f'{BASE}/loans', loan=StaffLoan.objects.exclude(expense=None).get().pk, reason='Not given')
        self.assertEqual((self.spent(), DailyExpense.objects.count()), (0, 2))

    def test_provident_fund_follows_approval(self):
        EmployeeSalary.objects.filter(employee=self.rina).update(provident_fund=True)
        self.act('rules', absent_divisor=30, overtime_rate=0, fund_staff=10, fund_hospital='7.5')
        self.act('prepare')
        self.assertEqual((self.lines()['fund'], self.slip().net), (2000, 28000))
        self.assertFalse(ProvidentFundEntry.objects.exists())
        self.approve()
        self.act('reopen', reason='Wrong bonus')
        self.approve()
        live = ProvidentFundEntry.objects.get(cancelled_at__isnull=True)
        self.assertEqual((live.staff_amount, live.hospital_amount, ProvidentFundEntry.objects.count()), (2000, 1500, 2))
        for _ in range(2):
            self.act('opening', f'{BASE}/provident-fund', employee=self.rina.pk, staff='300', hospital='')
        self.assertContains(self.client.get(f'{BASE}/provident-fund?employee={self.rina.pk}'), 'Tk 3,800.00')

    def test_an_approved_month_is_locked(self):
        shift = WorkShift.objects.create(name='Morning', starts_at=time(8), ends_at=time(14))
        kind = LeaveType.objects.create(name='Casual', days_per_year=10)
        leave = LeaveRequest.objects.create(employee=self.rina, leave_type=kind, starts_on=date(2026, 6, 9), ends_on=date(2026, 6, 9), days=1)
        self.ready()
        pk = self.rina.pk
        self.client.post(f'{BASE}/attendance?day=2026-06-05', {f'was-{pk}': '||||', f'status-{pk}': 'absent'})
        self.client.post(f'{BASE}/attendance/import', {'text': f'{pk},2026-06-05 08:00', 'confirm': '1'})
        self.client.post(f'{BASE}/roster?week=2026-06-06', {f'was-{pk}': ',,,,,,', f'day-{pk}-0': str(shift.pk)})
        self.act('approve', f'{BASE}/leave', leave=leave.pk)
        leave.refresh_from_db()
        self.assertEqual((AttendanceDay.objects.count(), RosterDay.objects.count(), leave.status), (0, 0, 'pending'))
        salary = {'reason': 'increment', 'basic': '25000', 'payment_method': 'cash'}
        self.assertEqual(self.client.post(f'{BASE}/salaries/{pk}', {**salary, 'effective_from': '2026-06-15'}).status_code, 400)
        self.assertIn('problem=', self.act('cancel', f'{BASE}/salaries/{pk}', salary=EmployeeSalary.objects.get(employee=pk).pk, reason='x'))
        self.assertEqual(self.client.post(f'{BASE}/salaries/{pk}', {**salary, 'effective_from': '2026-07-01'}).status_code, 302)
        self.client.post(f'{BASE}/attendance?day=2026-07-05', {f'was-{pk}': '||||', f'status-{pk}': 'absent'})
        self.assertEqual(AttendanceDay.objects.count(), 1)

    def test_people_who_leave_drop_out_unless_something_was_recorded(self):
        self.act('prepare')
        Employee.objects.filter(pk=self.kamal.pk).update(status='resigned')
        self.act('prepare')
        self.assertEqual(Payslip.objects.count(), 1)

    def test_pages_and_dashboard(self):
        self.give()
        self.act('prepare', bonus_percent='10')
        for path in ('', '/payroll', '/payroll?month=2026-05', '/payroll?month=bad', '/payroll?month=2026-06&show=unmarked&q=EMP-1', '/loans?show=all',
                     '/provident-fund', f'/payslips/{self.slip().pk}'):
            self.assertEqual(self.client.get(BASE + path).status_code, 200, path)
        self.assertContains(self.client.get(BASE), 'June 2026 waits for approval')
        self.assertEqual(self.client.get(f'{BASE}/payroll/print?month=2026-06').status_code, 404)
        self.approve()
        self.assertContains(self.client.get(BASE), 'Unpaid salary')
        self.assertContains(self.client.get(f'{BASE}/payroll/print?month=2026-06'), 'Kamal Hossain')
        self.assertContains(self.client.get(f'{BASE}/payroll/print?slip={self.slip().pk}'), 'Loan still owed')
        self.assertEqual(self.client.get('/daily_expenses').status_code, 200)
