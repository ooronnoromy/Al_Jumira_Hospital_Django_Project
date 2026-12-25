"""HR & Payroll stage 2: shifts, weekly roster, holidays, attendance and leave.

What happened on a day is worked out by DayBook, never read from one table: a marked day wins, then
approved leave, then a holiday or roster day off. So approving or cancelling leave needs no attendance edits.
Forms send back what they showed (was-<id>); only rows the person changed are saved, so two people with
the same sheet open do not undo each other.
"""
import csv
import re
from calendar import monthrange
from datetime import date, datetime, time, timedelta
from decimal import Decimal

from django import forms
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Q, Sum
from django.utils import timezone

from .compat import get_current_request, redirect, url_for
from .hr_payroll import PAGE_SIZE, WORKING, _actor, _guest, _log, _render, employees, locked_months, search_filter

ONE_DAY = timedelta(days=1)
MAX_IMPORT = 2 * 1024 * 1024


def _day(text, default):
    try:
        value = date.fromisoformat(text or '')
        return value if 2000 <= value.year <= 2100 else default
    except ValueError:
        return default


def _month(text, today):
    return _day(f'{text}-01', today.replace(day=1))


def _number(text):
    return int(text) if text and text.isdecimal() and len(text) < 10 else None


def span(first, last):
    return [first + timedelta(days=n) for n in range((last - first).days + 1)]


def hours(minutes):
    return f'{minutes // 60}h {minutes % 60:02d}m'


def _people(request, day=None):
    """Working staff for a sheet, filtered by the toolbar."""
    people = employees().filter(status__in=WORKING)
    if day:
        people = people.filter(joining_date__lte=day)
    query, department = request.GET.get('q', '').strip()[:100], request.GET.get('department', '').strip()[:120]
    if query:
        people = people.filter(search_filter(query))
    if department:
        people = people.filter(department=department)
    names = employees().filter(status__in=WORKING).order_by('department').values_list('department', flat=True).distinct()
    return people, {'query': query, 'department': department, 'departments': names}


def _lock(ids):
    """Everyone who writes attendance, roster or leave takes these locks first, in the same order."""
    from .models import Employee
    return {person.pk: person for person in Employee.objects.select_for_update().defer('photo_data').filter(pk__in=ids).order_by('pk')}


# --- What happened on a day -----------------------------------------------------------------

class DayBook:
    def __init__(self, ids, first, last):
        from .models import AttendanceDay, Holiday, LeaveRequest, RosterDay
        self.rows = {(r.employee_id, r.day): r for r in
                     AttendanceDay.objects.filter(employee_id__in=ids, day__range=(first, last)).select_related('shift')}
        self.roster = {(r.employee_id, r.day): r for r in
                       RosterDay.objects.filter(employee_id__in=ids, day__range=(first, last)).select_related('shift')}
        self.holidays = dict(Holiday.objects.filter(cancelled_at__isnull=True, day__range=(first, last)).values_list('day', 'name'))
        self.leave = {}
        for request in LeaveRequest.objects.filter(employee_id__in=ids, status='approved', starts_on__lte=last,
                                                   ends_on__gte=first).select_related('leave_type'):
            for day in span(max(first, request.starts_on), min(last, request.ends_on)):
                self.leave[request.employee_id, day] = request

    def shift(self, pk, day):
        plan = self.roster.get((pk, day))
        return plan.shift if plan else None

    def free(self, pk, day):
        """The reason this person does not work that day, or ''. A roster shift beats a holiday."""
        plan = self.roster.get((pk, day))
        if plan and plan.day_off:
            return 'Day off'
        if day in self.holidays and not (plan and plan.shift_id):
            return self.holidays[day]
        return ''

    def status(self, pk, day):
        """(code, label); code is present, half_day, off, leave, absent, holiday or '' when nothing is known."""
        row, leave, free = self.rows.get((pk, day)), self.leave.get((pk, day)), self.free(pk, day)
        marked = row.status if row else ''
        if marked in ('present', 'half_day', 'off'):
            return marked, row.get_status_display()
        if leave and not leave.half_day and not free:
            return 'leave', f'Leave: {leave.leave_type.name}'
        if marked:
            return marked, row.get_status_display()
        if free:
            return ('off' if free == 'Day off' else 'holiday'), free
        return '', f'Half-day leave: {leave.leave_type.name}' if leave else 'Not marked'


def measure(shift, status, check_in, check_out):
    """(late minutes, overtime minutes) against the shift, also when it ends after midnight."""
    if not shift or status != 'present':
        return 0, 0
    late = overtime = 0
    if check_in:
        after = (check_in.hour * 60 + check_in.minute - shift.start_minute + 720) % 1440 - 720
        late = after if after > shift.late_after else 0
    if check_out:
        after = (check_out.hour * 60 + check_out.minute - shift.start_minute) % 1440 - shift.length
        overtime = after if after > 0 and after >= shift.overtime_after else 0
    return late, overtime


def attendance_overview(people, today):
    """Figures for the HR Dashboard."""
    from .models import AttendanceDay, LeaveRequest
    ids, first = [person.pk for person in people], today - timedelta(days=13)
    book, counts, days = DayBook(ids, first, today), {}, []
    for day in span(first, today):
        codes = [book.status(person.pk, day)[0] for person in people if person.joining_date <= day]
        came = codes.count('present') + codes.count('half_day')
        marked = came + codes.count('absent')
        days.append({'label': f'{day:%d}', 'title': f'{day:%d %b %Y}', 'text': f'{came} of {marked}' if marked else 'Not marked',
                     'pct': round(came * 100 / marked, 1) if marked else 0})
        counts = {'at_work': came, 'absent': codes.count('absent'), 'leave': codes.count('leave'), 'unmarked': codes.count('')}
    teams = list(AttendanceDay.objects.filter(employee_id__in=ids, day__range=(today.replace(day=1), today), overtime_minutes__gt=0)
                 .values('employee__department').annotate(total=Sum('overtime_minutes')).order_by('-total'))
    return {**counts, 'days': days, 'any': any(row['text'] != 'Not marked' for row in days),
            'waiting': LeaveRequest.objects.filter(status='pending').count(),
            'overtime': [{'name': row['employee__department'], 'text': hours(row['total']),
                          'pct': round(row['total'] * 100 / teams[0]['total'], 1)} for row in teams]}


# --- Daily attendance -----------------------------------------------------------------------

def _clock(text):
    return time.fromisoformat(text) if text else None


def signature(status, shift, check_in, check_out, note):
    return '|'.join([status, str(shift or ''), f'{check_in:%H:%M}' if check_in else '', f'{check_out:%H:%M}' if check_out else '', note])


@transaction.atomic
def hr_attendance():
    from .models import AttendanceDay, WorkShift
    if (guest := _guest()):
        return guest
    request, today = get_current_request(), timezone.localdate()
    day = min(_day(request.GET.get('day'), today), today)
    people, filters = _people(request, day)
    page = Paginator(people, PAGE_SIZE).get_page(request.GET.get('page'))
    here = {'day': day.isoformat(), 'q': filters['query'], 'department': filters['department'], 'page': page.number}
    if request.method == 'POST':
        shifts, found = {shift.pk: shift for shift in WorkShift.objects.all()}, {}
        people = _lock([person.pk for person in page])
        try:
            for pk in people:
                if f'was-{pk}' not in request.POST:
                    continue
                read = lambda name: request.POST.get(f'{name}-{pk}', '').strip()
                values = (read('status'), _number(read('shift')), _clock(read('in')), _clock(read('out')), read('note')[:200])
                if signature(*values) != request.POST[f'was-{pk}']:
                    found[pk] = values
            if any(v[0] not in ('', *dict(AttendanceDay.STATUSES)) or (v[1] and v[1] not in shifts) for v in found.values()):
                raise ValueError
        except ValueError:
            return redirect(url_for('hr_attendance', **here, problem='Nothing was saved: a time or status is not valid.'))
        if locked_months(found, day, day):
            return redirect(url_for('hr_attendance', **here, problem=f'Nothing was saved: the payroll of {day:%B %Y} is approved, so its attendance is locked.'))
        rows = {row.employee_id: row for row in AttendanceDay.objects.filter(employee_id__in=found, day=day)}
        for pk, (status, shift, check_in, check_out, note) in found.items():
            status = status or ('present' if check_in or check_out else '')
            if status in ('absent', 'off'):
                check_in = check_out = None
            row = rows.get(pk) or AttendanceDay(employee_id=pk, day=day)
            row.status, row.shift, row.check_in, row.check_out, row.note = status, shifts.get(shift), check_in, check_out, note
            row.late_minutes, row.overtime_minutes = measure(row.shift, status, check_in, check_out)
            row.imported, row.saved_by, row.saved_at = False, _actor(), timezone.now()
            row.save()
        if found:
            _log(f'Attendance saved for {day}: ' + ', '.join(people[pk].employee_code for pk in found))
        return redirect(url_for('hr_attendance', **here, saved=f'Attendance saved for {len(found)} staff.' if found else 'Nothing was changed.'))

    ids = list(people.values_list('pk', flat=True))
    book, lines, locked = DayBook(ids, day, day), [], {pk for pk, _ in locked_months([person.pk for person in page], day, day)}
    codes = [book.status(pk, day)[0] for pk in ids]
    for person in page:
        row, shift = book.rows.get((person.pk, day)), book.shift(person.pk, day)
        shift = row.shift if row and row.status else shift
        values = (row.status if row else '', shift.pk if shift else None, row.check_in if row else None,
                  row.check_out if row else None, row.note if row else '')
        blank = 'Not marked'
        if book.free(person.pk, day):
            blank = book.free(person.pk, day)
        elif (person.pk, day) in book.leave:
            blank = ('Half-day leave: ' if book.leave[person.pk, day].half_day else 'Leave: ') + book.leave[person.pk, day].leave_type.name
        lines.append({'person': person, 'row': row, 'values': values, 'was': signature(*values), 'blank': blank,
                      'locked': person.pk in locked})
    return _render('hr_attendance.html', page=page, lines=lines, day=day, today=today, before=day - ONE_DAY, after=day + ONE_DAY,
                   holiday=book.holidays.get(day), statuses=AttendanceDay.STATUSES, here=here, hours=hours,
                   shifts=[s for s in WorkShift.objects.all() if s.is_active or any(line['values'][1] == s.pk for line in lines)],
                   late=sum(bool(row.late_minutes) for row in book.rows.values()),
                   counts={code: codes.count(code) for code in ('present', 'half_day', 'absent', 'leave', '')}, **filters)


# --- Monthly sheet --------------------------------------------------------------------------

LETTERS = {'present': 'P', 'late': 'L', 'half_day': '½', 'absent': 'A', 'leave': 'V', 'off': 'O', 'holiday': 'H', '': '·'}


def hr_attendance_month():
    from .models import AttendanceDay
    if (guest := _guest()):
        return guest
    request, today = get_current_request(), timezone.localdate()
    first = min(_month(request.GET.get('month'), today), today.replace(day=1))
    last = first.replace(day=monthrange(first.year, first.month)[1])
    people, filters = _people(request, last)
    # People who left are still on the sheet of a month they worked in.
    worked = AttendanceDay.objects.filter(day__range=(first, last)).exclude(status='').values('employee')
    gone = employees().filter(pk__in=worked).exclude(status__in=WORKING)
    if filters['query']:
        gone = gone.filter(search_filter(filters['query']))
    if filters['department']:
        gone = gone.filter(department=filters['department'])
    page = Paginator((people | gone).distinct(), PAGE_SIZE).get_page(request.GET.get('page'))
    days, lines = span(first, last), []
    book = DayBook([person.pk for person in page], first, last)
    for person in page:
        cells, total, late, overtime = [], dict.fromkeys(LETTERS, 0), 0, 0
        for day in days:
            code, label = book.status(person.pk, day)
            if day < person.joining_date or (day > today and not code):
                cells.append(('none', '', ''))
                continue
            row = book.rows.get((person.pk, day))
            total[code] += 1
            if code == 'present' and row.late_minutes:
                total['late'] += 1
                late += row.late_minutes
                code, label = 'late', f'Late {hours(row.late_minutes)}'
            if row:
                overtime += row.overtime_minutes
            cells.append((code or 'unmarked', LETTERS[code], f'{day:%d %b}: {label}'))
        lines.append({'person': person, 'cells': cells, 'total': total, 'late': hours(late), 'overtime': hours(overtime)})
    return _render('hr_attendance_month.html', page=page, lines=lines, days=days, first=first, today=today, letters=LETTERS,
                   before=first - ONE_DAY, after=last + ONE_DAY, **filters)


# --- Fingerprint machine file ---------------------------------------------------------------

PUNCH = re.compile(r'(\d{4}[-/.]\d{1,2}[-/.]\d{1,2}|\d{1,2}[-/.]\d{1,2}[-/.]\d{4})[\sT]+(\d{1,2}):(\d{2})(?::\d{2})?(?:\s*([AaPp])\.?[Mm])?')
ID_HEADERS = {'acno', 'enno', 'employeeid', 'employeeno', 'employeecode', 'empid', 'empno', 'userid', 'userno', 'id', 'pin', 'personid'}


def read_punches(text):
    """([(employee number, datetime)], lines not understood). Dates like 05/12/2026 are day first."""
    found, skipped, column = [], 0, 0
    for index, line in enumerate(line for line in text.splitlines() if line.strip()):
        mark = '\t' if '\t' in line else ';' if ';' in line else ','
        cells = [cell.strip() for cell in next(csv.reader([line], delimiter=mark))]
        match = PUNCH.search(' '.join(cells))
        if not match:
            names = [re.sub('[^a-z]', '', cell.lower()) for cell in cells]
            if index < 10 and any(name in ID_HEADERS for name in names):
                column = next(i for i, name in enumerate(names) if name in ID_HEADERS)
            else:
                skipped += 1
            continue
        number = _number(cells[column].upper().removeprefix('EMP-') if column < len(cells) else '')
        parts = [int(part) for part in re.split('[-/.]', match[1])]
        year, month, day = parts if len(match[1].split(match[1][4])[0]) == 4 and parts[0] > 999 else parts[::-1]
        hour = int(match[2])
        if match[4]:
            hour = hour % 12 + (12 if match[4] in 'Pp' else 0)
        try:
            moment = datetime(year, month, day, hour, int(match[3]))
        except ValueError:
            number = None
        if number is None:
            skipped += 1
        else:
            found.append((number, moment))
    return found, skipped


def plan_import(text, today):
    """What a machine file would save: one line per person and day, first punch in, last punch out."""
    punches, skipped = read_punches(text)
    lines, unknown = plan_punches(punches, today)
    return lines, skipped, unknown


def plan_punches(punches, today):
    """(lines to save, unknown numbers) for (number, local time) punches from a file or a connected device."""
    punches = [(number, moment) for number, moment in punches if date(2000, 1, 1) < moment.date() <= today]
    if not punches:
        return [], []
    people = {person.pk: person for person in employees().filter(pk__in={number for number, _ in punches})}
    unknown = sorted({number for number, _ in punches} - set(people))
    first, last = min(m for _, m in punches).date() - ONE_DAY, max(m for _, m in punches).date()
    book, groups, locked = DayBook(people, first, last), {}, locked_months(people, first, last)
    for number, moment in sorted(punches):
        if number not in people:
            continue
        day = moment.date()
        night = book.shift(number, day - ONE_DAY)
        # The morning after a night shift belongs to the day the shift started, up to 4 hours past its end.
        if night and night.overnight and moment.hour * 60 + moment.minute <= night.start_minute + night.length - 1440 + 240:
            day -= ONE_DAY
        if day >= people[number].joining_date:
            groups.setdefault((day, number), []).append(moment)
    lines = []
    for (day, number), moments in sorted(groups.items()):
        out = moments[-1] if moments[-1] - moments[0] >= timedelta(minutes=10) else None
        row, shift = book.rows.get((number, day)), book.shift(number, day)
        late, overtime = measure(shift, 'present', moments[0].time(), out and out.time())
        lines.append({'person': people[number], 'day': day, 'in': moments[0].time(), 'out': out and out.time(), 'shift': shift,
                      'late': late, 'overtime': overtime, 'moments': moments, 'row': row, 'locked': (number, day.replace(day=1)) in locked,
                      'keep': (number, day.replace(day=1)) in locked or bool(row and row.status and not row.imported)})
    return lines, unknown


def save_lines(lines, actor):
    """Save the lines that may change and are different from what is there."""
    from .models import AttendanceDay
    for line in lines:
        row = line['row'] or AttendanceDay(employee=line['person'], day=line['day'])
        values = {'status': 'present', 'shift': line['shift'], 'check_in': line['in'], 'check_out': line['out'],
                  'late_minutes': line['late'], 'overtime_minutes': line['overtime'], 'imported': True}
        if line['keep'] or (line['row'] and all(getattr(row, name) == value for name, value in values.items())):
            continue
        for name, value in values.items():
            setattr(row, name, value)
        row.saved_by, row.saved_at = actor, timezone.now()
        row.save()


@transaction.atomic
def hr_attendance_import():
    if (guest := _guest()):
        return guest
    request, today = get_current_request(), timezone.localdate()
    if request.method != 'POST':
        return _render('hr_attendance_import.html', lines=None)
    text, upload = request.POST.get('text', ''), request.FILES.get('file')
    if upload:
        if upload.size > MAX_IMPORT:
            return redirect(url_for('hr_attendance_import', problem='Use a file smaller than 2 MB, for example one month at a time.'))
        data = upload.read()
        text = data.decode('utf-16' if data[:2] in (b'\xff\xfe', b'\xfe\xff') else 'utf-8-sig', 'replace').replace('\0', '')
    if request.POST.get('confirm'):
        _lock({number for number, _ in read_punches(text)[0]})
    lines, skipped, unknown = plan_import(text, today)
    if not lines:
        return redirect(url_for('hr_attendance_import', problem='No attendance of your staff was found in this file. Check the file type and the ID numbers.'))
    ready = [line for line in lines if not line['keep']]
    if not request.POST.get('confirm'):
        return _render('hr_attendance_import.html', lines=lines[:200], total=len(lines), ready=len(ready), text=text, skipped=skipped,
                       unknown=unknown, hours=hours)
    save_lines(ready, _actor())
    if ready:
        _log(f'Attendance imported from a machine file: {len(ready)} records, {ready[0]["day"]} to {ready[-1]["day"]}')
    return redirect(url_for('hr_attendance', day=lines[-1]['day'].isoformat(), saved=f'{len(ready)} attendance records imported.'))


# --- Weekly roster --------------------------------------------------------------------------

@transaction.atomic
def hr_roster():
    from .models import RosterDay, WorkShift
    if (guest := _guest()):
        return guest
    request, today = get_current_request(), timezone.localdate()
    day = _day(request.GET.get('week'), today)
    first = day - timedelta(days=(day.weekday() + 2) % 7)  # the week starts on Saturday
    days = span(first, first + timedelta(days=6))
    people, filters = _people(request, days[-1])
    page = Paginator(people, PAGE_SIZE).get_page(request.GET.get('page'))
    here = {'week': first.isoformat(), 'q': filters['query'], 'department': filters['department'], 'page': page.number}
    ids = [person.pk for person in page]

    def shown(book, pk, day):
        plan = book.roster.get((pk, day))
        return 'off' if plan and plan.day_off else str(plan.shift_id or '') if plan else ''

    if request.method == 'POST':
        locked, changes = _lock(ids), {}
        active = {str(shift.pk) for shift in WorkShift.objects.filter(is_active=True)}
        book = DayBook(ids, first - timedelta(days=7), days[-1])
        copying = request.POST.get('action') == 'copy'
        for pk, person in locked.items():
            was = request.POST.get(f'was-{pk}', '').split(',')
            for index, day in enumerate(days):
                now = shown(book, pk, day)
                if copying:
                    value = now or shown(book, pk, day - timedelta(days=7))
                else:
                    value = request.POST.get(f'day-{pk}-{index}', now)
                    if index < len(was) and value == was[index]:
                        continue
                if value != now and day >= person.joining_date and (value in ('', 'off') or value in active):
                    changes[pk, day] = value
        locked = locked_months(ids, first, days[-1])
        if any((pk, day.replace(day=1)) in locked for pk, day in changes):
            return redirect(url_for('hr_roster', **here, problem='Nothing was saved: some of these days belong to an approved payroll, so they are locked.'))
        for (pk, day), value in changes.items():
            row = book.roster.get((pk, day)) or RosterDay(employee_id=pk, day=day)
            row.day_off, row.shift_id = value == 'off', int(value) if value.isdecimal() else None
            row.saved_by, row.saved_at = _actor(), timezone.now()
            row.save()
        if changes:
            _log(f'Roster saved for the week of {first}: {len({pk for pk, _ in changes})} staff, {len(changes)} days')
        return redirect(url_for('hr_roster', **here, saved=f'{len(changes)} days saved.' if changes else 'Nothing was changed.'))

    book = DayBook(ids, first, days[-1])
    lines = [{'person': person, 'cells': [(shown(book, person.pk, day), book.leave.get((person.pk, day)), day < person.joining_date) for day in days]}
             for person in page]
    used = {value for line in lines for value, _, _ in line['cells']}
    return _render('hr_roster.html', page=page, lines=lines, days=days, today=today, here=here, holidays=book.holidays,
                   before=first - timedelta(days=7), after=first + timedelta(days=7),
                   shifts=[shift for shift in WorkShift.objects.all() if shift.is_active or str(shift.pk) in used], **filters)


# --- Leave ----------------------------------------------------------------------------------

def balances(ids, year):
    """{employee: {leave type: (allowed, used, left)}}. Unused days move on only from years kept here."""
    from .models import LeaveRequest, LeaveType
    used = {}
    for row in LeaveRequest.objects.filter(employee_id__in=ids, status='approved', starts_on__year__lte=year):
        key = row.employee_id, row.leave_type_id, row.starts_on.year
        used[key] = used.get(key, 0) + row.days - row.unpaid_days
    found = {pk: {} for pk in ids}
    for kind in LeaveType.objects.all():
        start = min(timezone.localtime(kind.created_at).year, year)
        for pk in ids:
            carry = Decimal(0)
            for current in range(start, year + 1):
                allowed = kind.days_per_year + carry
                spent = used.get((pk, kind.pk, current), Decimal(0))
                carry = min(kind.carry_days, max(allowed - spent, Decimal(0)))
            found[pk][kind.pk] = (allowed, spent, allowed - spent)
    return found


def unpaid_part(row, left):
    return row.days if not row.leave_type.is_paid else max(row.days - max(left, Decimal(0)), Decimal(0))


class LeaveForm(forms.ModelForm):
    class Meta:
        from .models import LeaveRequest as model
        fields = ['employee', 'leave_type', 'starts_on', 'ends_on', 'half_day', 'reason']

    def __init__(self, *args, **kwargs):
        from .models import LeaveType
        super().__init__(*args, **kwargs)
        self.fields['employee'].queryset = employees().filter(status__in=WORKING)
        self.fields['employee'].label_from_instance = lambda person: f'{person.full_name} ({person.employee_code})'
        self.fields['leave_type'].queryset = LeaveType.objects.filter(is_active=True)
        self.fields['leave_type'].label_from_instance = lambda kind: kind.name

    def clean(self):
        data = super().clean()
        person, first, last = data.get('employee'), data.get('starts_on'), data.get('ends_on')
        if not (person and first and last):
            return data
        if last < first:
            self.add_error('ends_on', 'The last day is before the first day.')
        elif first.year != last.year:
            self.add_error('ends_on', 'Leave over New Year needs two requests, one for each year.')
        elif data.get('half_day') and first != last:
            self.add_error('ends_on', 'A half day needs the same first and last day.')
        elif first < person.joining_date:
            self.add_error('starts_on', f'This is before the joining date, {person.joining_date:%d %b %Y}.')
        elif self._meta.model.objects.filter(employee=person, status__in=('pending', 'approved'), starts_on__lte=last, ends_on__gte=first).exists():
            self.add_error('starts_on', 'There is already leave on these days.')
        else:
            book = DayBook([person.pk], first, last)
            working = sum(not book.free(person.pk, day) for day in span(first, last))
            if not working:
                self.add_error('starts_on', 'These days are already holidays or days off.')
            self.instance.days = Decimal('0.5') if data.get('half_day') else working
        return data


def _decide_leave(request, back):
    from .models import LeaveRequest
    action, note = request.POST['action'], request.POST.get('reason', '').strip()[:300]
    rows = LeaveRequest.objects.select_related('leave_type', 'employee').defer('employee__photo_data')
    row = rows.filter(pk=_number(request.POST.get('leave'))).first()
    if row:
        _lock([row.employee_id])
        row = rows.get(pk=row.pk)
    allowed = {'approve': ('pending',), 'reject': ('pending',), 'cancel': ('pending', 'approved')}.get(action, ())
    if row is None or row.status not in allowed:
        return back(problem='Someone has already decided this request.')
    if action != 'approve' and not note:
        return back(problem='Write a reason.')
    if (action == 'approve' or row.status == 'approved') and locked_months([row.employee_id], row.starts_on, row.ends_on):
        return back(problem='Not changed: some of these days belong to an approved payroll. Correct it on the next payslip instead.')
    if action == 'approve':
        row.unpaid_days = unpaid_part(row, balances([row.employee_id], row.starts_on.year)[row.employee_id][row.leave_type_id][2])
    row.status = {'approve': 'approved', 'reject': 'rejected', 'cancel': 'cancelled'}[action]
    row.decided_by, row.decided_at, row.decision_note = _actor(), timezone.now(), note
    row.save()
    _log(f'Leave {row.status} for {row.employee.employee_code}: {row.leave_type.name}, {row.starts_on} to {row.ends_on}' + (f'. {note}' if note else ''))
    return back(saved=f'Leave {row.status}.')


@transaction.atomic
def hr_leave():
    from .models import LeaveRequest, LeaveType
    if (guest := _guest()):
        return guest
    request, today = get_current_request(), timezone.localdate()
    view = request.GET.get('view') if request.GET.get('view') in ('balance', 'calendar') else 'requests'
    status, people, filters = request.GET.get('status', ''), *_people(request)
    form, code = LeaveForm(), 200

    def back(**query):
        return redirect(url_for('hr_leave', status=status, q=filters['query'], **query))

    if request.method == 'POST' and request.POST.get('action') in ('approve', 'reject', 'cancel'):
        return _decide_leave(request, back)
    if request.method == 'POST':
        _lock([_number(request.POST.get('employee')) or 0])
        form = LeaveForm(request.POST)
        if form.is_valid():
            row = form.save(commit=False)
            row.requested_by = _actor()
            row.save()
            _log(f'Leave requested for {row.employee.employee_code}: {row.leave_type.name}, {row.starts_on} to {row.ends_on}')
            return redirect(url_for('hr_leave', status='pending', saved='Leave request saved. It waits for a decision.'))
        code, view = 400, 'requests'

    context = {'view': view, 'form': form, 'kinds': list(LeaveType.objects.filter(is_active=True)), 'status': status, 'today': today,
               'statuses': LeaveRequest.STATUSES, 'waiting': LeaveRequest.objects.filter(status='pending').count(), **filters}
    if view == 'balance':
        year = _number(request.GET.get('year')) or today.year
        year = year if 2000 <= year <= 2100 else today.year
        page = Paginator(people, PAGE_SIZE).get_page(request.GET.get('page'))
        found = balances([person.pk for person in page], year)
        context |= {'page': page, 'year': year, 'lines': [(person, found[person.pk]) for person in page]}
    elif view == 'calendar':
        first = _month(request.GET.get('month'), today)
        last = first.replace(day=monthrange(first.year, first.month)[1])
        start = first - timedelta(days=(first.weekday() + 2) % 7)
        days = span(start, start + timedelta(days=41 if (last - start).days > 34 else 34))
        away = {}
        for row in (LeaveRequest.objects.filter(status__in=('approved', 'pending'), starts_on__lte=last, ends_on__gte=first)
                    .select_related('employee', 'leave_type').defer('employee__photo_data').order_by('employee__full_name')):
            for day in span(max(first, row.starts_on), min(last, row.ends_on)):
                away.setdefault(day, []).append(row)
        context |= {'first': first, 'before': first - ONE_DAY, 'after': last + ONE_DAY, 'holidays': DayBook([], first, last).holidays,
                    'days': [(day, away.get(day, [])) for day in days]}
    else:
        rows = LeaveRequest.objects.select_related('employee', 'leave_type').defer('employee__photo_data')
        if status in dict(LeaveRequest.STATUSES):
            rows = rows.filter(status=status)
        if filters['query']:
            rows = rows.filter(employee__in=employees().filter(search_filter(filters['query'])).values('pk'))
        page = Paginator(rows, PAGE_SIZE).get_page(request.GET.get('page'))
        cache, lines = {}, []
        for row in page:
            left = None
            if row.status == 'pending':
                key = row.starts_on.year
                if key not in cache:
                    cache[key] = balances({r.employee_id for r in page if r.status == 'pending' and r.starts_on.year == key}, key)
                left = cache[key][row.employee_id][row.leave_type_id][2]
            lines.append({'row': row, 'left': left, 'unpaid': unpaid_part(row, left) if left is not None else row.unpaid_days})
        context |= {'page': page, 'lines': lines}
    return _render('hr_leave.html', code, **context)


# --- Shifts, leave types and holidays -------------------------------------------------------

class ShiftForm(forms.ModelForm):
    class Meta:
        from .models import WorkShift as model
        fields = ['name', 'starts_at', 'ends_at', 'late_after', 'overtime_after', 'is_active']

    def clean(self):
        data = super().clean()
        if data.get('starts_at') and data.get('starts_at') == data.get('ends_at'):
            self.add_error('ends_at', 'The shift must end at a different time.')
        for name in ('late_after', 'overtime_after'):
            if (data.get(name) or 0) > 240:
                self.add_error(name, 'Use 240 minutes or fewer.')
        return data


class LeaveTypeForm(forms.ModelForm):
    class Meta:
        from .models import LeaveType as model
        fields = ['name', 'days_per_year', 'carry_days', 'is_paid', 'is_active']

    def clean(self):
        data = super().clean()
        for name in ('days_per_year', 'carry_days'):
            if not 0 <= (data.get(name) or 0) <= 366:
                self.add_error(name, 'Use 0 to 366 days.')
        return data


@transaction.atomic
def hr_setup():
    from .models import Holiday, LeaveType, WorkShift
    if (guest := _guest()):
        return guest
    request, today = get_current_request(), timezone.localdate()
    year = _number(request.GET.get('year')) or today.year

    def back(**query):
        return redirect(url_for('hr_setup', year=year, **query))

    action = request.POST.get('action', '') if request.method == 'POST' else ''
    if action in ('shift', 'leave_type'):
        model, form_class = (WorkShift, ShiftForm) if action == 'shift' else (LeaveType, LeaveTypeForm)
        number = _number(request.POST.get('id'))
        row = model.objects.select_for_update().filter(pk=number).first() if number else None
        form = form_class(request.POST, instance=row)
        if not form.is_valid():
            return back(problem='Not saved. ' + next(iter(form.errors.values()))[0])
        row = form.save()
        _log(f'{"Shift" if action == "shift" else "Leave type"} saved: {row.name}{"" if row.is_active else " (turned off)"}')
        return back(saved=f'{row.name} saved.')
    if action == 'standard':
        for name, days in (('Casual leave', 10), ('Sick leave', 14)):
            LeaveType.objects.get_or_create(name=name, defaults={'days_per_year': days})
        _log('Standard leave types added: 10 casual, 14 sick')
        return back(saved='Casual and sick leave added.')
    if action == 'holiday':
        first, name = _day(request.POST.get('day'), None), request.POST.get('name', '').strip()[:120]
        last = _day(request.POST.get('until'), first)
        if not first or not name or not 0 <= (last - first).days <= 30:
            return back(problem='Not saved. Enter a name and dates of up to 31 days.')
        taken = set(Holiday.objects.filter(cancelled_at__isnull=True, day__range=(first, last)).values_list('day', flat=True))
        new = [Holiday(day=day, name=name, created_by=_actor()) for day in span(first, last) if day not in taken]
        Holiday.objects.bulk_create(new)
        _log(f'Holiday added: {name}, {first} to {last}')
        return redirect(url_for('hr_setup', year=first.year, saved=f'{len(new)} holiday{"" if len(new) == 1 else "s"} added.'))
    if action == 'remove_holiday':
        row = Holiday.objects.select_for_update().filter(pk=_number(request.POST.get('id')), cancelled_at__isnull=True).first()
        if row:
            row.cancelled_by, row.cancelled_at = _actor(), timezone.now()
            row.save(update_fields=['cancelled_by', 'cancelled_at'])
            _log(f'Holiday removed: {row.name}, {row.day}')
        return back(saved='Holiday removed.')
    return _render('hr_setup.html', shifts=WorkShift.objects.all(), leave_types=LeaveType.objects.all(), year=year, today=today,
                   holidays=Holiday.objects.filter(cancelled_at__isnull=True, day__year=year))
