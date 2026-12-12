"""Private appointment calendar downloads using RFC 5545 iCalendar."""
import hashlib
import re
from datetime import datetime, timedelta, timezone


def _text(value):
    value = str(value).replace('\r\n', '\n').replace('\r', '\n')
    value = re.sub(r'[\x00-\x08\x0b-\x1f\x7f]', '', value)
    return value.replace('\\', '\\\\').replace('\n', r'\n').replace(';', r'\;').replace(',', r'\,')


def _fold(line):
    """Keep physical lines within 75 UTF-8 octets without splitting characters."""
    parts, part, size = [], '', 0
    for char in line:
        width = len(char.encode('utf-8'))
        if size + width > 75:
            parts.append(part)
            part, size = ' ', 1
        part += char
        size += width
    parts.append(part)
    return '\r\n'.join(parts)


def appointment_ical(appointment, starts_at, clinic, generated_at=None):
    if starts_at.tzinfo is None:
        raise ValueError('Calendar appointments require an explicit time zone.')
    stamp = generated_at or datetime.now(timezone.utc)
    ends_at = starts_at + timedelta(minutes=appointment['interval'])
    uid = hashlib.sha256(f"{appointment['id']}:{appointment['token']}".encode()).hexdigest()
    description = (
        f"Doctor: {appointment['doctor_name']}\nSerial: {appointment['serial']}\n"
        f"Hospital: {clinic.get('clinic_name', 'Al-Jumira Hospital')}\n"
        f"Contact: {clinic.get('phone', '')}\n"
        'Bring your appointment receipt and relevant previous reports. '
        'Check your online receipt before travelling. This calendar copy does not '
        'update automatically if your appointment changes.'
    )
    location = ', '.join(str(value) for value in (appointment['location'], clinic.get('address', '')) if value)
    lines = [
        'BEGIN:VCALENDAR', 'VERSION:2.0', 'PRODID:-//Al-Jumira Hospital//Appointments//EN',
        'CALSCALE:GREGORIAN', 'BEGIN:VEVENT', f'UID:{uid}@al-jumira-hospital',
        f'DTSTAMP:{stamp.astimezone(timezone.utc):%Y%m%dT%H%M%SZ}',
        f'DTSTART:{starts_at.astimezone(timezone.utc):%Y%m%dT%H%M%SZ}',
        f'DTEND:{ends_at.astimezone(timezone.utc):%Y%m%dT%H%M%SZ}',
        'SUMMARY:Hospital appointment', f'DESCRIPTION:{_text(description)}',
        f'LOCATION:{_text(location)}', 'STATUS:CONFIRMED', 'CLASS:PRIVATE',
        'TRANSP:OPAQUE', 'BEGIN:VALARM', 'ACTION:DISPLAY', 'TRIGGER:-PT1H',
        'DESCRIPTION:Hospital appointment in one hour', 'END:VALARM',
        'END:VEVENT', 'END:VCALENDAR',
    ]
    return ('\r\n'.join(_fold(line) for line in lines) + '\r\n').encode('utf-8')
