"""HR & Payroll stage 1: salary history, documents, dashboard and the two grants."""
from datetime import date
from decimal import Decimal
from io import BytesIO

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, TestCase, override_settings
from django.utils import timezone
from PIL import Image

from . import hr_payroll
from .models import Admin, Employee, EmployeeDocument, EmployeeSalary, Log, User, UserPermission

BASE = '/administration/hr'


@override_settings(ROOT_URLCONF='pulse_hms.hospital_test_urls')
class HrTests(TestCase):
    def setUp(self):
        self.admin = Admin.objects.create(username='owner', password='x')
        self.staff = User.objects.create(username='clerk', password='x')
        self.nurse = Employee.objects.create(full_name='Rina Das', designation='Nurse', department='Ward', phone='01700000000',
                                             joining_date=date(2026, 1, 10), employment_type='full_time', status='active')
        self.sign_in()

    def sign_in(self, *grants):
        for key in grants:
            UserPermission.objects.create(user=self.staff, page_key=key)
        self.client = Client()
        session = self.client.session
        session['user_id'], session['role'] = (self.staff.pk, 'user') if grants else (self.admin.pk, 'admin')
        session.save()

    def salary(self, **changes):
        data = {'effective_from': '2026-01-10', 'reason': 'joining', 'basic': '20000', 'house_rent': '8000', 'tax': '500',
                'payment_method': 'cash', **changes}
        return self.client.post(f'{BASE}/salaries/{self.nurse.pk}', data)

    def document(self, **changes):
        return self.client.post(f'{BASE}/documents', {'employee': self.nurse.pk, 'kind': 'contract', **changes})

    def test_a_raise_keeps_the_old_salary_for_old_months(self):
        self.assertEqual(self.salary().status_code, 302)
        self.assertEqual(self.salary(effective_from='2026-07-01', reason='increment', basic='25000').status_code, 302)
        june = hr_payroll.salaries_on(date(2026, 6, 30))[self.nurse.pk]
        july = hr_payroll.salaries_on(date(2026, 7, 1))[self.nurse.pk]
        self.assertEqual((june.gross, june.net, july.gross), (Decimal(28000), Decimal(27500), Decimal(33000)))
        self.assertEqual(hr_payroll.salaries_on(date(2026, 1, 9)), {})
        self.assertContains(self.client.get(f'{BASE}/salaries/{self.nurse.pk}'), '+Tk 5,000.00')

    def test_wrong_salaries_are_refused(self):
        self.salary()
        for changes in ({}, {'effective_from': '2026-01-09'}, {'effective_from': '2026-02-01', 'basic': '0'},
                        {'effective_from': '2026-02-01', 'basic': '-5'}, {'effective_from': '2026-02-01', 'tax': '99999'},
                        {'effective_from': '2026-02-01', 'payment_method': 'bkash'}):
            self.assertEqual(self.salary(**changes).status_code, 400, changes)
        self.assertEqual(EmployeeSalary.objects.count(), 1)

    def test_cancel_needs_a_reason_and_keeps_the_row(self):
        self.salary()
        self.salary(effective_from='2026-07-01', basic='90000')
        wrong, url = EmployeeSalary.objects.first(), f'{BASE}/salaries/{self.nurse.pk}'
        self.client.post(url, {'action': 'cancel', 'salary': wrong.pk, 'reason': ' '})
        self.assertEqual(len(EmployeeSalary.objects.filter(cancelled_at__isnull=True)), 2)
        self.client.post(url, {'action': 'cancel', 'salary': wrong.pk, 'reason': 'Typing mistake'})
        self.assertEqual(hr_payroll.salaries_on(date(2026, 8, 1))[self.nurse.pk].basic, 20000)
        self.assertEqual(self.salary(effective_from='2026-07-01', basic='22000').status_code, 302)
        self.assertEqual(EmployeeSalary.objects.count(), 3)
        self.assertFalse(Log.objects.filter(action__contains='90000').exists())

    def test_payment_details_change_without_a_new_salary(self):
        self.salary()
        url = f'{BASE}/salaries/{self.nurse.pk}'
        self.client.post(url, {'action': 'payment', 'payment_method': 'bank'})
        self.assertEqual(EmployeeSalary.objects.get().payment_method, 'cash')
        self.client.post(url, {'action': 'payment', 'payment_method': 'bkash', 'account_no': '01711111111'})
        self.assertEqual(EmployeeSalary.objects.get().account_no, '01711111111')

    def test_documents_are_checked_downloaded_and_archived(self):
        picture = BytesIO()
        Image.new('RGB', (40, 40), 'white').save(picture, 'PNG')
        for name, data, status in (('a.pdf', b'%PDF-1.4 test', 302), ('b.png', picture.getvalue(), 302), ('c.pdf', b'<script>', 400)):
            self.assertEqual(self.document(file=SimpleUploadedFile(name, data)).status_code, status, name)
        self.assertEqual(self.document(issued_on='2026-05-01', expires_on='2026-04-01').status_code, 400)
        self.assertEqual(sorted(EmployeeDocument.objects.values_list('file_type', flat=True)), ['jpg', 'pdf'])
        row = EmployeeDocument.objects.get(file_type='pdf')
        response = self.client.get(f'{BASE}/documents/{row.pk}/file')
        self.assertEqual(response.content, b'%PDF-1.4 test')
        self.assertIn('attachment', response['Content-Disposition'])
        self.client.post(f'{BASE}/documents', {'action': 'archive', 'document': row.pk, 'reason': 'Replaced'})
        row.refresh_from_db()
        self.assertEqual((row.archive_reason, bytes(row.file_data)), ('Replaced', b'%PDF-1.4 test'))

    def test_dashboard_warns_and_totals(self):
        today = timezone.localdate()
        self.document(expires_on=today.isoformat())
        self.assertContains(self.client.get(BASE), '1 working staff has no salary yet')
        self.salary()
        page = self.client.get(BASE)
        self.assertContains(page, 'Tk 28,000.00')
        self.assertContains(page, 'Expires soon')
        self.assertNotContains(page, 'no salary yet')
        for path in ('/salaries', '/salaries?show=unset', '/documents?show=expiring', '/documents?show=archived', f'/documents?employee={self.nurse.pk}'):
            self.assertEqual(self.client.get(BASE + path).status_code, 200, path)

    def test_hr_staff_never_see_salaries(self):
        self.salary()
        self.sign_in('hr_management')
        page = self.client.get(BASE)
        self.assertEqual(page.status_code, 200)
        self.assertNotContains(page, '28,000')
        self.assertEqual(self.client.get(f'{BASE}/documents').status_code, 200)
        for path in ('/salaries', f'/salaries/{self.nurse.pk}'):
            self.assertNotEqual(self.client.get(BASE + path).status_code, 200, path)

    def test_payroll_staff_never_see_documents(self):
        self.document(file=SimpleUploadedFile('a.pdf', b'%PDF-1.4'), expires_on=timezone.localdate().isoformat())
        self.sign_in('payroll')
        self.assertNotContains(self.client.get(BASE), 'Expires soon')
        self.assertEqual(self.client.get(f'{BASE}/salaries').status_code, 200)
        for path in ('/documents', f'/documents/{EmployeeDocument.objects.get().pk}/file'):
            self.assertNotEqual(self.client.get(BASE + path).status_code, 200, path)
