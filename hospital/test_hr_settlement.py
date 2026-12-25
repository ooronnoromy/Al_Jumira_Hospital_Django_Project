"""HR & Payroll stage 4: final settlement, reports, Excel files and the salary certificate."""
from datetime import date
from decimal import Decimal
from io import BytesIO
from xml.etree import ElementTree
from zipfile import ZipFile

from .hr_pay import fund_balance, loan_rows
from .hr_settlement import full_years
from .models import Employee, EmployeeSalary, PayrollMonth, Payslip, ProvidentFundEntry, StaffLoan
from . import test_hr_pay

BASE = test_hr_pay.BASE
SETTLE = f'{BASE}/settlements'


class SettlementTests(test_hr_pay.PayTests):
    """Reuses the payroll helpers; the inherited payroll tests are switched off below."""

    def settle(self, last_day='2026-06-15', person=None, **changes):
        data = {'employee': (person or self.rina).pk, 'last_day': last_day, 'leave_days': '4', 'leave_rate': '1000', 'gratuity': '7000',
                'fund_staff': '1', 'fund_hospital': '1', 'reason': 'New job', **changes}
        return self.client.post(SETTLE, {k: v for k, v in data.items() if v is not None})

    def status(self):
        return Employee.objects.get(pk=self.rina.pk).status

    def test_everything_is_settled_and_the_person_resigns(self):
        EmployeeSalary.objects.filter(employee=self.rina).update(provident_fund=True)
        self.act('rules', absent_divisor=30, overtime_rate=0, fund_staff=10, fund_hospital=10, gratuity_days=30, gratuity_years=1)
        ProvidentFundEntry.objects.create(employee=self.rina, day=date(2026, 5, 31), staff_amount=2000, hospital_amount=2000)
        self.give(amount='5000', instalment='1000', first_month='2026-06')
        self.act('skip', f'{BASE}/loans', loan=StaffLoan.objects.get().pk, month='2026-06')
        self.mark(self.rina, 2, 'absent')
        self.mark(self.rina, 20, 'absent')  # after the last day
        self.assertEqual(self.settle().status_code, 302)
        self.assertEqual(self.lines(), {'basic': 10000, 'house_rent': 5000, 'absent': 1000, 'fund': 1000, 'leave_pay': 4000, 'gratuity': 7000,
                                        'fund_out': 3000, 'fund_out_hospital': 3000, 'loan': 5000})
        self.assertEqual((self.slip().net, self.status()), (25000, 'active'))
        self.assertEqual(self.slip(self.kamal).net, 15000)  # everyone else is on the payroll as usual
        self.approve()
        self.assertEqual((self.status(), fund_balance(self.rina.pk), loan_rows().get().taken), ('resigned', (0, 0), 5000))
        self.assertContains(self.client.get(f'{BASE}/payroll/print?slip={self.slip().pk}'), 'Final settlement')
        self.act('prepare', f'{BASE}/payroll?month=2026-07')
        self.assertFalse(Payslip.objects.filter(employee=self.rina, payroll__month=date(2026, 7, 1)).exists())
        self.act('reopen', reason='Wrong gratuity')
        self.assertEqual(fund_balance(self.rina.pk), (2000, 2000))
        self.settle(gratuity='', leave_days='', fund_hospital=None)
        self.assertFalse({'gratuity', 'leave_pay'} & set(self.lines()))
        self.approve()
        self.assertEqual(fund_balance(self.rina.pk), (0, 3000))

    def test_saving_again_changes_it_and_removing_restores(self):
        self.settle()
        self.settle('2026-06-10', leave_days='0')
        self.assertEqual((Payslip.objects.filter(employee=self.rina).count(), self.lines()['basic']), (1, 6667))
        self.settle('2026-05-20')  # another month: moves, and June pays nothing for this person any more
        slip = Payslip.objects.get(employee=self.rina)
        self.assertEqual((slip.payroll.month, slip.attendance['settlement']['last_day']), (date(2026, 5, 1), '2026-05-20'))
        self.act('prepare')
        self.assertFalse(Payslip.objects.filter(employee=self.rina, payroll__month=date(2026, 6, 1)).exists())
        self.act('undo', SETTLE, employee=self.rina.pk)
        self.act('prepare')
        self.assertEqual((self.slip().net, self.status()), (30000, 'active'))

    def test_after_an_approved_month_only_the_rest_is_settled(self):
        EmployeeSalary.objects.filter(employee=self.rina).update(tax=500)
        self.ready()
        self.assertContains(self.client.get(f'{SETTLE}?employee={self.rina.pk}&last_day=2026-06-30'), 'already approved with pay for the full month')
        self.settle('2026-06-30')
        slip = self.slip(month=date(2026, 7, 1))
        self.assertEqual({line.kind: line.amount for line in slip.lines.all()}, {'leave_pay': 4000, 'gratuity': 7000})

    def test_a_loan_larger_than_the_pay_is_shown(self):
        self.give(amount='90000', instalment='1000')
        self.settle()
        self.assertEqual(self.slip().net, 0)
        self.assertContains(self.client.get(SETTLE), 'Tk 64,000.00 loan still owed')

    def test_wrong_values_and_suggestions(self):
        for changes in ({'leave_days': '-1'}, {'leave_rate': ''}, {'gratuity': 'x'}):
            self.assertEqual(self.settle(**changes).status_code, 400, changes)
        for day in ('2025-12-31', '2099-01-01'):
            self.assertIn('problem=', self.settle(day)['Location'])
        self.assertFalse(PayrollMonth.objects.exists())
        self.assertEqual([full_years(date(2024, 2, 29), day) for day in (date(2025, 2, 28), date(2025, 3, 1), date(2026, 3, 1))], [0, 1, 2])
        self.act('rules', absent_divisor=30, overtime_rate=0, fund_staff=0, fund_hospital=0, gratuity_days=30, gratuity_years=1)
        Employee.objects.filter(pk=self.rina.pk).update(joining_date=date(2023, 6, 1))
        self.assertContains(self.client.get(f'{SETTLE}?employee={self.rina.pk}&last_day=2026-06-15'), 'Tk 60,000.00')

    def cells(self, query):
        response = self.client.get(f'{BASE}/reports?export=xlsx&{query}')
        self.assertIn('.xlsx', response['Content-Disposition'])
        with ZipFile(BytesIO(response.content)) as archive:
            for name in archive.namelist():
                ElementTree.fromstring(archive.read(name))
            sheet = ElementTree.fromstring(archive.read('xl/worksheets/sheet1.xml'))
        tag = '{http://schemas.openxmlformats.org/spreadsheetml/2006/main}'
        return [[''.join(cell.itertext()) if cell.get('t') else Decimal(cell[0].text) for cell in row] for row in sheet.iter(f'{tag}row')]

    def test_reports_screen_print_and_excel(self):
        EmployeeSalary.objects.filter(employee=self.kamal).update(account_no='01700000001')
        Employee.objects.filter(pk=self.kamal.pk).update(full_name='=1+1 & <Kamal>')
        self.mark(self.rina, 1, 'absent')
        self.act('prepare', bonus_percent='10')
        self.assertContains(self.client.get(f'{BASE}/reports?month=2026-06'), 'not approved yet')
        self.approve()
        rows = self.cells('month=2026-06')
        head, total = rows[3], rows[-1]
        self.assertEqual((total[head.index('Absence')], total[head.index('Net pay')], total[head.index('Bonus')]), (1000, 47500, 3500))
        self.assertNotIn('Income tax', head)  # zero for everyone
        bkash = self.cells('view=payment&month=2026-06&method=bkash')
        self.assertEqual(bkash[4][1:], ['=1+1 & <Kamal>', 'bKash', '', '01700000001', 16500])
        self.assertEqual(self.cells('view=year&year=2026&by=month')[4][0], 'June')
        self.assertEqual(self.cells('view=year&year=2026')[-1][-1], 47500)
        self.act('pay', was='47500.00', method='bkash', paid_on='2026-07-01')
        self.assertEqual(self.cells('view=payment&month=2026-06')[-1][-1], 31000)
        for query in ('', 'view=payment', 'view=year', 'view=year&by=month&year=1', 'month=bad', 'month=2026-06&view=payment&method=nope'):
            self.assertEqual(self.client.get(f'{BASE}/reports?{query}').status_code, 200, query)
        for query in ('month=2026-06', 'view=payment&month=2026-06', 'view=year&year=2026'):
            self.assertEqual(self.client.get(f'{BASE}/reports/print?{query}').status_code, 200, query)
        self.assertEqual(self.client.get(f'{BASE}/reports/print?month=2020-01').status_code, 404)

    def test_certificate(self):
        url = f'{BASE}/salaries/{self.rina.pk}/certificate/print'
        page = self.client.get(url + '?purpose=<b>Loan')
        self.assertContains(page, 'Thirty Thousand Taka only')
        self.assertContains(page, '&lt;b&gt;Loan')
        Employee.objects.filter(pk=self.rina.pk).update(status='resigned')
        self.assertEqual(self.client.get(url).status_code, 404)


for name in [n for n in dir(test_hr_pay.PayTests) if n.startswith('test_')]:
    setattr(SettlementTests, name, None)
