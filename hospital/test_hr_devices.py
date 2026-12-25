"""Attendance devices: the WebSocket conversation, turning punches into attendance, and the page."""
import asyncio
import json
import re
from datetime import date, datetime, time, timedelta
from unittest.mock import patch

from asgiref.sync import sync_to_async
from django.test import override_settings
from django.utils import timezone
from websockets.asyncio.client import connect
from websockets.exceptions import ConnectionClosed, InvalidStatus

from . import device_server, hr_devices, test_hr_attendance
from .models import AttendanceDay, AttendanceDevice, AttendancePunch, Employee, PayrollMonth, Payslip, RosterDay, User, UserPermission

DAY, PAGE = test_hr_attendance.DAY, f'{test_hr_attendance.BASE}/devices'
SECRET = 'abcdefgh2345'


@override_settings(ROOT_URLCONF='pulse_hms.hospital_test_urls')
class DeviceTests(test_hr_attendance.AttendanceTests):
    def setUp(self):
        super().setUp()
        self.device = AttendanceDevice.objects.create(name='Gate', secret_hash=hr_devices._hash(SECRET))
        device_server._history.clear()

    def punch(self, *moments, person=None, number=None):
        hr_devices.save_punches(self.device.pk, [{'enrollid': number or (person or self.rina).pk, 'time': f'{moment:%Y-%m-%d %H:%M:%S}', 'mode': 1} for moment in moments])

    def at(self, hour, minute=0, day=DAY):
        return datetime.combine(day, time(hour, minute))

    def row(self, person=None, day=DAY):
        row = AttendanceDay.objects.filter(employee=person or self.rina, day=day).first()
        return row and (row.status, row.check_in, row.check_out, row.late_minutes, row.overtime_minutes)

    # --- punches to attendance ---

    def test_punches_become_attendance_and_grow_during_the_day(self):
        RosterDay.objects.create(employee=self.rina, day=DAY, shift=self.morning)
        self.punch(self.at(8, 20))
        hr_devices.apply_punches()
        self.assertEqual(self.row(), ('present', time(8, 20), None, 20, 0))
        self.punch(self.at(8, 20), self.at(8, 21), self.at(15))
        hr_devices.apply_punches()
        self.assertEqual(self.row(), ('present', time(8, 20), time(15), 20, 60))
        self.assertEqual((AttendancePunch.objects.count(), AttendancePunch.objects.filter(applied=False).count()), (3, 0))

    def test_night_shift_ends_the_next_morning(self):
        RosterDay.objects.create(employee=self.rina, day=DAY, shift=self.night)
        self.punch(self.at(20))
        hr_devices.apply_punches()
        self.punch(self.at(8, 5, DAY + timedelta(days=1)))
        hr_devices.apply_punches()
        self.assertEqual((self.row(), self.row(day=DAY + timedelta(days=1))), (('present', time(20), time(8, 5), 0, 0), None))

    def test_marked_days_and_approved_months_stay(self):
        self.mark(self.rina, status='absent')
        self.punch(self.at(8))
        payroll = PayrollMonth.objects.create(month=date(2026, 6, 1), status='approved')
        Payslip.objects.create(payroll=payroll, employee=self.kamal)
        self.punch(self.at(8), person=self.kamal)
        hr_devices.apply_punches()
        self.assertEqual((self.row()[0], self.row(self.kamal)), ('absent', None))

    def test_unknown_numbers_wait_and_bad_records_are_left_out(self):
        self.punch(self.at(8), number=777)
        hr_devices.save_punches(self.device.pk, [None, {}, {'enrollid': 0, 'time': '2026-06-06 08:00:00'}, {'enrollid': 'x', 'time': '2026-06-06 08:00:00'},
                                                 {'enrollid': 5, 'time': '2026-13-06 08:00:00'}, {'enrollid': 5, 'time': '2090-01-01 08:00:00'}])
        hr_devices.apply_punches()
        self.assertEqual((AttendancePunch.objects.count(), AttendanceDay.objects.count()), (1, 0))
        Employee.objects.create(pk=777, full_name='New', designation='x', department='x', phone='0', joining_date=date(2026, 1, 1), employment_type='full_time', status='active')
        hr_devices.apply_punches()
        self.assertEqual(AttendanceDay.objects.get().employee_id, 777)

    def test_recheck_uses_a_roster_filled_in_later(self):
        today = timezone.localdate()
        self.punch(self.at(0, 1, today))
        hr_devices.apply_punches()
        early = test_hr_attendance.WorkShift.objects.create(name='Early', starts_at=time(23, 30), ends_at=time(7))
        RosterDay.objects.create(employee=self.rina, day=today - timedelta(days=1), shift=early)
        hr_devices.apply_punches(recheck=True)
        self.assertEqual(self.row(day=today - timedelta(days=1))[3], 31)

    # --- the conversation ---

    async def talk(self, script, secret=SECRET):
        async with device_server.server('127.0.0.1', 0) as running:
            port = running.sockets[0].getsockname()[1]
            async with connect(f'ws://127.0.0.1:{port}/device/{secret}') as socket:
                async def say(**message):
                    await socket.send(json.dumps(message))

                async def hear():
                    return json.loads(await asyncio.wait_for(socket.recv(), 5))
                return await script(say, hear)

    async def test_register_send_and_answer(self):
        async def script(say, hear):
            await say(cmd='reg', sn='SN1', devinfo={'modelname': 'AI-1'})
            hello, clock = await hear(), await hear()
            await say(cmd='sendlog', sn='SN1', count=1, logindex=42, record=[{'enrollid': self.rina.pk, 'time': '2026-06-06 08:00:00', 'mode': 8, 'image': 'x'}])
            return hello, clock, await hear()
        hello, clock, answer = await self.talk(script)
        self.assertEqual((hello['ret'], hello['result'], hello['nosendlog'], clock['cmd']), ('reg', True, 0, 'settime'))
        self.assertEqual(set(answer), {'ret', 'result', 'cloudtime', 'access'})
        punch = await AttendancePunch.objects.aget()
        device = await AttendanceDevice.objects.aget()
        self.assertEqual((punch.method, device.serial_number, device.model_name, device.last_seen_at is not None), ('Face', 'SN1', 'AI-1', True))
        self.assertEqual((await sync_to_async(self.row)())[:2], ('present', time(8)))

    async def test_no_answer_when_saving_fails_so_the_device_sends_again(self):
        async def script(say, hear):
            await say(cmd='sendlog', sn='SN1', record=[{'enrollid': self.rina.pk, 'time': '2026-06-06 08:00:00'}])
            return await hear()
        with patch.object(hr_devices, 'save_punches', side_effect=RuntimeError('database is down')), self.assertLogs('django', 'ERROR'):
            with self.assertRaises(ConnectionClosed):
                await self.talk(script)
        self.assertTrue((await self.talk(script))['result'])
        # Attendance that cannot be worked out is another matter: the punch is safe, so it is answered.
        with patch.object(hr_devices, 'apply_punches', side_effect=RuntimeError('locked')), self.assertLogs('django', 'ERROR'):
            self.assertTrue((await self.talk(script))['result'])

    async def test_strangers_are_refused(self):
        for secret in ('zzzzzzzzzzzz', 'x', '', SECRET + '/more'):
            with self.assertRaises(InvalidStatus) as refused:
                await self.talk(None, secret)
            self.assertEqual(refused.exception.response.status_code, 403)

        async def script(say, hear, serial='SN1'):
            await say(cmd='sendlog', sn=serial, record=[])
            return await hear()
        await self.talk(script)
        with self.assertRaises(ConnectionClosed), self.assertLogs('django', 'WARNING'):  # another device, same address
            await self.talk(lambda say, hear: script(say, hear, 'SN2'))

        async def switched_off(say, hear):
            await script(say, hear)
            await AttendanceDevice.objects.aupdate(is_active=False)
            return await script(say, hear)
        with self.assertRaises(ConnectionClosed), self.assertLogs('django', 'WARNING'):
            await self.talk(switched_off)

    async def test_history_is_read_page_by_page(self):
        def page(hour):
            return [{'enrollid': self.rina.pk, 'time': f'2026-06-06 {hour:02d}:00:00'}]

        async def script(say, hear):
            await say(cmd='reg', sn='SN1')
            asked = [await hear()]
            while asked[-1]['cmd' if 'cmd' in asked[-1] else 'ret'] != 'getalllog':
                asked.append(await hear())
            await say(ret='getalllog', sn='SN1', result=True, count=2, **{'from': 0}, to=1, record=page(8))
            answers = [await hear(), await hear()]
            await say(ret='getalllog', sn='SN1', result=True, count=2, **{'from': 1}, to=2, record=page(15))
            answers.append(await hear())
            await say(cmd='sendlog', sn='SN1', record=[])
            answers.append(await hear())  # nothing more was asked for
            return asked[-1], answers
        with patch.object(device_server, 'SETTLE', 0.1):
            asked, answers = await self.talk(script)
        self.assertEqual((asked['stn'], asked['to']), (True, str(timezone.localdate())))
        self.assertEqual([a.get('stn', a.get('ret')) for a in answers], ['getalllog', False, 'getalllog', 'sendlog'])
        self.assertEqual((await sync_to_async(self.row)())[1:3], (time(8), time(15)))

    # --- the page ---

    def test_page_makes_an_address_once(self):
        page = self.client.post(PAGE, {'action': 'add', 'name': 'Ward'}).content.decode()
        url = re.search(r'ws://[^"]+/device/(\w+)', page)
        self.assertEqual(hr_devices.find_device(url[1])[0], AttendanceDevice.objects.get(name='Ward').pk)
        self.assertNotIn(url[1], self.client.get(PAGE).content.decode())
        self.assertIn('problem=', self.client.post(PAGE, {'action': 'add', 'name': 'ward'})['Location'])
        self.client.post(PAGE, {'action': 'renew', 'device': AttendanceDevice.objects.get(name='Ward').pk})
        self.assertIsNone(hr_devices.find_device(url[1]))
        self.client.post(PAGE, {'action': 'off', 'device': self.device.pk})
        self.assertIsNone(hr_devices.find_device(SECRET))
        self.client.post(PAGE, {'action': 'on', 'device': self.device.pk})
        self.assertTrue(hr_devices.find_device(SECRET))
        with override_settings(DEVICE_SERVER_URL='wss://devices.example'):
            self.assertContains(self.client.post(PAGE, {'action': 'renew', 'device': self.device.pk}), 'wss://devices.example/device/')

    def test_page_shows_unknown_numbers_and_staff_cannot_open_it(self):
        self.punch(timezone.localtime().replace(tzinfo=None), number=777)
        self.assertContains(self.client.get(PAGE), 'No employee has these numbers from the device: 777')
        user = User.objects.create(username='hr', password='x')
        UserPermission.objects.create(user=user, page_key='hr_management')
        self.assertEqual(self.sign_in(user.pk, 'user').get(PAGE).status_code, 302)

    def test_dashboard(self):
        day, url = DAY + timedelta(days=1), f'{PAGE}/dashboard?day={DAY}'
        for person in (self.rina, self.kamal):
            RosterDay.objects.create(employee=person, day=DAY, shift=self.morning if person == self.rina else self.night)
        third = Employee.objects.create(full_name='Absent One', designation='x', department='Lab', phone='0', joining_date=date(2026, 1, 1), employment_type='full_time', status='active')
        self.punch(self.at(8, 30), self.at(11), self.at(14, 5))
        self.punch(self.at(20), self.at(8, 0, day), person=self.kamal)
        page = self.client.get(url)
        for text in ('2 of 3', '5h 35m', '12h 00m', '0h 30m', '08:30 AM, 11:00 AM, 02:05 PM', '4 punches received'):
            self.assertContains(page, text)
        self.assertEqual(AttendanceDay.objects.count(), 0)  # looking saves nothing
        for show, names in (('late', ['Rina Das']), ('none', ['Absent One']), ('out', ['Kamal Hossain', 'Rina Das']), ('in', [])):
            found = re.findall(r'<tr><td><strong>([^<]+)', self.client.get(f'{url}&show={show}').content.decode())
            self.assertEqual([n for n in found if n], names, show)
        self.assertContains(self.client.get(f'{url}&department=Lab'), 'Absent One')
        self.leave(person=third)
        self.assertContains(self.client.get(url), 'No punch')
        self.decide(test_hr_attendance.LeaveRequest.objects.get(), 'approve')
        self.assertContains(self.client.get(url), 'Leave: Casual')
        for query in ('', '?day=bad', '?day=2099-01-01', '?show=x&page=9', '?q=zzz'):
            self.assertEqual(self.client.get(f'{PAGE}/dashboard{query}').status_code, 200, query)

    def test_dashboard_today_and_who_may_see_it(self):
        self.punch(timezone.localtime().replace(tzinfo=None))
        page = self.client.get(f'{PAGE}/dashboard/feed')
        self.assertContains(page, 'At work')
        self.assertContains(page, 'data-hr-part="staff"')
        for key, status in (('hr_management', 200), ('payroll', 302)):
            user = User.objects.create(username=key, password='x')
            UserPermission.objects.create(user=user, page_key=key)
            self.assertEqual(self.sign_in(user.pk, 'user').get(f'{PAGE}/dashboard').status_code, status)

    def test_offline_notification(self):
        def kinds():
            return [item['kind'] for item in self.client.get('/notifications/feed').json()['notifications']]
        self.assertNotIn('device', kinds())  # never connected yet
        AttendanceDevice.objects.update(last_seen_at=timezone.now() - timedelta(minutes=50))
        self.assertNotIn('device', kinds())
        AttendanceDevice.objects.update(last_seen_at=timezone.now() - timedelta(minutes=70))
        self.assertIn('device', kinds())


for name in [n for n in dir(test_hr_attendance.AttendanceTests) if n.startswith('test_')]:
    setattr(DeviceTests, name, None)
