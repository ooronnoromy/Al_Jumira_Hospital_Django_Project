import unittest
from datetime import datetime, timedelta

from .appointment_calendar import build_calendar


def visit(day, count=4, active=1, limit=25, booked=0, start='16:00', end='17:00'):
    return ({'date': day, 'active': active, 'daily_limit': limit, 'daily_booked': booked,
             'start_time': start, 'end_time': end}, [{} for _ in range(count)])


class CalendarTests(unittest.TestCase):
    def setUp(self):
        self.current = datetime(2026, 10, 8, 10)

    def test_selected_date_reports_available_full_unavailable_and_unscheduled(self):
        sessions = [visit('2026-10-09'), visit('2026-10-10', count=0, booked=25),
                    visit('2026-10-11', active=0, count=0)]
        for day, status in (('09', 'available'), ('10', 'full'), ('11', 'unavailable'), ('12', 'unscheduled')):
            with self.subTest(status=status):
                selected = f'2026-10-{day}'
                result = build_calendar(sessions, self.current, selected)
                self.assertEqual(result['selected_date'], selected)
                self.assertEqual(result['selection']['status'], status)
                self.assertEqual(sum(cell['selected'] for week in result['weeks'] for cell in week), 1)

    def test_shared_daily_limit_is_not_counted_once_per_session(self):
        sessions = [visit('2026-10-09', count=6, booked=22), visit('2026-10-09', count=10, booked=22, start='18:00', end='19:00')]
        result = build_calendar(sessions, self.current, '2026-10-09')
        self.assertEqual(result['selection']['places'], 3)
        self.assertIn('3 patient places', result['selection']['message'])

    def test_past_and_invalid_dates_are_rejected_without_selecting_another_visit(self):
        for value in ('2026-10-07', '2026-02-30', '2026-1-2', 'not-a-date', '9999-12-31'):
            with self.subTest(value=value):
                result = build_calendar([visit('2026-10-09')], self.current, value)
                self.assertEqual(result['selection']['status'], 'invalid')
                self.assertNotEqual(result['selected_date'], '2026-10-09')

    def test_calendar_adds_independent_morning_and_evening_places(self):
        sessions = [visit('2026-10-09', count=4, limit=3, booked=2, start='09:00', end='10:00'),
                    visit('2026-10-09', count=4, limit=5, booked=2)]
        result = build_calendar(sessions, self.current, '2026-10-09')
        self.assertEqual(result['selection']['places'], 4)

    def test_closed_today_is_not_shown_as_available(self):
        result = build_calendar([visit('2026-10-08', count=0, start='08:00', end='09:00')], self.current, '2026-10-08')
        self.assertEqual(result['selection']['status'], 'closed')

    def test_calendar_has_seven_columns_and_handles_leap_day(self):
        result = build_calendar([visit('2028-02-29')], datetime(2028, 2, 15, 10), '2028-02-29')
        self.assertEqual(result['month_label'], 'February 2028')
        self.assertEqual(len(result['weeks']), 6)
        self.assertTrue(all(len(week) == 7 for week in result['weeks']))
        self.assertEqual(result['next_month'], '2028-03')
        self.assertIsNone(result['previous_month'])
        selected = [cell for week in result['weeks'] for cell in week if cell['selected']]
        self.assertEqual(selected[0]['number'], 29)
        self.assertTrue(any(cell['past'] for week in result['weeks'] for cell in week))

    def test_navigation_across_new_year_and_invalid_months(self):
        result = build_calendar([visit('2027-01-04')], datetime(2026, 12, 30, 10), requested_month='2027-01')
        self.assertEqual(result['previous_month'], '2026-12')
        self.assertEqual(result['next_month'], '2027-02')
        self.assertEqual(result['selected_date'], '2027-01-04')
        result = build_calendar([], self.current, requested_month='2026-99')
        self.assertEqual(result['month'], '2026-10')
        self.assertEqual(result['selection']['status'], 'pending')


