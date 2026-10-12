"""One human-readable date format for clinic pages and exported receipts."""
import re
from datetime import date, datetime

WEEKDAY_NAMES = ('Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday')


def format_time(value):
    if not value:
        return ''
    try:
        return datetime.fromisoformat('2000-01-01T' + str(value)).strftime('%I:%M %p')
    except ValueError:
        return str(value)


def format_date(value: str | date | datetime | None) -> str:
    if not value:
        return ''
    if isinstance(value, (date, datetime)):
        parsed = value
    else:
        try:
            parsed = datetime.fromisoformat(value)
        except ValueError:
            return value
    return f'{WEEKDAY_NAMES[parsed.weekday()]}, {parsed.day:02d}-{parsed.month:02d}-{parsed.year:04d}'


def format_datetime(value: str | datetime | None) -> str:
    if not value:
        return ''
    try:
        parsed = datetime.fromisoformat(value) if isinstance(value, str) else value
    except ValueError:
        return str(value)
    return f'{format_date(parsed)} · {parsed:%H:%M:%S}'


def format_dates_in_text(value: str) -> str:
    return re.sub(r'\b[0-9]{4}-[0-9]{2}-[0-9]{2}\b', lambda match: format_date(match.group()), value)
