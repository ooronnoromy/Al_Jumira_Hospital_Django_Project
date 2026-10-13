"""Normalize patient contact details consistently across public and staff bookings."""
import hashlib
import json
import re


def normalize_phone(value):
    value = value.strip().translate(str.maketrans('০১২৩৪৫৬৭৮৯', '0123456789'))
    if not re.fullmatch(r'\+?[0-9 ()-]{7,25}', value):
        raise ValueError('Enter a valid phone number.')
    phone = re.sub(r'[ ()-]', '', value)
    if not 7 <= len(phone.lstrip('+')) <= 15:
        raise ValueError('Enter a valid phone number.')
    for prefix in ('+880', '00880', '880'):
        if phone.startswith(prefix):
            phone = '0' + phone[len(prefix):]
            break
    if not (re.fullmatch(r'0[1-9][0-9]{9}', phone) or re.fullmatch(r'\+[1-9][0-9]{6,14}', phone)):
        raise ValueError('Enter an 11-digit Bangladesh number, or a valid international number with country code.')
    return phone


def phone_aliases(phone):
    if phone.startswith('0') and len(phone) == 11:
        return (phone, '+880' + phone[1:], '880' + phone[1:], '00880' + phone[1:])
    return (phone,)


def patient_identity(name):
    return ' '.join(name.split()).casefold()


def session_version(schedule, doctor=None):
    """Detect changes to the time, room, doctor or fee displayed before confirmation."""
    values = [schedule[key] for key in ('id', 'doctor_id', 'date', 'start_time', 'end_time', 'interval', 'capacity', 'location')]
    values.extend((doctor['name'], doctor['specialty'], doctor['fee']) if doctor is not None else
                  (schedule['doctor_name'], schedule['specialty'], schedule['fee']))
    return hashlib.sha256(json.dumps(values, ensure_ascii=False).encode('utf-8')).hexdigest()
