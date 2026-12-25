"""HR & Payroll: attendance devices that connect to the hospital by themselves.

device_server.py receives the punches (WebSocket) and calls the functions here; the page Attendance Devices
manages the devices. A punch is stored first and turned into attendance afterwards, so a problem in the second
step never loses it. Marked days and approved payroll months are protected by hr_attendance.plan_punches().
"""
import hashlib
import logging
import secrets
from datetime import datetime, time, timedelta

from django.conf import settings
from django.core.paginator import Paginator
from django.db import transaction
from django.utils import timezone

from .compat import get_current_request, redirect, url_for
from .hr_attendance import ONE_DAY, DayBook, _day, _lock, _number, _people, hours, plan_punches, save_lines
from .hr_payroll import PAGE_SIZE, WORKING, _actor, _guest, _log, _render, employees

logger = logging.getLogger('django')
LETTERS = 'abcdefghjkmnpqrstuvwxyz23456789'  # no 0/o, 1/l/i: the address is typed on the device
SECRET_LENGTH = 12
METHODS = {0: 'Fingerprint', 1: 'Fingerprint', 2: 'Password', 3: 'Card', 8: 'Face', 15: 'Palm'}
ONLINE_FOR = timedelta(minutes=25)   # the server talks to every device each 10 minutes
WARN_AFTER = timedelta(hours=1)
RECHECK_DAYS = 2                     # days worked out again regularly, for example after the roster was filled in late


def _hash(secret):
    return hashlib.sha256(secret.encode()).hexdigest()


# --- Called by the server ---------------------------------------------------------------------

def find_device(secret):
    from .models import AttendanceDevice
    if len(secret) != SECRET_LENGTH:
        return None
    return AttendanceDevice.objects.filter(secret_hash=_hash(secret), is_active=True).values_list('pk', 'secret_hash').first()


@transaction.atomic
def seen(key, serial='', model=''):
    """Note that the device is there. False when it was switched off, got a new address, or another device uses it."""
    from .models import AttendanceDevice
    device = AttendanceDevice.objects.select_for_update().filter(pk=key[0], secret_hash=key[1], is_active=True).first()
    if device is None or (serial and device.serial_number and serial != device.serial_number):
        return False
    device.serial_number, device.model_name = device.serial_number or serial, model[:80] or device.model_name
    device.last_seen_at = timezone.now()
    device.save(update_fields=['serial_number', 'model_name', 'last_seen_at'])
    return True


def save_punches(device_id, records):
    """Store what can be read; the rest is logged and dropped, or the device would send it for ever."""
    from .models import AttendancePunch
    rows, limit = [], timezone.now() + ONE_DAY
    for record in records:
        if not isinstance(record, dict):
            continue
        number = _number(str(record.get('enrollid', '')).strip())
        try:
            moment = timezone.make_aware(datetime.strptime(str(record.get('time', '')).strip(), '%Y-%m-%d %H:%M:%S'))
        except ValueError:
            moment = None
        if not number or moment is None or not 2000 < moment.year or moment > limit:
            logger.warning('Attendance device %s: punch left out, number %.20r, time %.30r', device_id, record.get('enrollid'), record.get('time'))
            continue
        mode = record.get('mode')
        rows.append(AttendancePunch(device_id=device_id, number=number, punched_at=moment, method=METHODS.get(mode, '') if isinstance(mode, int) else ''))
    AttendancePunch.objects.bulk_create(rows, ignore_conflicts=True)


def apply_punches(recheck=False):
    """Turn new punches into attendance, one day per transaction. Numbers without an employee wait until there is one."""
    from .models import AttendancePunch
    staff, today = employees().order_by().values('pk'), timezone.localdate()
    waiting = AttendancePunch.objects.filter(number__in=staff)
    todo = {}
    sources = [waiting.filter(applied=False)]
    if recheck:
        sources.append(waiting.filter(punched_at__gte=_start(today - RECHECK_DAYS * ONE_DAY)))
    for source in sources:
        for number, moment in source.values_list('number', 'punched_at'):
            todo.setdefault(timezone.localdate(moment), set()).add(number)
    for day in sorted(todo):
        if day <= today:  # a device clock that runs ahead: wait for that day
            _apply_day(day, todo[day], today)


def _start(day):
    return timezone.make_aware(datetime.combine(day, time.min))


@transaction.atomic
def _apply_day(day, numbers, today):
    from .models import AttendancePunch
    _lock(numbers)
    # The day before belongs to it too: a morning punch can end that night's shift, which also needs its evening punch.
    found = list(AttendancePunch.objects.filter(number__in=numbers, punched_at__gte=_start(day - ONE_DAY), punched_at__lt=_start(day + 2 * ONE_DAY))
                 .values_list('pk', 'number', 'punched_at', 'device__name'))
    punches = [(number, timezone.make_naive(moment)) for _, number, moment, _ in found]
    lines, _ = plan_punches(punches, today)
    names = {number: name for _, number, _, name in found}
    for number in numbers:
        save_lines([line for line in lines if line['person'].pk == number and line['day'] in (day - ONE_DAY, day)], names[number])
    AttendancePunch.objects.filter(pk__in=[pk for pk, _, moment, _ in found if timezone.localdate(moment) == day], applied=False).update(applied=True)


# --- Notification and page --------------------------------------------------------------------

def device_notifications():
    """Bell items for administrators: devices that used to send and went quiet."""
    from .legacy_views import isadmin
    from .models import AttendanceDevice
    from .notifications import age_text
    if not isadmin():
        return []
    now = timezone.now()
    return [{'id': f'device-{row.pk}-{row.last_seen_at:%Y%m%d%H%M}', 'kind': 'device', 'popup': False, 'title': 'Attendance device is offline',
             'text': row.name, 'detail': 'Check its power and internet. It keeps the punches and sends them later.',
             'when': f'Last contact {age_text(now - row.last_seen_at)} ago', 'action': 'Open Attendance Devices', 'url': url_for('hr_devices')}
            for row in AttendanceDevice.objects.filter(is_active=True, last_seen_at__lt=now - WARN_AFTER)]


def _online(rows):
    now = timezone.now()
    return {row.pk for row in rows if row.is_active and row.last_seen_at and now - row.last_seen_at < ONLINE_FOR}


def _bars(pairs):
    """[(label, title, number)] as chart columns."""
    top = max((number for _, _, number in pairs), default=0)
    return [{'label': label, 'title': title, 'number': number, 'pct': round(number * 100 / top, 1) if top else 0} for label, title, number in pairs]


SHOW = [('', 'Everyone'), ('in', 'At work'), ('late', 'Late'), ('out', 'Checked out'), ('none', 'No punch')]


def _state(line, book, pk, day, now):
    """(code, label, badge) of one person on that day, from the punches alone; the roster and leave explain an empty day."""
    shift = book.shift(pk, day)
    if line and line['out']:
        return 'out', 'Checked out', 'info'
    if line:
        ends = datetime.combine(day, shift.starts_at) + timedelta(minutes=shift.length) if shift else None
        return ('in', 'At work', 'success') if day == now.date() or (ends and now < ends) else ('missing', 'No check out', 'warning')
    row, (code, label) = book.rows.get((pk, day)), book.status(pk, day)
    if row and row.status and not row.imported:
        return 'hand', f'{label}, by hand', ''
    if code in ('leave', 'off', 'holiday'):
        return 'off', label, ''
    if shift and now < datetime.combine(day, shift.starts_at):
        return 'later', f'Starts {shift.starts_at:%I:%M %p}', ''
    return 'none', 'No punch', 'danger'


def hr_device_dashboard():
    """What the devices sent for one day. Nothing is saved here. The page asks hr_device_dashboard_feed for itself again."""
    from .models import AttendanceDevice, AttendancePunch
    if (guest := _guest()):
        return guest
    request, now = get_current_request(), timezone.make_naive(timezone.now())
    today = now.date()
    day = min(_day(request.GET.get('day'), today), today)
    show = request.GET.get('show') if request.GET.get('show') in dict(SHOW) else ''
    staff = list(employees().filter(status__in=WORKING, joining_date__lte=day))
    ids = [person.pk for person in staff]
    found = [(number, timezone.make_naive(moment)) for number, moment in
             AttendancePunch.objects.filter(number__in=ids, punched_at__gte=_start(day - 13 * ONE_DAY), punched_at__lt=_start(day + 2 * ONE_DAY)).values_list('number', 'punched_at')]
    near = [(number, moment) for number, moment in found if moment.date() >= day - ONE_DAY]
    lines = {line['person'].pk: line for line in plan_punches(near, today)[0] if line['day'] == day}
    book, people = DayBook(ids, day, day), []
    for person in staff:
        line = lines.get(person.pk)
        code, label, badge = _state(line, book, person.pk, day, now)
        worked = (datetime.combine(day, line['out']) - datetime.combine(day, line['in'])).seconds // 60 if line and line['out'] else 0
        people.append({'person': person, 'line': line, 'code': code, 'label': label, 'badge': badge, 'shift': book.shift(person.pk, day), 'worked': worked})
    codes = [row['code'] for row in people]
    figures = {'staff': len(people), 'came': len(lines), 'in': codes.count('in'), 'out': codes.count('out'), 'none': codes.count('none'),
               'late': sum(1 for line in lines.values() if line['late']), 'off': codes.count('off'), 'later': codes.count('later'),
               'hand': codes.count('hand')}
    chosen, filters = _people(request, day)
    wanted = set(chosen.values_list('pk', flat=True))
    rows = [row for row in people if row['person'].pk in wanted and (not show or row['code'] == show or (show == 'late' and row['line'] and row['line']['late']))]

    on_day = AttendancePunch.objects.filter(punched_at__gte=_start(day), punched_at__lt=_start(day + ONE_DAY))
    by_hour, by_device, by_day = [0] * 24, {}, {}
    for device_id, moment in on_day.values_list('device_id', 'punched_at'):
        by_hour[timezone.localtime(moment).hour] += 1
        by_device[device_id] = by_device.get(device_id, 0) + 1
    for number, moment in found:
        by_day.setdefault(moment.date(), set()).add(number)
    clock = [f'{time(hour):%I %p}'.lstrip('0') for hour in range(24)]
    days = [day - (13 - n) * ONE_DAY for n in range(14)]
    names, devices = {person.pk: person for person in staff}, list(AttendanceDevice.objects.all())
    here = {name: value for name, value in (('q', filters['query']), ('department', filters['department']), ('show', show)) if value}
    return _render('hr_device_dashboard.html', day=day, today=today, now=now, before=day - ONE_DAY, after=day + ONE_DAY if day < today else None,
                   figures=figures, page=Paginator(rows, PAGE_SIZE).get_page(request.GET.get('page')), show=show, shows=SHOW, here=here, hours=hours,
                   latest=[(punch, names.get(punch.number), timezone.localtime(punch.punched_at)) for punch in on_day.select_related('device').order_by('-punched_at', '-pk')[:8]],
                   hour_bars=_bars([(clock[n].replace(' AM', 'a').replace(' PM', 'p') if n % 4 == 0 else '\u00a0', clock[n], count) for n, count in enumerate(by_hour)]),
                   day_bars=_bars([(f'{one:%d}', f'{one:%d %b %Y}', len(by_day.get(one, ()))) for one in days]), punches=sum(by_hour),
                   devices=devices, online=_online(devices), counts=by_device,
                   seen_at={row.pk: timezone.localtime(row.last_seen_at) for row in devices if row.last_seen_at}, **filters)


def _address(request):
    """Where devices connect: DEVICE_SERVER_URL, or this computer during development. '' when it is not set up."""
    if settings.DEVICE_SERVER_URL:
        return settings.DEVICE_SERVER_URL
    return '' if settings.PRODUCTION else f'ws://{request.get_host().split(":")[0]}:8765'


def hr_devices():
    from .legacy_views import isadmin
    from .models import AttendanceDevice, AttendancePunch
    if not isadmin():
        return redirect(url_for('login'))
    request, now, new = get_current_request(), timezone.now(), None
    if request.method == 'POST':
        action, name = request.POST.get('action'), request.POST.get('name', '').strip()[:80]
        if action in ('add', 'renew'):
            secret = ''.join(secrets.choice(LETTERS) for _ in range(SECRET_LENGTH))
            if action == 'add':
                if not name or AttendanceDevice.objects.filter(name__iexact=name).exists():
                    return redirect(url_for('hr_devices', problem='Use a name that no other device has.'))
                device = AttendanceDevice.objects.create(name=name, secret_hash=_hash(secret), created_by=_actor())
                _log(f'Attendance device added: {device.name}')
            else:
                device = AttendanceDevice.objects.filter(pk=_number(request.POST.get('device')) or 0).first()
                if device is None:
                    return redirect(url_for('hr_devices', problem='This device was not found.'))
                device.secret_hash, device.serial_number, device.model_name = _hash(secret), '', ''
                device.save(update_fields=['secret_hash', 'serial_number', 'model_name'])
                _log(f'New address made for attendance device {device.name}')
            # Shown in this answer only: it is not stored anywhere and never put in a link.
            new = {'name': device.name, 'url': f'{_address(request) or "wss://YOUR-DEVICE-SERVICE"}/device/{secret}'}
        elif action in ('on', 'off'):
            device = AttendanceDevice.objects.filter(pk=_number(request.POST.get('device')) or 0).first()
            if device:
                AttendanceDevice.objects.filter(pk=device.pk).update(is_active=action == 'on')
                _log(f'Attendance device {device.name} switched {action}')
            return redirect(url_for('hr_devices', saved=f'{device.name} is switched {action}.' if device else ''))
        else:
            return redirect(url_for('hr_devices'))
    rows, today = list(AttendanceDevice.objects.all()), timezone.localdate()
    counts = {}
    for device_id in AttendancePunch.objects.filter(punched_at__gte=_start(today), punched_at__lt=_start(today + ONE_DAY)).values_list('device_id', flat=True):
        counts[device_id] = counts.get(device_id, 0) + 1
    recent = list(AttendancePunch.objects.select_related('device').order_by('-punched_at', '-pk')[:20])
    people = {person.pk: person for person in employees().filter(pk__in={punch.number for punch in recent})}
    unknown = sorted(set(AttendancePunch.objects.filter(applied=False, punched_at__gte=now - timedelta(days=30))
                         .exclude(number__in=employees().order_by().values('pk')).values_list('number', flat=True)))
    return _render('hr_devices.html', rows=rows, counts=counts, new=new, recent=[(punch, people.get(punch.number), timezone.localtime(punch.punched_at)) for punch in recent],
                   unknown=unknown, online=_online(rows),
                   seen_at={row.pk: timezone.localtime(row.last_seen_at) for row in rows if row.last_seen_at}, ready=bool(_address(request)))
