"""Count hospital registrations in the same capacity pool as online bookings.

Registrations made before a session starts belong to the next session; visits
during a session stay in that session's shift, including mornings ending at 14:00.
Existing online bookings are matched once by doctor, day, patient name and phone.
No appointment or patient records are created while calculating availability.
"""
from collections import defaultdict
from datetime import datetime, timedelta

from django.db.models.functions import Lower, Trim

from hospital.models import Patient
from .booking_validation import normalize_phone, patient_identity
from .models import Appointment, Doctor, Schedule


def shift_key(day, start):
    return str(day), 'morning' if str(start) < '12:00' else 'evening'


def identity(name, phone):
    try:
        phone = normalize_phone(phone or '')
    except ValueError:
        phone = (phone or '').strip()
    return patient_identity(name or ''), phone


def registration_occupancy(doctor_id, schedules=None, day=None):
    """Return extra occupied positions and shift totals, excluding online matches."""
    if schedules is None:
        schedules = Schedule.objects.filter(doctor_id=doctor_id, date=day).values(
            'id', 'date', 'start_time', 'end_time', 'capacity', 'active')
    sessions = [dict(row) for row in schedules]
    slots, counts, totals = defaultdict(set), defaultdict(int), defaultdict(int)
    result = {'slots': slots, 'sessions': counts, 'shifts': totals}
    if not sessions:
        return result
    doctor = Doctor.objects.select_related('hms_doctor', 'user').get(pk=doctor_id)
    names = {doctor.user.name.strip().casefold()}
    if doctor.hms_doctor:
        names.add(doctor.hms_doctor.name.strip().casefold())
    days = sorted({str(s['date']) for s in sessions})
    last_day = (datetime.fromisoformat(days[-1]) + timedelta(days=1)).date().isoformat()
    visits = Patient.objects.annotate(registered_doctor=Lower(Trim('doctor_name'))).filter(
        registered_doctor__in=names, created_at__gte=days[0], created_at__lt=last_day,
        daily_patient_id__isnull=False, patientvisitreturn__isnull=True,
    ).values('id', 'name', 'phone', 'created_at').order_by('created_at', 'id')
    visits = list(visits)
    if not visits:
        return result
    by_day = defaultdict(list)
    for s in sessions:
        s['date'] = str(s['date'])
        s['start_time'], s['end_time'] = str(s['start_time'])[:5], str(s['end_time'])[:5]
        by_day[s['date']].append(s)
    online = defaultdict(list)
    occupied = defaultdict(set)
    for a in Appointment.objects.filter(schedule__doctor_id=doctor_id,
            schedule__date__in=days).exclude(status='cancelled').values(
            'patient_name', 'phone', 'slot', 'schedule_id', 'schedule__date'):
        occupied[a['schedule_id']].add(a['slot'])
        online[(str(a['schedule__date']), identity(a['patient_name'], a['phone']))].append(a)
    for visit in visits:
        try:
            registered = datetime.fromisoformat(visit['created_at'])
        except (ValueError, TypeError):
            continue
        day = registered.date().isoformat()
        candidates = sorted(by_day[day], key=lambda s: (s['start_time'], s['id']))
        if not candidates:
            continue
        matches = online[(day, identity(visit['name'], visit['phone']))]
        if matches:
            matches.pop(0)
            continue
        clock = registered.strftime('%H:%M')
        preferred = next((s for s in candidates if s['start_time'] <= clock < s['end_time']), None)
        preferred = preferred or next((s for s in candidates if clock < s['start_time']), candidates[-1])
        key = shift_key(day, preferred['start_time'])
        totals[key] += 1
        same_shift = [s for s in candidates if s['active'] and shift_key(day, s['start_time']) == key]
        same_shift.sort(key=lambda s: (s['id'] != preferred['id'], s['start_time'], s['id']))
        assigned = False
        for session in same_shift:
            used = occupied[session['id']] | slots[session['id']]
            free = next((i for i in range(session['capacity']) if i not in used), None)
            if free is not None:
                slots[session['id']].add(free)
                counts[session['id']] += 1
                assigned = True
                break
        if not assigned:
            counts[preferred['id']] += 1
    return result


def include_registrations(schedules, session_count='session_booked'):
    """Add hospital visits to preloaded public/staff session counters."""
    rows = [dict(row) for row in schedules]
    grouped = defaultdict(list)
    for row in rows:
        grouped[row['doctor_id']].append(row)
    for doctor_id, doctor_rows in grouped.items():
        extra = registration_occupancy(doctor_id, doctor_rows)
        for row in doctor_rows:
            row[session_count] += extra['sessions'][row['id']]
            row['daily_booked'] += extra['shifts'][shift_key(row['date'], row['start_time'])]
            row['_registered_slots'] = extra['slots'][row['id']]
    return rows
