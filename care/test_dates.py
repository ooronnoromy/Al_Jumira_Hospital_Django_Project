import unittest
from datetime import date, datetime
from html.parser import HTMLParser

from .date_format import format_date, format_datetime, format_dates_in_text


class TextParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts = []

    def handle_data(self, data):
        self.parts.append(data)


def visible_text(response):
    parser = TextParser()
    parser.feed(response.get_data(as_text=True))
    return ' '.join(parser.parts)


class DateFormatTests(unittest.TestCase):
    def test_day_month_year_and_full_weekday(self):
        self.assertEqual(format_date('2026-10-13'), 'Tuesday, 13-10-2026')
        self.assertEqual(format_date(date(2024, 2, 29)), 'Thursday, 29-02-2024')
        self.assertEqual(format_date(datetime(2026, 1, 2, 8)), 'Friday, 02-01-2026')

    def test_log_timestamp_preserves_its_utc_time(self):
        self.assertEqual(format_datetime('2026-10-13 23:45:12'), 'Tuesday, 13-10-2026 · 23:45:12')
        self.assertEqual(format_datetime('2026-10-13T23:45:12+00:00'), 'Tuesday, 13-10-2026 · 23:45:12')

    def test_dates_inside_older_audit_messages_are_formatted(self):
        self.assertEqual(format_dates_in_text('Closed 2026-10-13 and 2026-10-14.'),
                         'Closed Tuesday, 13-10-2026 and Wednesday, 14-10-2026.')

    def test_optional_dates_and_invalid_values_do_not_break_rendering(self):
        self.assertEqual(format_date(None), '')
        self.assertEqual(format_date(''), '')
        self.assertEqual(format_date('invalid'), 'invalid')
        self.assertEqual(format_datetime('invalid'), 'invalid')


