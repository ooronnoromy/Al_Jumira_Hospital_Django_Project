"""Public monthly calendar with availability from the current booking data."""
import calendar
import re
from datetime import date, datetime, timedelta
from .date_format import format_date


def month_start(value):
    return value.replace(day=1)


def move_month(value, offset):
    index = value.year * 12 + value.month - 1 + offset
    year, month = divmod(index, 12)
    return date(year, month + 1, 1)


def build_calendar(sessions, current_time, requested_date='', requested_month=''):
    today = current_time.date()
    by_date = {}
    for session, slots in sessions:
        by_date.setdefault(session['date'], []).append((session, slots))
    availability = {}
    for day, visits in by_date.items():
        active = [(session, slots) for session, slots in visits if session['active']]
        places = 0
        for morning in (True, False):
            shift_visits = [(s, slots) for s, slots in active if (s['start_time'] < '12:00') == morning]
            shift_places = sum(len(slots) for s, slots in shift_visits)
            if shift_visits and shift_visits[0][0]['daily_limit'] is not None:
                first = shift_visits[0][0]
                shift_places = min(shift_places, max(0, first['daily_limit'] - first['daily_booked']))
            places += shift_places
        if places:
            status, message = 'available', f'{places} patient place{"s" if places != 1 else ""} available. Choose a session below to book.'
        elif not active:
            status, message = 'unavailable', 'The doctor is unavailable on this date. Please choose another date.'
        elif all(datetime.fromisoformat(day+'T'+session['end_time']) <= current_time for session, slots in active):
            status, message = 'closed', 'Appointments for this date have ended. Please choose another date.'
        else:
            status, message = 'full', 'This date is fully booked or its daily patient limit has been reached. Please choose another date.'
        availability[day] = {'status': status, 'places': places, 'message': message}
    available_dates = sorted(day for day, info in availability.items() if info['status'] == 'available')
    default_date = available_dates[0] if available_dates else (min(by_date) if by_date else '')
    selected_date = default_date
    selection_error = ''
    if requested_date and requested_date != 'all':
        try:
            if not re.fullmatch(r'[0-9]{4}-[0-9]{2}-[0-9]{2}', requested_date):
                raise ValueError('Invalid date')
            picked = date.fromisoformat(requested_date)
            selected_date = picked.isoformat()
            if picked < today:
                selection_error = 'Past dates cannot be booked. Please select today or a future date.'
        except ValueError:
            selected_date = ''
            selection_error = 'Please choose a valid date from the calendar.'
    first_month = month_start(today)
    last_day = max([today+timedelta(days=59), *[date.fromisoformat(day) for day in by_date]])
    last_month = month_start(last_day)
    shown_month = month_start(date.fromisoformat(selected_date)) if selected_date and not selection_error else first_month
    if requested_month:
        try:
            if not re.fullmatch(r'[0-9]{4}-[0-9]{2}', requested_month):
                raise ValueError('Invalid month')
            shown_month = date.fromisoformat(requested_month+'-01')
        except ValueError:
            shown_month = first_month
    shown_month = max(first_month, min(last_month, shown_month))
    if selected_date and not selection_error and month_start(date.fromisoformat(selected_date)) > last_month:
        selected_date = ''
        selection_error = 'No appointments have been published that far ahead. Please choose a date within the calendar.'
    if requested_month and not requested_date:
        matching = [day for day in available_dates if day[:7] == shown_month.strftime('%Y-%m')]
        selected_date = matching[0] if matching else ''
    first_cell = shown_month-timedelta(days=shown_month.weekday())
    weeks = []
    for week in range(6):
        cells = []
        for weekday in range(7):
            day = first_cell+timedelta(days=week*7+weekday)
            info = availability.get(day.isoformat(), {'status': 'unscheduled', 'places': 0,
                                                       'message': 'No appointments are scheduled for this date. Please choose another date.'})
            status = 'past' if day < today else info['status']
            label = format_date(day)+': '+({'past': 'past date', 'available': f'{info["places"]} places available',
                                           'full': 'fully booked', 'unavailable': 'doctor unavailable',
                                           'closed': 'appointments ended', 'unscheduled': 'no appointments scheduled'}[status])
            cells.append({'date': day.isoformat(), 'number': day.day, 'in_month': day.month == shown_month.month,
                          'past': day < today, 'today': day == today, 'selected': day.isoformat() == selected_date,
                          'status': status, 'places': info['places'], 'label': label})
        weeks.append(cells)
    selection = availability.get(selected_date, {'status': 'unscheduled', 'places': 0,
                                                'message': 'No appointments are scheduled for this date. Please choose another date.'})
    if selection_error:
        selection = {'status': 'invalid', 'places': 0, 'message': selection_error}
    elif not selected_date:
        selection = {'status': 'pending', 'places': 0, 'message': 'Select your preferred date on the calendar to check appointment availability.'}
    return {'weeks': weeks, 'month': shown_month.strftime('%Y-%m'), 'month_label': shown_month.strftime('%B %Y'),
            'previous_month': move_month(shown_month, -1).strftime('%Y-%m') if shown_month > first_month else None,
            'next_month': move_month(shown_month, 1).strftime('%Y-%m') if shown_month < last_month else None,
            'selected_date': selected_date, 'selected_label': format_date(selected_date),
            'selection': selection, 'weekdays': tuple(calendar.day_abbr)}
