"""Expand weekly routines into ordinary, stable appointment sessions."""
import json
import re
from datetime import date, datetime, timedelta

WEEKDAYS = ('Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday')
BOOKING_DAYS = 60


def plan_session(start_time, end_time, patient_limit):
    """Choose spacing and capacity from working hours without another admin setting."""
    from datetime import datetime
    start = datetime.strptime(start_time, '%H:%M')
    end = datetime.strptime(end_time, '%H:%M')
    minutes = int((end-start).total_seconds() // 60)
    if minutes < 5:
        raise ValueError('End time must be after start time, with at least five minutes available.')
    if start_time < '12:00' and end_time > '12:00':
        raise ValueError('Morning sessions must end by noon. Create a separate evening session for times after noon.')
    interval = max(5, min(120, minutes // patient_limit))
    capacity = min(patient_limit, minutes // interval, 200)
    return interval, capacity


def shift_label(start_time):
    return 'Morning' if start_time < '12:00' else 'Evening'


def delete_routine(connection, routine, today):
    """Remove a routine in the caller's transaction while preserving receipts."""
    future = connection.execute(
        'SELECT s.id,s.date,s.start_time,EXISTS(SELECT 1 FROM appointments a WHERE a.schedule_id=s.id) receipts '
        'FROM schedules s JOIN routine_sessions rs ON rs.schedule_id=s.id WHERE rs.routine_id=? AND s.date>=?',
        (routine['id'], today.isoformat())
    ).fetchall()
    removed = preserved = 0
    for scheduled in future:
        if scheduled['receipts']:
            connection.execute('UPDATE schedules SET active=0 WHERE id=?', (scheduled['id'],))
            preserved += 1
        else:
            connection.execute('DELETE FROM routine_sessions WHERE schedule_id=?', (scheduled['id'],))
            connection.execute('DELETE FROM schedules WHERE id=?', (scheduled['id'],))
            removed += 1
    # Historical sessions and sessions with receipts become independent sessions.
    connection.execute('DELETE FROM routine_sessions WHERE routine_id=?', (routine['id'],))
    connection.execute('DELETE FROM schedule_routines WHERE id=?', (routine['id'],))
    for day, shift in {(row['date'], shift_label(row['start_time']).lower()) for row in future}:
        connection.execute(
            "DELETE FROM doctor_day_limits WHERE doctor_id=? AND date=? AND shift=? AND NOT EXISTS "
            "(SELECT 1 FROM schedules WHERE doctor_id=? AND date=? AND CASE WHEN start_time<'12:00' THEN 'morning' ELSE 'evening' END=?)",
            (routine['doctor_id'], day, shift, routine['doctor_id'], day, shift)
        )
    return removed, preserved


def create_shift_routines(connection, doctor_id, weekdays, start_date, end_date, shifts, maximum, location, today):
    """Validate both shifts before publishing them in the caller's transaction."""
    if not weekdays or any(day not in range(7) for day in weekdays):
        raise ValueError('Choose at least one valid weekday.')
    if not shifts:
        raise ValueError('Select a morning session, an evening session, or both.')
    if not all(re.fullmatch(r'[0-9]{4}-[0-9]{2}-[0-9]{2}', value) for value in (start_date, end_date) if value):
        raise ValueError('Choose valid start and end dates using the calendar.')
    first = date.fromisoformat(start_date)
    last = date.fromisoformat(end_date) if end_date else None
    if first < today or (last and last < first):
        raise ValueError('Choose today or a future start date, with an end date on or after it.')
    if last and not any((first+timedelta(days=n)).weekday() in weekdays for n in range(min(7, (last-first).days+1))):
        raise ValueError('The date range must include one of your selected weekdays.')
    plans = []
    for name, start, end in shifts:
        if not all(re.fullmatch(r'[0-9]{2}:[0-9]{2}', value) for value in (start, end)):
            raise ValueError(f'Choose valid start and end times for the {name} session.')
        limit = maximum[name] if isinstance(maximum, dict) else maximum
        if not isinstance(limit, int) or not 1 <= limit <= 200:
            raise ValueError(f'Choose a patient limit between 1 and 200 for the {name} session.')
        interval, capacity = plan_session(start, end, limit)
        if (name == 'morning' and start >= '12:00') or (name == 'evening' and start < '12:00'):
            raise ValueError('Morning sessions must start before noon; evening sessions must start at noon or later.')
        if any(start < previous_end and end > previous_start for _, previous_start, previous_end, _, _, _ in plans):
            raise ValueError('Morning and evening hours cannot overlap.')
        others = connection.execute('SELECT * FROM schedule_routines WHERE doctor_id=? AND active=1 AND start_time<? AND end_time>?',
                                    (doctor_id, end, start)).fetchall()
        for other in others:
            overlap_start = max(start_date, other['start_date'])
            overlap_end = min(end_date or '9999-12-31', other['end_date'] or '9999-12-31')
            common = set(weekdays).intersection(json.loads(other['weekdays']))
            if common and overlap_start <= overlap_end:
                overlap_first = date.fromisoformat(overlap_start)
                span = min(7, (date.fromisoformat(overlap_end)-overlap_first).days+1)
                if any((overlap_first+timedelta(days=n)).weekday() in common for n in range(span)):
                    raise ValueError(f'The {name} session overlaps an active weekly routine for this doctor. Uncheck that session or edit the existing routine.')
        plans.append((name, start, end, interval, capacity, limit))
    routine_ids = []
    for name, start, end, interval, capacity, limit in plans:
        cursor = connection.execute('INSERT INTO schedule_routines(doctor_id,weekdays,start_date,end_date,start_time,end_time,interval,capacity,max_patients,location) VALUES (?,?,?,?,?,?,?,?,?,?)',
                                    (doctor_id, json.dumps(sorted(set(weekdays))), start_date, end_date or None, start, end, interval, capacity, limit, location))
        routine_ids.append(cursor.lastrowid)
    created, skipped = publish_routines(connection, today, doctor_id)
    return routine_ids, created, skipped


def publish_routines(connection, today, doctor_id=None):
    """Run inside the caller's write transaction; preserve existing dates and limits."""
    horizon = (today + timedelta(days=BOOKING_DAYS - 1)).isoformat()
    sql = 'SELECT * FROM schedule_routines WHERE active=1 AND (generated_until IS NULL OR generated_until<?)'
    params = [horizon]
    if doctor_id is not None:
        sql += ' AND doctor_id=?'
        params.append(doctor_id)
    created = skipped = 0
    for routine in connection.execute(sql, params).fetchall():
        first = max(today, date.fromisoformat(routine['start_date']))
        if routine['generated_until']:
            first = max(first, date.fromisoformat(routine['generated_until']) + timedelta(days=1))
        last = date.fromisoformat(horizon)
        if routine['end_date']:
            last = min(last, date.fromisoformat(routine['end_date']))
        weekdays = json.loads(routine['weekdays'])
        day = first
        while day <= last:
            day_text = day.isoformat()
            if day.weekday() in weekdays:
                overlaps = connection.execute(
                    'SELECT s.id,r.active routine_active,rs.paused_by_routine, '
                    '(SELECT COUNT(*) FROM appointments WHERE schedule_id=s.id) receipts '
                    'FROM schedules s LEFT JOIN routine_sessions rs ON rs.schedule_id=s.id '
                    'LEFT JOIN schedule_routines r ON r.id=rs.routine_id '
                    'WHERE s.doctor_id=? AND s.date=? AND s.start_time<? AND s.end_time>?',
                    (routine['doctor_id'], day_text, routine['end_time'], routine['start_time'])
                ).fetchall()
                # A new routine may replace empty dates paused with an old routine.
                # Receipts, one-time sessions, and individually paused dates are preserved.
                replaceable = all(row['routine_active'] == 0 and row['paused_by_routine'] and not row['receipts'] for row in overlaps)
                if overlaps and not replaceable:
                    skipped += 1
                else:
                    for row in overlaps:
                        connection.execute('DELETE FROM routine_sessions WHERE schedule_id=?', (row['id'],))
                        connection.execute('DELETE FROM schedules WHERE id=?', (row['id'],))
                    cursor = connection.execute(
                        'INSERT INTO schedules(doctor_id,date,start_time,end_time,interval,capacity,location) VALUES (?,?,?,?,?,?,?)',
                        (routine['doctor_id'], day_text, routine['start_time'], routine['end_time'],
                         routine['interval'], routine['capacity'], routine['location'])
                    )
                    connection.execute('INSERT INTO routine_sessions(routine_id,date,schedule_id) VALUES (?,?,?)',
                                       (routine['id'], day_text, cursor.lastrowid))
                    connection.execute('INSERT INTO doctor_day_limits(doctor_id,date,shift,max_patients) VALUES (?,?,?,?) ON CONFLICT DO NOTHING',
                                       (routine['doctor_id'], day_text, shift_label(routine['start_time']).lower(), routine['max_patients']))
                    created += 1
            day += timedelta(days=1)
        # Mark even skipped dates as processed so an individual day's changes stay put.
        connection.execute('UPDATE schedule_routines SET generated_until=? WHERE id=?', (horizon, routine['id']))
    return created, skipped


def ensure_routines(connection, today, doctor_id=None):
    """Refresh availability when needed, serializing expansion across server threads."""
    horizon = (today + timedelta(days=BOOKING_DAYS - 1)).isoformat()
    sql = 'SELECT 1 FROM schedule_routines WHERE active=1 AND (generated_until IS NULL OR generated_until<?)'
    params = [horizon]
    if doctor_id is not None:
        sql += ' AND doctor_id=?'
        params.append(doctor_id)
    if not connection.execute(sql, params).fetchone():
        return
    connection.execute('BEGIN IMMEDIATE')
    try:
        publish_routines(connection, today, doctor_id)
        connection.commit()
    except Exception:
        connection.rollback()
        raise
