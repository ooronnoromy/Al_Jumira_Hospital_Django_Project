"""HR & Payroll stage 2: shifts, roster, holidays, attendance, machine import and leave."""
from datetime import date, time, timedelta
from decimal import Decimal

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, TestCase, override_settings
from django.utils import timezone

from .hr_attendance import DayBook, balances, measure, read_punches
from .models import (Admin, AttendanceDay, Employee, Holiday, LeaveRequest, LeaveType, RosterDay, User, UserPermission,
                     WorkShift)

BASE = '/administration/hr'
DAY = date(2026, 6, 6)  # a Saturday


@override_settings(ROOT_URLCONF='pulse_hms.hospital_test_urls')
class AttendanceTests(TestCase):
    def setUp(self):
        self.admin = Admin.objects.create(username='owner', password='x')
        self.client = self.sign_in(self.admin.pk, 'admin')
        self.rina, self.kamal = (Employee.objects.create(full_name=name, designation='Nurse', department='Ward', phone='017',
                                                         joining_date=date(2026, 1, 1), employment_type='full_time', status='active')
                                 for name in ('Rina Das', 'Kamal Hossain'))
        self.morning = WorkShift.objects.create(name='Morning', starts_at=time(8), ends_at=time(14))
        self.night = WorkShift.objects.create(name='Night', starts_at=time(20), ends_at=time(8))
        self.casual = LeaveType.objects.create(name='Casual', days_per_year=3)

    def sign_in(self, pk, role):
        client = Client()
        session = client.session
        session['user_id'], session['role'] = pk, role
        session.save()
        return client

    def mark(self, person, was='||||', day=DAY, **values):
        names = {'check_in': 'in', 'check_out': 'out'}
        data = {f'{names.get(key, key)}-{person.pk}': value for key, value in values.items()}
        return self.client.post(f'{BASE}/attendance?day={day}', {f'was-{person.pk}': was, **data})

    def status(self, person, day=DAY):
        return DayBook([person.pk], day, day).status(person.pk, day)[0]

    def leave(self, first=DAY, last=None, person=None, **extra):
        return self.client.post(f'{BASE}/leave', {'employee': (person or self.rina).pk, 'leave_type': self.casual.pk, 'starts_on': first,
                                                  'ends_on': last or first, **extra})

    def decide(self, row, action, reason=''):
        self.client.post(f'{BASE}/leave', {'action': action, 'leave': row.pk, 'reason': reason})
        row.refresh_from_db()
        return row

    def test_late_and_overtime(self):
        for shift, start, end, expected in (
                (self.morning, time(8, 10), time(14, 29), (0, 0)), (self.morning, time(8, 11), time(14, 30), (11, 30)),
                (self.morning, time(7, 40), time(13), (0, 0)), (self.night, time(20, 30), time(9), (30, 60)),
                (self.night, time(19, 50), time(7), (0, 0)), (self.night, time(0, 15), None, (255, 0)), (None, time(9), time(23), (0, 0))):
            self.assertEqual(measure(shift, 'present', start, end), expected, (start, end))
        self.assertEqual(measure(self.morning, 'half_day', time(12), time(18)), (0, 0))

    def test_only_changed_rows_are_saved(self):
        self.mark(self.rina, status='present', shift=self.morning.pk, check_in='08:20', check_out='15:00', note='')
        row = AttendanceDay.objects.get()
        self.assertEqual((row.late_minutes, row.overtime_minutes), (20, 60))
        # Someone with an older copy of the sheet saves another person: this row was unchanged on their screen.
        self.mark(self.rina, was='||||', status='', shift='', check_in='', check_out='', note='')
        row.refresh_from_db()
        self.assertEqual(row.status, 'present')
        self.mark(self.rina, was=f'present|{self.morning.pk}|08:20|15:00|', status='absent', shift=self.morning.pk, check_in='08:20')
        row.refresh_from_db()
        self.assertEqual((row.status, row.check_in, row.late_minutes), ('absent', None, 0))

    def test_bad_values_and_future_days_save_nothing(self):
        self.mark(self.rina, status='present', check_in='99:99')
        self.mark(self.rina, status='leave')
        self.mark(self.rina, status='present', shift='9999')
        self.assertFalse(AttendanceDay.objects.exists())
        self.mark(self.rina, day=timezone.localdate() + timedelta(days=5), status='present')
        self.assertEqual(AttendanceDay.objects.get().day, timezone.localdate())

    def test_roster_saves_copies_and_beats_a_holiday(self):
        url = f'{BASE}/roster?week={DAY}'
        self.client.post(url, {f'was-{self.rina.pk}': ',,,,,,', f'day-{self.rina.pk}-0': self.morning.pk, f'day-{self.rina.pk}-6': 'off'})
        self.assertEqual(RosterDay.objects.count(), 2)
        self.client.post(f'{BASE}/roster?week={DAY + timedelta(days=9)}', {'action': 'copy'})
        self.assertEqual(RosterDay.objects.get(day=DAY + timedelta(days=7)).shift, self.morning)
        self.client.post(f'{BASE}/setup', {'action': 'holiday', 'name': 'Eid', 'day': DAY})
        self.assertEqual((self.status(self.rina), self.status(self.kamal)), ('', 'holiday'))
        self.assertEqual(self.status(self.rina, DAY + timedelta(days=6)), 'off')
        self.client.post(f'{BASE}/setup', {'action': 'remove_holiday', 'id': Holiday.objects.get().pk})
        self.assertEqual(self.status(self.kamal), '')

    def test_leave_days_balance_and_unpaid_part(self):
        Holiday.objects.create(day=DAY + timedelta(days=1), name='Eid')
        self.assertEqual(self.leave(last=DAY + timedelta(days=2)).status_code, 302)
        first = LeaveRequest.objects.get()
        self.assertEqual((first.days, self.status(self.rina)), (2, ''))
        self.assertEqual(self.leave().status_code, 400)
        self.assertEqual(self.decide(first, 'approve').unpaid_days, 0)
        self.assertEqual((self.status(self.rina), self.status(self.rina, DAY + timedelta(days=1))), ('leave', 'holiday'))
        self.leave(DAY + timedelta(days=10), DAY + timedelta(days=12))
        second = self.decide(LeaveRequest.objects.first(), 'approve')
        self.assertEqual((second.days, second.unpaid_days), (3, 2))
        self.assertEqual(balances([self.rina.pk], 2026)[self.rina.pk][self.casual.pk], (3, 3, 0))
        self.assertEqual(self.decide(first, 'cancel').status, 'approved')
        self.assertEqual(self.decide(first, 'cancel', 'Came to work').status, 'cancelled')
        self.assertEqual(self.status(self.rina), '')
        self.assertEqual(self.decide(first, 'approve').status, 'cancelled')

    def test_wrong_leave_is_refused(self):
        for first, last, extra in ((DAY, DAY - timedelta(days=1), {}), (date(2026, 12, 30), date(2027, 1, 2), {}),
                                   (DAY, DAY + timedelta(days=1), {'half_day': '1'}), (date(2025, 12, 1), None, {})):
            self.assertEqual(self.leave(first, last, **extra).status_code, 400, (first, last))
        self.assertEqual(self.leave(half_day='1').status_code, 302)
        self.assertEqual(LeaveRequest.objects.get().days, Decimal('0.5'))

    def test_unused_days_move_to_the_next_year_up_to_the_limit(self):
        LeaveType.objects.filter(pk=self.casual.pk).update(carry_days=2, created_at='2026-01-01T06:00:00Z')
        LeaveRequest.objects.create(employee=self.rina, leave_type=self.casual, starts_on=DAY, ends_on=DAY, days=2, status='approved')
        found = balances([self.rina.pk, self.kamal.pk], 2027)
        self.assertEqual((found[self.rina.pk][self.casual.pk][0], found[self.kamal.pk][self.casual.pk][0]), (4, 5))
        self.assertEqual(balances([self.kamal.pk], 2026)[self.kamal.pk][self.casual.pk][0], 3)

    def test_machine_files_are_understood(self):
        for text in ('  12\t2026-06-06 08:01:22\t1\t0\t1\t0', 'Name,AC-No.,Time\nRina,12,06/06/2026 08:01 AM', 'EMP-00012;6-6-2026;8:01',
                     '12,2026/06/06,08:01'):
            punches, skipped = read_punches(text)
            self.assertEqual([(n, str(m)) for n, m in punches], [(12, '2026-06-06 08:01:00')], text)
            self.assertEqual(skipped, 0, text)
        self.assertEqual(read_punches('12,05/12/2026 01:00 PM')[0][0][1].isoformat(), '2026-12-05T13:00:00')
        self.assertEqual(read_punches('hello\n12,45/45/2026 08:00'), ([], 2))

    def test_import_previews_then_saves_and_keeps_hand_marked_days(self):
        RosterDay.objects.create(employee=self.rina, day=DAY, shift=self.night)
        self.mark(self.kamal, status='absent')
        rina, kamal = self.rina.pk, self.kamal.pk
        text = f'{rina},2026-06-06 20:30\n{rina},2026-06-07 09:00\n{kamal},2026-06-06 08:00\n{kamal},2026-06-07 08:00\n999,2026-06-06 08:00\n'
        page = self.client.post(f'{BASE}/attendance/import', {'file': SimpleUploadedFile('a.csv', text.encode())})
        self.assertContains(page, '2 of 3 records will be saved')
        self.assertContains(page, '999')
        self.assertEqual(AttendanceDay.objects.count(), 1)
        for _ in range(2):
            self.client.post(f'{BASE}/attendance/import', {'text': text, 'confirm': '1'})
        self.assertEqual(AttendanceDay.objects.count(), 3)
        night = AttendanceDay.objects.get(employee=self.rina)
        self.assertEqual((night.day, night.late_minutes, night.overtime_minutes), (DAY, 30, 60))
        self.assertEqual(self.status(self.kamal), 'absent')

    def test_setup_rules(self):
        url = f'{BASE}/setup'
        shift = {'action': 'shift', 'name': 'Evening', 'starts_at': '14:00', 'ends_at': '20:00', 'late_after': 5, 'overtime_after': 0}
        self.client.post(url, {**shift, 'is_active': '1'})
        row = WorkShift.objects.get(name='Evening')
        self.client.post(url, {**shift, 'id': row.pk, 'name': 'Late evening'})
        row.refresh_from_db()
        self.assertEqual((row.name, row.is_active), ('Late evening', False))
        self.client.post(url, {**shift, 'name': 'Morning'})
        self.client.post(url, {**shift, 'name': 'Zero', 'ends_at': '14:00'})
        self.assertEqual(WorkShift.objects.count(), 3)
        for _ in range(2):
            self.client.post(url, {'action': 'standard'})
        self.assertEqual(LeaveType.objects.count(), 3)

    def test_every_page_opens_and_the_dashboard_counts_today(self):
        today = timezone.localdate()
        self.mark(self.rina, day=today, status='present', shift=self.morning.pk, check_in='09:00', check_out='16:00')
        self.leave(today, person=self.kamal)
        self.assertContains(self.client.get(BASE), '1 leave request waiting')
        self.decide(LeaveRequest.objects.get(), 'approve')
        for path in ('', '/attendance', '/attendance?day=2026-06-06&department=Ward', '/attendance/month', '/attendance/month?month=2026-06',
                     '/attendance/month?month=bad', '/attendance/import', '/roster', '/leave', '/leave?status=approved&q=EMP-2',
                     '/leave?view=balance', '/leave?view=calendar', '/setup', '/setup?year=2027'):
            self.assertEqual(self.client.get(BASE + path).status_code, 200, path)
        self.assertContains(self.client.get(BASE), '0 absent, 1 on leave, 0 not marked')
        month = self.client.get(f'{BASE}/attendance/month')
        self.assertContains(month, 'Late 1h 00m')
        self.assertContains(month, '2h 00m')

    def test_payroll_staff_see_the_month_but_change_nothing(self):
        user = User.objects.create(username='clerk', password='x')
        UserPermission.objects.create(user=user, page_key='payroll')
        self.client = self.sign_in(user.pk, 'user')
        self.assertEqual(self.client.get(f'{BASE}/attendance/month').status_code, 200)
        for path in ('/attendance', '/attendance/import', '/roster', '/leave', '/setup'):
            self.assertNotEqual(self.client.get(BASE + path).status_code, 200, path)
        self.mark(self.rina, status='present')
        self.assertFalse(AttendanceDay.objects.exists())
