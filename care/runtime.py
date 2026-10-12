"""Django request and SQL adapters for the preserved Care / Serial workflows.

Transactions are real Django atomic blocks. PostgreSQL row locks serialize
writes, and database constraints enforce ownership and slot uniqueness.
"""
from contextvars import ContextVar
from datetime import date, datetime, time
from functools import wraps
from types import SimpleNamespace
from urllib.parse import urlencode
import re

from django.conf import settings
from django.contrib import messages
from django.contrib.staticfiles.storage import staticfiles_storage
from django.db import connection, transaction
from django.http import HttpResponse, FileResponse, HttpResponseBase, HttpResponseNotAllowed
from django.middleware.csrf import get_token
from django.shortcuts import redirect as django_redirect
from django.template import engines
from django.urls import path, reverse
from werkzeug.security import generate_password_hash

_state = ContextVar('care_request')
TABLES = ('users', 'doctors', 'schedules', 'appointments', 'doctor_day_limits',
          'appointment_details', 'schedule_routines', 'routine_sessions', 'settings', 'audit', 'login_attempts')
ID_TABLES = set(TABLES) - {'settings', 'login_attempts', 'appointment_details'}


def current():
    return _state.get()


def normalized(value):
    if isinstance(value, datetime):
        return value.isoformat(sep=' ')
    if isinstance(value, time):
        return value.isoformat(timespec='minutes')
    if isinstance(value, date):
        return value.isoformat()
    return value


class Row:
    def __init__(self, names, values):
        self.data = dict(zip(names, [normalized(value) for value in values]))
        self.values = list(self.data.values())

    def keys(self):
        return self.data.keys()

    def __getitem__(self, key):
        return self.values[key] if isinstance(key, int) else self.data[key]

    def __iter__(self):
        return iter(self.values)

    def __len__(self):
        return len(self.values)

    def __getattr__(self, key):
        try:
            return self.data[key]
        except KeyError as error:
            raise AttributeError(key) from error


class Result:
    def __init__(self, rows, lastrowid=None, rowcount=0):
        self.rows = iter(rows)
        self.lastrowid = lastrowid
        self.rowcount = rowcount

    def fetchone(self):
        return next(self.rows, None)

    def fetchall(self):
        return list(self.rows)

    def __iter__(self):
        return self.rows


class Database:
    def __init__(self):
        self.atomic = None

    def begin(self):
        if self.atomic is None:
            self.atomic = transaction.atomic()
            self.atomic.__enter__()
            try:
                from .models import WriteLock
                if not WriteLock.objects.select_for_update().filter(pk=1).exists():
                    raise RuntimeError('Care write lock is missing. Run manage.py migrate.')
                # exists() may optimize locking on some backends; evaluate a real row.
                WriteLock.objects.select_for_update().get(pk=1)
            except BaseException:
                self.rollback()
                raise

    def commit(self):
        if self.atomic is not None:
            block, self.atomic = self.atomic, None
            block.__exit__(None, None, None)

    def rollback(self):
        if self.atomic is not None:
            block, self.atomic = self.atomic, None
            transaction.set_rollback(True)
            block.__exit__(None, None, None)

    def execute(self, sql, params=()):
        sql = sql.strip()
        if sql.upper() == 'BEGIN IMMEDIATE':
            self.begin()
            return Result([])
        if sql.upper().startswith(('INSERT', 'UPDATE', 'DELETE')):
            self.begin()
        sql = re.sub(r'([\w.]+)\s*=\s*\?\s+COLLATE NOCASE', r'LOWER(\1)=LOWER(?)', sql, flags=re.I)
        sql = sql.replace('INSERT OR IGNORE INTO', 'INSERT INTO') + (' ON CONFLICT DO NOTHING' if 'INSERT OR IGNORE INTO' in sql else '')
        sql = sql.replace('INSERT OR REPLACE INTO login_attempts VALUES', 'INSERT INTO login_attempts(key,count,until) VALUES')
        if sql.startswith('INSERT INTO login_attempts(key,count,until)'):
            sql += ' ON CONFLICT(key) DO UPDATE SET count=excluded.count, until=excluded.until'
        sql = re.sub(r'\b(' + '|'.join(TABLES) + r')\b', lambda match: 'care_' + match[0], sql)
        sql = sql.replace('%', '%%').replace('?', '%s')
        match = re.match(r'INSERT INTO care_(\w+)\b', sql, re.I)
        return_id = bool(connection.vendor == 'postgresql' and match and match[1] in ID_TABLES)
        if return_id:
            sql += ' RETURNING id'
        # A savepoint allows a caught integrity error to be rolled back cleanly.
        with transaction.atomic():
            with connection.cursor() as cursor:
                cursor.execute(sql, tuple(params))
                names = [column[0] for column in cursor.description] if cursor.description else []
                values = cursor.fetchall() if names else []
                inserted = values[0][0] if return_id and values else getattr(cursor, 'lastrowid', None)
                return Result([Row(names, row) for row in values], inserted, cursor.rowcount)


class RequestProxy:
    def __getattr__(self, key):
        req = current().request
        if key == 'args':
            return req.GET
        if key == 'form':
            return req.POST
        if key == 'endpoint':
            return req.resolver_match.url_name
        if key == 'remote_addr':
            return req.META.get('REMOTE_ADDR', 'local')
        if key == 'url_root':
            return req.build_absolute_uri('/')
        if key == 'csrf_token':
            return get_token(req)
        if key == 'context':
            return current()
        return getattr(req, key)


class SessionProxy:
    def get(self, key, default=None):
        return current().request.session.get('care:' + key, default)

    def __getitem__(self, key):
        return current().request.session['care:' + key]

    def __setitem__(self, key, value):
        current().request.session['care:' + key] = value

    @property
    def permanent(self):
        return True

    @permanent.setter
    def permanent(self, value):
        current().request.session.set_expiry(8 * 3600)

    def clear(self):
        store = current().request.session
        for key in list(store.keys()):
            if key.startswith('care:') or key in ('user_id', 'role', 'username'):
                del store[key]
        store.cycle_key()


class GlobalsProxy:
    def __getattr__(self, key):
        return getattr(current().globals, key)

    def __setattr__(self, key, value):
        setattr(current().globals, key, value)


request, session, g = RequestProxy(), SessionProxy(), GlobalsProxy()


class Abort(Exception):
    def __init__(self, code, description=''):
        self.code, self.description = code, description


def abort(code, description=''):
    raise Abort(code, description)


def url_for(endpoint, **values):
    if endpoint == 'hospital_logo':
        return reverse('assets', kwargs={'filename': 'logo.png'})
    if endpoint == 'static':
        version = values.pop('v', None)
        url = staticfiles_storage.url('care/' + values['filename'])
        return url + ('?' + urlencode({'v': version}) if version else '')
    if endpoint == 'hospital_workspace':
        if current().request.session.get('role') == 'user':
            from hospital.models import UserPermission
            from hospital.legacy_views import PAGE_OPTIONS
            granted = set(UserPermission.objects.filter(user_id=current().request.session.get('user_id')).values_list('page_key', flat=True))
            target = next((page['endpoint'] for page in PAGE_OPTIONS if page['key'] in granted and page.get('endpoint')), None)
            return reverse(target) if target else reverse('care:portal')
        return reverse('admin_portal')
    app = current().app
    parameters = app.parameters.get(endpoint, [])
    kwargs = {key: values.pop(key) for key in parameters}
    url = reverse('care:' + endpoint, kwargs=kwargs)
    query = urlencode({key: value for key, value in values.items() if value is not None})
    return url + ('?' + query if query else '')


def render_template(template, **context):
    state = current()
    merged = {}
    for processor in state.app.context_processors:
        merged.update(processor())
    merged.update(context)
    merged['request'] = request
    backend = engines['care_jinja']
    backend.env.filters.update(state.app.jinja_env.filters)
    backend.env.globals.update(url_for=url_for, request=request, get_flashed_messages=get_flashed_messages)
    html = backend.get_template('care/' + template).render(merged)
    return HttpResponse(html)


def flash(message, category='message'):
    messages.add_message(current().request, messages.ERROR if category == 'error' else messages.SUCCESS, message,
                         extra_tags='care-' + category)


def get_flashed_messages(with_categories=False):
    state = current()
    if not hasattr(state, 'flashes'):
        state.flashes = [(str(message.extra_tags).removeprefix('care-'), str(message))
                         for message in messages.get_messages(state.request)]
    return state.flashes if with_categories else [message for category, message in state.flashes]


def redirect(location):
    return django_redirect(location)


def send_file(stream, mimetype, as_attachment=False, download_name=None):
    return FileResponse(stream, content_type=mimetype, as_attachment=as_attachment, filename=download_name or '')


class CareApp:
    def __init__(self):
        self.config = {'PUBLIC_BASE_URL': settings.CARE_PUBLIC_BASE_URL,
                       'DUMMY_HASH': generate_password_hash('random-unused-dummy-password')}
        self.jinja_env = SimpleNamespace(filters={})
        self.before, self.after, self.context_processors = [], [], []
        self.errors, self.parameters, self.urlpatterns = {}, {}, []

    def db(self):
        return current().db

    def before_request(self, function):
        self.before.append(function)
        return function

    def after_request(self, function):
        self.after.append(function)
        return function

    def context_processor(self, function):
        self.context_processors.append(function)
        return function

    def errorhandler(self, code):
        def register(function):
            self.errors[code] = function
            return function
        return register

    def route(self, rule, methods=None, endpoint=None):
        methods = methods or ['GET']
        def register(function):
            name = endpoint or function.__name__
            route = rule.lstrip('/')
            route = re.sub(r'<(\w+)>', r'<str:\1>', route)
            self.parameters[name] = re.findall(r'<(?:\w+:)?(\w+)>', route)

            @transaction.non_atomic_requests
            @wraps(function)
            def view(req, **kwargs):
                state = SimpleNamespace(request=req, globals=SimpleNamespace(user=None), db=Database(), app=self)
                token = _state.set(state)
                try:
                    if req.method not in methods and not (req.method == 'HEAD' and 'GET' in methods):
                        return HttpResponseNotAllowed(methods)
                    try:
                        response = None
                        for before in self.before:
                            response = before()
                            if response is not None:
                                break
                        if response is None:
                            response = function(**kwargs)
                    except Abort as error:
                        state.db.rollback()
                        handler = self.errors.get(error.code)
                        response = handler(error) if handler else HttpResponse(error.description, status=error.code)
                    if isinstance(response, tuple):
                        response, code = response
                        if not isinstance(response, HttpResponseBase):
                            response = HttpResponse(response)
                        response.status_code = code
                    for after in self.after:
                        response = after(response)
                    return response
                finally:
                    state.db.rollback()
                    _state.reset(token)

            self.urlpatterns.append(path(route, view, name=name))
            return function
        return register

    def get(self, rule, **kwargs):
        return self.route(rule, methods=['GET'], **kwargs)

    def post(self, rule, **kwargs):
        return self.route(rule, methods=['POST'], **kwargs)
