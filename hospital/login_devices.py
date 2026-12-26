"""Login Devices: who is signed in now and on which device.

Nothing is stored in a table of its own. pulse_hms/session_idle.py calls note_device() for every signed-in staff
request, which keeps the browser, address and sign-in time inside that person's session. The page reads the
sessions that are still alive, so an entry disappears when someone signs out or is idle too long.
"""
import re
import time
from datetime import datetime

from django.contrib.sessions.models import Session
from django.utils import timezone
from django.utils.crypto import constant_time_compare, salted_hmac

from .compat import get_current_request, redirect, url_for

KEY = 'login:device'
BROWSERS = (('Edge', r'Edg(?:e|A|iOS)?/'), ('Opera', r'OPR/|Opera'), ('Samsung Internet', r'SamsungBrowser/'), ('Firefox', r'Firefox/|FxiOS/'),
            ('Chrome', r'Chrome/|CriOS/'), ('Safari', r'Safari/'))


def note_device(request):
    session = request.session
    who = f"{session.get('role')}:{session.get('user_id')}"
    known = session.get(KEY) or {}
    address, agent = request.META.get('REMOTE_ADDR', '')[:45], request.META.get('HTTP_USER_AGENT', '')[:300]
    if known.get('who') != who:
        known = {'who': who, 'at': int(time.time())}
    if (known.get('ip'), known.get('agent')) != (address, agent):
        session[KEY] = {**known, 'ip': address, 'agent': agent}


def describe(agent):
    """(icon, device, browser) in plain words."""
    browser = next((name for name, pattern in BROWSERS if re.search(pattern, agent)), 'Unknown browser')
    if 'iPhone' in agent:
        return 'fa-mobile-screen', 'iPhone', browser
    if 'iPad' in agent:
        return 'fa-tablet-screen-button', 'iPad', browser
    if 'Android' in agent:
        # Newer Chrome hides the model and sends "K".
        model = re.search(r'Android[^;)]*;\s*([^;)]+?)(?:\s+Build/[^;)]*)?[;)]', agent)
        model = model[1].strip() if model else ''
        phone = 'Mobile' in agent
        kind = 'Android phone' if phone else 'Android tablet'
        return ('fa-mobile-screen' if phone else 'fa-tablet-screen-button',
                kind if model in ('', 'K', 'Mobile', 'Tablet') or model.startswith('rv:') else f'{kind}, {model[:40]}', browser)
    for word, name in (('Windows', 'Windows computer'), ('Macintosh', 'Mac computer'), ('CrOS', 'Chromebook'), ('Linux', 'Linux computer')):
        if word in agent:
            return 'fa-desktop', name, browser
    return 'fa-circle-question', 'Unknown device', browser


def signed_in_devices(only=None):
    """[{role, id, at, seen, ...}] for the live sessions, newest activity first. only = (role, id) for one person."""
    from pulse_hms.session_idle import LAST_ACTIVITY_KEY, idle_limit
    now, limit, found = time.time(), idle_limit(), []
    for row in Session.objects.filter(expire_date__gt=timezone.now()).iterator():
        data = row.get_decoded()
        role, pk, seen = data.get('role'), data.get('user_id'), data.get(LAST_ACTIVITY_KEY)
        if role not in ('admin', 'user') or not pk or (only and (role, pk) != only):
            continue
        if limit and seen and now - seen > limit:
            continue  # the next request from that browser only signs it out
        known = data.get(KEY) or {}
        icon, device, browser = describe(known.get('agent', ''))
        found.append({'key': row.session_key, 'role': role, 'id': pk, 'icon': icon, 'device': device, 'browser': browser, 'ip': known.get('ip', ''),
                      'at': _moment(known.get('at')), 'seen': _moment(seen), 'ago': int((now - seen) // 60) if seen else None})
    return sorted(found, key=lambda item: item['ago'] if item['ago'] is not None else 10 ** 6)


def _token(session_key):
    """Names a session on the page. The session key itself would let whoever reads it sign in as that person."""
    return salted_hmac('hospital.login_devices', session_key).hexdigest()


def _moment(stamp):
    return timezone.localtime(datetime.fromtimestamp(stamp, timezone.get_current_timezone())) if stamp else None


def login_devices():
    """Administrators see everyone and can log a device out; staff see only their own devices."""
    from .hr_payroll import _render
    from .legacy_views import isadmin, isuser
    from .models import Admin, User
    if not (isadmin() or isuser()):
        return redirect(url_for('login'))
    request = get_current_request()
    me = (request.session.get('role'), request.session.get('user_id'))
    devices = signed_in_devices(None if isadmin() else me)
    names = {(role, pk): name for role, model in (('admin', Admin), ('user', User))
             for pk, name in model.objects.filter(pk__in={item['id'] for item in devices if item['role'] == role}).values_list('pk', 'username')}
    if request.method == 'POST':
        return _log_out(request, devices, names) if isadmin() else redirect(url_for('login_devices'))
    people = {}
    for item in devices:
        who = (item['role'], item['id'])
        if who in names:  # a deleted account cannot do anything any more
            key = item.pop('key')
            item['here'], item['token'] = key == request.session.session_key, _token(key)
            people.setdefault(who, {'name': names[who], 'role': 'Administrator' if who[0] == 'admin' else 'Staff', 'me': who == me, 'devices': []})['devices'].append(item)
    people = sorted(people.values(), key=lambda person: (not person['me'], person['name'].lower()))
    return _render('login_devices.html', people=people, count=sum(len(person['devices']) for person in people), today=timezone.localdate())


def _log_out(request, devices, names):
    """End one session. Its browser has to sign in again on the next click."""
    from .hr_payroll import _log
    token = request.POST.get('device', '')
    item = next((item for item in devices if constant_time_compare(_token(item['key']), token)), None)
    if item is None:
        return redirect(url_for('login_devices', saved='That device is already logged out.'))
    if item['key'] == request.session.session_key:
        return redirect(url_for('login_devices', problem='This is the device you are using. Use Logout in the account menu.'))
    Session.objects.filter(session_key=item['key']).delete()
    name = names.get((item['role'], item['id']), 'Deleted account')
    _log(f"Logged out a device of {name}: {item['device']}, {item['browser']}, IP address {item['ip'] or 'not known'}")
    return redirect(url_for('login_devices', saved=f"{name} is logged out on {item['device']}."))
