"""Care / Serial workflows hosted by Django and its PostgreSQL connection.

Jinja screens and validated SQL workflows are preserved through care.runtime.
No Flask application or SQLite runtime is used here.
"""
import base64
import hashlib
import io
import json
import os
import re
import secrets
import time
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from functools import wraps
from pathlib import Path
from urllib.parse import urlsplit
import qrcode
from django.urls import reverse
from django.db import IntegrityError
from django.conf import settings as django_settings
from hospital.models import Admin as HospitalAdmin
from .runtime import CareApp, abort, flash, g, redirect, render_template, request, session, url_for, send_file
from .identity import authenticate_hospital_identity, establish_hospital_session, sync_doctor_profile, synchronize_password, reconcile_identity_role, account_password_hash
from werkzeug.security import check_password_hash, generate_password_hash
from .weekly_schedules import WEEKDAYS, ensure_routines, publish_routines, plan_session, create_shift_routines, shift_label, delete_routine
from .appointment_calendar import build_calendar
from .date_format import format_date, format_datetime, format_dates_in_text, format_time
from .patient_types import PATIENT_TYPE_SHIFTS, PATIENT_TYPE_DEFAULTS, patient_type_options
from .booking_validation import normalize_phone, phone_aliases, patient_identity, session_version
from .registration_capacity import registration_occupancy, include_registrations
from .patient_serials import next_daily_serial
from .turnstile import turnstile_required, verify_turnstile
from .doctor_directory import search_doctors
from .appointment_export import appointment_ical

ROOT = Path(__file__).resolve().parent
LOCAL_TZ = timezone(timedelta(hours=6))
DEFAULT_TICKER_TEXT = 'NORMAL FIRST\nWHEN SAFE\nMOTHER & BABY\nALWAYS FIRST'
DEFAULT_MAP_URL = 'https://www.google.com/maps/place/Al+Jumira+Hospital/@24.2729213,89.928758,17z/data=!4m6!3m5!1s0x39fdf90033795b31:0xe82952a5c6def525!8m2!3d24.2716459!4d89.928901!16s%2Fg%2F11xsfmvnz_'

FAQ_LIMIT = 50
# Failed sign-ins allowed per account in 15 minutes (the per-address limit is 10).
ACCOUNT_LOGIN_LIMIT = 15

def faq_list(raw):
    """Questions and answers saved by the admin as JSON in the faq_items setting."""
    try:
        items = json.loads(raw or '[]')
    except (TypeError, ValueError):
        return []
    return [{'q': str(item.get('q', '')).strip(), 'a': str(item.get('a', '')).strip()}
            for item in items if isinstance(item, dict) and item.get('q') and item.get('a')][:FAQ_LIMIT]

def whatsapp_url(number):
    """wa.me link for a Bangladeshi number such as 01719-866977 or +880 1719 866977."""
    digits = re.sub(r'\D', '', number or '')
    if digits.startswith('0'):
        digits = '88' + digits
    return f'https://wa.me/{digits}' if len(digits) >= 10 else ''

PAGES = {'dashboard': 'Overview', 'appointments': 'Appointments & serials', 'schedules': 'Schedules',
         'doctors': 'Doctors', 'users': 'Users & permissions', 'settings': 'Clinic settings', 'audit': 'Activity log'}

def now():
    return datetime.now(LOCAL_TZ).replace(tzinfo=None)

def create_app():
    app = CareApp()

    @app.get('/book-appointment')
    def book_appointment_page():
        """Open the working booking dashboard for the first available doctor."""
        doctor = db().execute('SELECT d.id FROM doctors d JOIN users u ON u.id=d.user_id WHERE d.active=1 AND u.active=1 ORDER BY d.id LIMIT 1').fetchone()
        if not doctor:
            return redirect(url_for('doctors_public'))
        return booking_page(doctor['id'], request.args.get('patient_type', 'pregnant'), request.args.get('date', ''), request.args.get('month', ''))
    app.jinja_env.filters.update(display_date=format_date, display_time=format_time, display_datetime=format_datetime,
                                display_dates_in_text=format_dates_in_text, shift_label=shift_label)
    db = app.db
    def can(page):
        if not g.user:
            return False
        role = g.user['role']
        return role == 'admin' or (role == 'doctor' and page in ('dashboard', 'appointments', 'schedules')) or (
            role == 'staff' and page in json.loads(g.user['permissions']))
    def login_required(func):
        @wraps(func)
        def wrapped(*args, **kwargs):
            if not g.user:
                return redirect(url_for('login'))
            return func(*args, **kwargs)
        return wrapped
    def permission(page):
        def decorate(func):
            @wraps(func)
            @login_required
            def wrapped(*args, **kwargs):
                if not can(page):
                    abort(403)
                return func(*args, **kwargs)
            return wrapped
        return decorate
    def audit(action):
        db().execute('INSERT INTO audit(user_id,action) VALUES (?,?)', (g.user['id'] if g.user else None, action))
    def booking_for_patient():
        return bool(g.user and g.user['role'] in ('admin', 'staff') and can('appointments'))
    def reset_login(uid=None):
        # Keep this browser's guest receipts through optional sign-in/sign-out.
        guest_key = session.get('guest_key')
        session.clear()
        if guest_key:
            session['guest_key'] = guest_key
            session.permanent = True
        if uid is not None:
            session['uid'] = uid
            establish_hospital_session(uid, request.form.get('password', ''))
            session.permanent = True
    def text(name, maximum=200, required=True):
        value = request.form.get(name, '').strip()
        if (required and not value) or len(value) > maximum:
            raise ValueError(f'{name.replace("_", " ").title()} is required and must be at most {maximum} characters.')
        return value
    def number(name, low, high, default: str | int = ''):
        raw = str(request.form.get(name, default)).strip()
        label = name.replace('_', ' ').title()
        if not raw:
            raise ValueError(f'{label} is required.')
        try:
            if name.endswith('patient_limit'):
                value = Decimal(raw)
                if not value.is_finite() or value != value.to_integral_value():
                    raise ValueError
            else:
                value = int(raw)
        except (InvalidOperation, ValueError):
            raise ValueError(f'{label} must be a whole number.')
        if not low <= value <= high:
            raise ValueError(f'{label} must be between {low} and {high}.')
        return int(value)
    def email():
        value = text('email', 200).lower()
        if not re.fullmatch(r'[^\s@]+@[^\s@]+\.[^\s@]+', value):
            raise ValueError('Enter a valid email address.')
        return value
    def query_id(name):
        value = request.args.get(name, '')
        if not re.fullmatch(r'[0-9]{1,10}', value):
            return None
        value = int(value)
        return value if 1 <= value <= 2147483647 else None
    def password(required=True):
        value = request.form.get('password', '')
        if not required and not value:
            return None
        if not 10 <= len(value) <= 128:
            raise ValueError('Use a password with 10–128 characters.')
        return generate_password_hash(value)
    def doctor_scope(doctor_id):
        if g.user['role'] == 'doctor':
            row = db().execute('SELECT id FROM doctors WHERE user_id=?', (g.user['id'],)).fetchone()
            if not row or row['id'] != doctor_id:
                abort(403)
    def schedule_row(sid):
        row = db().execute("SELECT s.*, u.name doctor_name,d.specialty,d.qualification,d.fee,d.active doctor_active,u.active user_active,l.max_patients daily_limit FROM schedules s JOIN doctors d ON d.id=s.doctor_id JOIN users u ON u.id=d.user_id LEFT JOIN doctor_day_limits l ON l.doctor_id=s.doctor_id AND l.date=s.date AND l.shift=CASE WHEN s.start_time<'12:00' THEN 'morning' ELSE 'evening' END WHERE s.id=?", (sid,)).fetchone()
        if not row:
            abort(404)
        return row
    def slot_time(s, slot):
        return datetime.fromisoformat(s['date'] + 'T' + s['start_time']) + timedelta(minutes=s['interval'] * slot)
    def day_status(doctor_id, day, start_time):
        shift = shift_label(start_time).lower()
        row = db().execute("SELECT l.max_patients,(SELECT COUNT(*) FROM appointments a JOIN schedules s ON s.id=a.schedule_id WHERE s.doctor_id=l.doctor_id AND s.date=l.date AND CASE WHEN s.start_time<'12:00' THEN 'morning' ELSE 'evening' END=l.shift AND a.status!='cancelled') booked FROM doctor_day_limits l WHERE l.doctor_id=? AND l.date=? AND l.shift=?", (doctor_id, day, shift)).fetchone()
        if not row:
            return None
        status = dict(row)
        status['booked'] += registration_occupancy(doctor_id, day=day)['shifts'][(str(day), shift)]
        return status
    def set_day_limit(doctor_id, day, maximum, start_time):
        shift = shift_label(start_time).lower()
        booked = db().execute("SELECT COUNT(*) FROM appointments a JOIN schedules s ON s.id=a.schedule_id WHERE s.doctor_id=? AND s.date=? AND CASE WHEN s.start_time<'12:00' THEN 'morning' ELSE 'evening' END=? AND a.status!='cancelled'", (doctor_id, day, shift)).fetchone()[0]
        booked += registration_occupancy(doctor_id, day=day)['shifts'][(str(day), shift)]
        if maximum < booked:
            raise ValueError(f'This doctor already has {booked} {shift} appointments on this date. The {shift} patient limit cannot be lower than that.')
        db().execute('INSERT INTO doctor_day_limits(doctor_id,date,shift,max_patients) VALUES (?,?,?,?) ON CONFLICT(doctor_id,date,shift) DO UPDATE SET max_patients=excluded.max_patients', (doctor_id, day, shift, maximum))
    def available(s, occupied=None, current_time=None):
        if 'daily_booked' in s.keys():
            daily = {'booked': s['daily_booked'], 'max_patients': s['daily_limit']} if s['daily_limit'] is not None else None
        else:
            daily = day_status(s['doctor_id'], s['date'], s['start_time'])
        if daily and daily['booked'] >= daily['max_patients']:
            return []
        used = set(occupied) if occupied is not None else {r['slot'] for r in db().execute("SELECT slot FROM appointments WHERE schedule_id=? AND status!='cancelled'", (s['id'],))}
        if '_registered_slots' in s.keys():
            used.update(s['_registered_slots'])
        else:
            used.update(registration_occupancy(s['doctor_id'], day=s['date'])['slots'][s['id']])
        current_time = current_time or now()
        end = datetime.fromisoformat(s['date'] + 'T' + s['end_time'])
        slots = []
        for index in range(s['capacity']):
            start = slot_time(s, index)
            if index not in used and current_time < start and start + timedelta(minutes=s['interval']) <= end:
                slots.append({'index': index, 'time': start.strftime('%I:%M %p')})
        return slots
    def appointment(aid):
        row = db().execute('SELECT a.*,s.date,s.start_time,s.interval,ad.patient_type,ad.patient_status FROM appointments a JOIN schedules s ON s.id=a.schedule_id LEFT JOIN appointment_details ad ON ad.appointment_id=a.id WHERE a.id=?', (aid,)).fetchone()
        if not row:
            abort(404)
        return row
    def owns_appointment(a):
        if g.user and g.user['id'] == a['patient_id']:
            return True
        guest_key = session.get('guest_key')
        return bool(a['guest_key'] and guest_key and secrets.compare_digest(a['guest_key'], guest_key))
    def receipt_access(a):
        if owns_appointment(a):
            return
        if not g.user:
            if a['patient_id'] is not None:
                return redirect(url_for('login'))
            abort(403)
        if not can('appointments'):
            abort(403)
        s = schedule_row(a['schedule_id'])
        doctor_scope(s['doctor_id'])
    def qr_data(a):
        path = url_for('verify', token=a['token'])
        base = app.config['PUBLIC_BASE_URL'] or request.url_root.rstrip('/')
        image = qrcode.make(base + path)
        stream = io.BytesIO()
        image.save(stream)
        return base64.b64encode(stream.getvalue()).decode()
    @app.before_request
    def load_user():
        g.user = db().execute('SELECT * FROM users WHERE id=? AND active=1', (session.get('uid', -1),)).fetchone()
        if request.endpoint not in ('setup', 'static', 'home', 'doctors_public', 'doctor_detail', 'login', 'register', 'verify') and not db().execute("SELECT 1 FROM users WHERE role='admin'").fetchone() and not HospitalAdmin.objects.exists():
            return redirect(url_for('setup'))
    @app.after_request
    def headers(response):
        response.headers['X-Content-Type-Options'] = 'nosniff'
        response.headers['X-Frame-Options'] = 'DENY'
        response.headers['Referrer-Policy'] = 'same-origin'
        response.headers['Content-Security-Policy'] = "default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; script-src 'self'; font-src 'self'; base-uri 'self'; form-action 'self'; frame-ancestors 'none'"
        if request.endpoint == 'login':
            response.headers['Content-Security-Policy'] = response.headers['Content-Security-Policy'].replace(
                "script-src 'self';", "script-src 'self' https://challenges.cloudflare.com; frame-src 'self' https://challenges.cloudflare.com;"
            )
        response.headers['Cache-Control'] = 'no-store' if request.endpoint != 'static' else 'public, max-age=3600'
        return response
    @app.context_processor
    def context():
        clinic_settings = dict(db().execute('SELECT key,value FROM settings').fetchall())
        clinic_settings.setdefault('homepage_ticker_text', DEFAULT_TICKER_TEXT)
        if not clinic_settings.get('map_url'):
            clinic_settings['map_url'] = DEFAULT_MAP_URL
        options = patient_type_options(clinic_settings)
        return dict(user=g.user, public_manifest_url=reverse('public_manifest'), can=can, can_book_for_patient=booking_for_patient(), pages=PAGES, csrf=request.csrf_token,
                    has_guest_bookings=bool(session.get('guest_key')),
                    clinic=clinic_settings, faq_items=faq_list(clinic_settings.get('faq_items')), whatsapp_link=whatsapp_url(clinic_settings.get('whatsapp') or clinic_settings.get('phone')),
                    patient_options=options, hospital_url=url_for('hospital_workspace'),
                    ticker_items=[line.strip() for line in clinic_settings['homepage_ticker_text'].splitlines() if line.strip()],
                    patient_type_labels={option['id']: option['label'] for option in options},
                    asset_versions={filename: str((ROOT / 'static' / 'care' / filename).stat().st_mtime_ns) for filename in ('modern.css', 'new-look.css', 'new-look.js', 'app.css', 'app.js', 'public.css', 'public.js', 'booking.css', 'booking.js', 'appointment-purple.css', 'appointment-dashboard.css', 'maternity-gallery.css', 'maternity-gallery.js', 'contact-fab.css', 'contact-fab.js', 'site-footer.css', 'receipt.css', 'auth.css', 'auth.js', 'refresh.css', 'refresh.js', 'images/hospital-reception.png')},
                    today=now().date().isoformat(), slot_time=slot_time)
    @app.route('/setup', methods=['GET', 'POST'])
    def setup():
        if db().execute("SELECT 1 FROM users WHERE role='admin'").fetchone() or HospitalAdmin.objects.exists():
            return redirect(url_for('login'))
        if request.method == 'POST':
            try:
                name, addr, pw = text('name', 100), email(), password()
                db().execute('BEGIN IMMEDIATE')
                if db().execute("SELECT 1 FROM users WHERE role='admin'").fetchone() or HospitalAdmin.objects.exists():
                    db().rollback()
                    return redirect(url_for('login'))
                cur = db().execute("INSERT INTO users(name,email,password_hash,role) VALUES (?,?,?,'admin')", (name, addr, pw))
                db().commit()
                reset_login(cur.lastrowid)
                return redirect(url_for('dashboard'))
            except (ValueError, IntegrityError) as e:
                db().rollback()
                flash(str(e) if isinstance(e, ValueError) else 'That email already exists.', 'error')
        return render_template('auth.html', mode='setup')
    @app.route('/register', methods=['GET', 'POST'])
    def register():
        if request.method == 'POST':
            # Limit automated account creation: 20 sign-up attempts per address per hour.
            key = 'register:' + (request.remote_addr or 'local')
            limit = db().execute('SELECT * FROM login_attempts WHERE key=?', (key,)).fetchone()
            if limit and limit['count'] >= 20 and limit['until'] > time.time():
                flash('Too many sign-up attempts. Please try again in an hour.', 'error')
                return render_template('auth.html', mode='register'), 429
            count = limit['count'] + 1 if limit and limit['until'] > time.time() else 1
            db().execute('INSERT OR REPLACE INTO login_attempts VALUES (?,?,?)', (key, count, time.time() + 3600))
            db().commit()
            try:
                name, addr, pw = text('name', 100), email(), password()
                cur = db().execute("INSERT INTO users(name,email,password_hash,role) VALUES (?,?,?,'patient')", (name, addr, pw))
                db().commit()
                reset_login(cur.lastrowid)
                flash('Your account is ready. Choose a doctor to book your visit.', 'success')
                return redirect(url_for('doctors_public'))
            except (ValueError, IntegrityError) as e:
                db().rollback()
                flash(str(e) if isinstance(e, ValueError) else 'This email is already registered. Please sign in.', 'error')
        return render_template('auth.html', mode='register')
    @app.route('/login', methods=['GET', 'POST'])
    def login():
        login_workspace = request.form.get('workspace', request.args.get('workspace', 'appointments'))
        login_workspace = 'hospital' if login_workspace == 'hospital' else 'appointments'
        hostname = urlsplit(request.url_root).hostname
        require_turnstile = turnstile_required(hostname, request.remote_addr)
        def login_page():
            return render_template('auth.html', mode='login', login_workspace=login_workspace,
                                   turnstile_site_key=django_settings.TURNSTILE_SITE_KEY,
                                   turnstile_required=require_turnstile)
        def destination(user):
            return url_for('hospital_workspace') if login_workspace == 'hospital' and user['role'] != 'patient' else url_for('portal')
        if request.method == 'GET' and g.user:
            return redirect(destination(g.user))
        if request.method == 'POST':
            key = request.remote_addr or 'local'
            # A second, per-account bucket stops guessing one account from many addresses.
            # The typed sign-in name is stored only as a hash.
            login_name = request.form.get('email', '').strip().casefold()
            account_key = 'account:' + hashlib.sha256(login_name.encode('utf-8')).hexdigest() if login_name else None
            limit = db().execute('SELECT * FROM login_attempts WHERE key=?', (key,)).fetchone()
            account_limit = db().execute('SELECT * FROM login_attempts WHERE key=?', (account_key,)).fetchone() if account_key else None
            if ((limit and limit['count'] >= 10 and limit['until'] > time.time())
                    or (account_limit and account_limit['count'] >= ACCOUNT_LOGIN_LIMIT and account_limit['until'] > time.time())):
                flash('Too many attempts. Please try again in 15 minutes.', 'error')
                return login_page(), 429
            if require_turnstile and not verify_turnstile(request.form.get('cf-turnstile-response', ''), hostname):
                flash('Verification failed. Please complete the security check and try again.', 'error')
                return login_page(), 400
            u = db().execute('SELECT * FROM users WHERE email=? COLLATE NOCASE AND active=1', (request.form.get('email', '').strip(),)).fetchone()
            credential = account_password_hash(u['id']) if u else app.config['DUMMY_HASH']
            valid = check_password_hash(credential, request.form.get('password', '')[:129])
            linked = None
            if not valid:
                linked = authenticate_hospital_identity(request.form.get('email', '').strip(), request.form.get('password', ''))
                if linked:
                    u, valid = linked, True
            if u and valid:
                db().execute('UPDATE users SET password_hash=? WHERE id=?', (credential if not linked else u['password_hash'], u['id']))
                db().execute('DELETE FROM login_attempts WHERE key=?', (key,))
                if account_key:
                    db().execute('DELETE FROM login_attempts WHERE key=?', (account_key,))
                db().commit()
                reset_login(u['id'])
                return redirect(destination(u))
            count = limit['count'] + 1 if limit and limit['until'] > time.time() else 1
            db().execute('INSERT OR REPLACE INTO login_attempts VALUES (?,?,?)', (key, count, time.time() + 900))
            if account_key:
                account_count = account_limit['count'] + 1 if account_limit and account_limit['until'] > time.time() else 1
                db().execute('INSERT OR REPLACE INTO login_attempts VALUES (?,?,?)', (account_key, account_count, time.time() + 900))
            db().commit()
            flash('Email or password is incorrect.', 'error')
        return login_page()
    app.config['DUMMY_HASH'] = generate_password_hash(secrets.token_urlsafe(32))
    @app.post('/logout')
    def logout():
        reset_login()
        return redirect(url_for('home'))
    @app.get('/')
    def home():
        from django.templatetags.static import static
        from hospital.procedure_counts import procedure_summary
        doctors = db().execute('SELECT d.*,u.name FROM doctors d JOIN users u ON u.id=d.user_id WHERE d.active=1 AND u.active=1 ORDER BY d.id LIMIT 3').fetchall()
        counts = procedure_summary()
        return render_template('home.html', doctors=doctors,
                               procedure_counts=counts['items'] if counts['configured'] else [],
                               procedure_donut=counts['delivery_donut'],
                               procedure_delivery_total=counts['delivery_total'],
                               procedure_counts_styles=static('css/procedure-counts.css') + '?v=7',
                               procedure_count_tokens=static('css/tokens.css') + '?v=3',
                               home_hero_styles=static('css/home-hero.css') + '?v=8')
    @app.get('/portal')
    @login_required
    def portal():
        if g.user['role'] == 'patient':
            return redirect(url_for('my_appointments'))
        for p in PAGES:
            if can(p):
                return redirect(url_for(p))
        return render_template('message.html', title='Your workspace is ready.', message='Your administrator has not assigned any pages yet. Contact them to request access.')
    @app.get('/find-doctor')
    def doctors_public():
        directory = search_doctors(request.args)
        page = directory['directory_page']
        filters = dict(q=directory['query'], specialty=directory['selected_specialty'],
                       max_fee=directory['max_fee'], sort=directory['sort'])
        directory['previous_url'] = url_for('doctors_public', page=page.previous_page_number(), **filters) if page.has_previous() else ''
        directory['next_url'] = url_for('doctors_public', page=page.next_page_number(), **filters) if page.has_next() else ''
        return render_template('doctors_public.html', **directory)
    @app.route('/doctor/<int:did>', methods=['GET', 'POST'])
    def doctor_detail(did):
        if request.method == 'POST':
            choice = request.form.get('appointment_time', '')
            if not re.fullmatch(r'[0-9]{1,10}:[0-9]{1,3}', choice):
                flash('Choose an available appointment time.', 'error')
                return booking_page(did, request.form.get('patient_type', ''))
            sid, chosen_slot = map(int, choice.split(':'))
            if schedule_row(sid)['doctor_id'] != did:
                abort(400, 'Choose a session for this doctor.')
            return book(sid, chosen_slot)
        return booking_page(did, request.args.get('patient_type', ''), request.args.get('date', ''), request.args.get('month', ''))

    def booking_page(did, patient_type, selected_date='', month=''):
        booking_doctors = db().execute('SELECT d.*,u.name FROM doctors d JOIN users u ON u.id=d.user_id WHERE d.active=1 AND u.active=1 ORDER BY u.name').fetchall()
        d = next((doctor for doctor in booking_doctors if doctor['id'] == did), None)
        if not d:
            abort(404)
        ensure_routines(db(), now().date(), did)
        if patient_type and patient_type not in PATIENT_TYPE_SHIFTS:
            abort(400, 'Choose a valid patient type.')
        schedules = db().execute("SELECT s.*,l.max_patients daily_limit,(SELECT COUNT(*) FROM appointments a WHERE a.schedule_id=s.id AND a.status!='cancelled') session_booked,(SELECT COUNT(*) FROM appointments a JOIN schedules other ON other.id=a.schedule_id WHERE other.doctor_id=s.doctor_id AND other.date=s.date AND (other.start_time<'12:00')=(s.start_time<'12:00') AND a.status!='cancelled') daily_booked FROM schedules s LEFT JOIN doctor_day_limits l ON l.doctor_id=s.doctor_id AND l.date=s.date AND l.shift=CASE WHEN s.start_time<'12:00' THEN 'morning' ELSE 'evening' END WHERE s.doctor_id=? AND s.date>=? ORDER BY s.date,s.start_time", (did, now().date().isoformat())).fetchall()
        schedules = include_registrations(schedules)
        if patient_type:
            schedules = [s for s in schedules if shift_label(s['start_time']).lower() == PATIENT_TYPE_SHIFTS[patient_type]]
        occupied = {}
        for row in db().execute("SELECT a.schedule_id,a.slot FROM appointments a JOIN schedules s ON s.id=a.schedule_id WHERE s.doctor_id=? AND s.date>=? AND a.status!='cancelled'", (did, now().date().isoformat())):
            occupied.setdefault(row['schedule_id'], set()).add(row['slot'])
        current_time = now()
        sessions = [(s, available(s, occupied.get(s['id'], set()), current_time) if s['active'] else []) for s in schedules]
        next_visit = next(((s, slots[0]) for s, slots in sessions if slots), None)
        appointment_calendar = build_calendar(sessions, now(), selected_date, month)
        shown = [(s, slots) for s, slots in sessions if s['date'] == appointment_calendar['selected_date'] and s['active']]
        if appointment_calendar['selection']['status'] in ('invalid', 'pending'):
            shown = []
        shift_availability = None
        if patient_type and shown:
            first = shown[0][0]
            booked = first['daily_booked']
            # Include existing bookings in paused sessions, plus active session capacity.
            capacity = booked + sum(s['capacity'] - s['session_booked'] for s, slots in shown)
            maximum = min(capacity, first['daily_limit']) if first['daily_limit'] is not None else capacity
            shift_availability = {'maximum': maximum, 'booked': booked,
                                  'free': min(appointment_calendar['selection']['places'], max(0, maximum - booked))}
        return render_template('doctor_detail.html', doctor=d, booking_doctors=booking_doctors, schedules=shown, next_visit=next_visit,
                               appointment_calendar=appointment_calendar, patient_type=patient_type,
                               schedule_versions={s['id']: session_version(s, d) for s, slots in shown},
                               shift_availability=shift_availability,
                               hide_header=True, admin_booking=booking_for_patient())
    @app.route('/book/<int:sid>', methods=['GET', 'POST'])
    def book(sid, chosen_slot=None):
        admin_booking = booking_for_patient()
        if g.user and g.user['role'] != 'patient' and not admin_booking:
            abort(403)
        s = schedule_row(sid)
        if not s['active'] or not s['doctor_active'] or not s['user_active']:
            abort(404)
        patient_type = request.form.get('patient_type', '') if request.method == 'POST' else request.args.get('patient_type', '')
        if request.method == 'GET' and patient_type:
            if patient_type not in PATIENT_TYPE_SHIFTS:
                abort(400, 'Choose a valid patient type.')
            if PATIENT_TYPE_SHIFTS[patient_type] != shift_label(s['start_time']).lower():
                flash('This patient type uses a different session. Choose an available date below.', 'error')
                return redirect(url_for('doctor_detail', did=s['doctor_id'], patient_type=patient_type))
        if request.method == 'GET':
            return redirect(url_for('doctor_detail', did=s['doctor_id'], patient_type=patient_type,
                                    date=s['date'], schedule_id=sid, slot=request.args.get('slot', 'auto')))
        if request.method == 'POST':
            try:
                if patient_type not in PATIENT_TYPE_SHIFTS:
                    raise ValueError('Choose the patient type before confirming the appointment.')
                if PATIENT_TYPE_SHIFTS[patient_type] != shift_label(s['start_time']).lower():
                    raise ValueError('Infertility appointments use the evening session. Pregnant patients use the morning session. Please choose the matching session.')
                name = ' '.join(text('patient_name', 100).split())
                phone = normalize_phone(text('phone', 25))
                reason = text('reason', 500, False)
                blood_group = request.form.get('blood_group', '')
                if blood_group not in ('', 'unknown', 'A+', 'A-', 'B+', 'B-', 'AB+', 'AB-', 'O+', 'O-'):
                    raise ValueError('Choose a valid blood group.')
                gender = request.form.get('gender', '')
                if gender not in ('', 'female', 'male', 'other', 'undisclosed'):
                    raise ValueError('Choose a valid gender.')
                patient_status = request.form.get('patient_status', '')
                if patient_status not in ('new', 'returning'):
                    raise ValueError('Choose whether the patient is new or returning.')
                age = number('age', 0, 120)
                address = text('patient_address', 500)
                automatic_slot = chosen_slot is None and request.form.get('slot') == 'auto'
                slot = chosen_slot if chosen_slot is not None else (None if automatic_slot else number('slot', 0, s['capacity'] - 1))
                choice = request.form.get('appointment_time', '')
                if choice and choice != f'{sid}:{slot}':
                    raise ValueError('The selected appointment time does not match this session. Choose the time again.')
                submitted_schedule = request.form.get('schedule_id', '')
                if submitted_schedule and submitted_schedule != str(sid):
                    raise ValueError('The selected appointment session changed. Choose the time again.')
                patient_id = g.user['id'] if g.user and not admin_booking else None
                guest_key = secrets.token_urlsafe(32) if admin_booking else (None if g.user else session.get('guest_key') or secrets.token_urlsafe(32))
                db().execute('BEGIN IMMEDIATE')
                s = schedule_row(sid)
                shown_version = request.form.get(f'session_version_{sid}', '')
                if shown_version and (not re.fullmatch(r'[a-f0-9]{64}', shown_version)
                                      or not secrets.compare_digest(shown_version, session_version(s))):
                    raise ValueError('The session time, location or consultation fee changed. Review the updated appointment before confirming again.')
                if PATIENT_TYPE_SHIFTS[patient_type] != shift_label(s['start_time']).lower():
                    raise ValueError('The session changed. Please choose a matching appointment session again.')
                daily = day_status(s['doctor_id'], s['date'], s['start_time'])
                if daily and daily['booked'] >= daily['max_patients']:
                    raise ValueError('This doctor has reached the patient limit for this shift. Please choose another date.')
                free_slots = available(s)
                if automatic_slot and free_slots:
                    slot = free_slots[0]['index']
                if not s['active'] or not s['doctor_active'] or not s['user_active'] or slot not in {v['index'] for v in free_slots}:
                    raise ValueError('That time is no longer available. Please choose another time.')
                if patient_id is not None and db().execute("SELECT 1 FROM appointments WHERE patient_id=? AND schedule_id=? AND status!='cancelled'", (patient_id, sid)).fetchone():
                    raise ValueError('You already have an appointment in this session. Check My appointments.')
                aliases = phone_aliases(phone)
                duplicates = db().execute("SELECT patient_name FROM appointments WHERE schedule_id=? AND phone IN (" + ','.join('?' for _ in aliases) + ") AND status!='cancelled'", (sid, *aliases)).fetchall()
                if any(patient_identity(row['patient_name']) == patient_identity(name) for row in duplicates):
                    raise ValueError('An appointment for these patient details is already booked in this session.')
                serial = next_daily_serial(s['date'])
                cur = db().execute('INSERT INTO appointments(token,patient_id,guest_key,schedule_id,serial,slot,patient_name,phone,age,patient_address,reason,fee,doctor_name,specialty,location) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)',
                                   (secrets.token_urlsafe(32), patient_id, guest_key, sid, serial, slot, name, phone, age, address, reason, s['fee'], s['doctor_name'], s['specialty'], s['location']))
                db().execute('INSERT INTO appointment_details(appointment_id,patient_type,patient_status,booked_by_user_id,blood_group,gender) VALUES (?,?,?,?,?,?)',
                             (cur.lastrowid, patient_type, patient_status, g.user['id'] if g.user else None, blood_group, gender))
                audit(f'Booked appointment #{cur.lastrowid}, serial {serial}')
                db().commit()
                if guest_key and not admin_booking:
                    session['guest_key'] = guest_key
                    session.permanent = True
                flash('Appointment confirmed. Your receipt is ready.', 'success')
                return redirect(url_for('receipt', aid=cur.lastrowid))
            except (ValueError, IntegrityError) as e:
                db().rollback()
                flash(str(e) if isinstance(e, ValueError) else 'That time was just booked. Please choose another available time.', 'error')
        return booking_page(s['doctor_id'], patient_type if patient_type in PATIENT_TYPE_SHIFTS else '', s['date'])
    @app.get('/my-appointments')
    def my_appointments():
        if not g.user and not session.get('guest_key'):
            return redirect(url_for('doctors_public'))
        patient_id = g.user['id'] if g.user else None
        rows = db().execute('SELECT a.*,s.date,s.start_time,s.interval FROM appointments a JOIN schedules s ON s.id=a.schedule_id WHERE patient_id=? OR guest_key=? ORDER BY s.date DESC,a.id DESC', (patient_id, session.get('guest_key'))).fetchall()
        return render_template('my_appointments.html', appointments=rows, local_now=now())
    @app.post('/appointment/<int:aid>/cancel')
    def cancel(aid):
        db().execute('BEGIN IMMEDIATE')
        a = appointment(aid)
        if not owns_appointment(a):
            abort(403)
        if a['status'] != 'booked' or slot_time(a, a['slot']) <= now():
            flash('This appointment can no longer be cancelled online. Contact the clinic.', 'error')
        else:
            cur = db().execute("UPDATE appointments SET status='cancelled' WHERE id=? AND status='booked'", (aid,))
            if cur.rowcount:
                audit(f'Patient cancelled appointment #{aid}')
                db().commit()
                flash('Appointment cancelled. The time is available for another patient.', 'success')
        return redirect(url_for('my_appointments'))
    @app.get('/receipt/<int:aid>')
    def receipt(aid):
        a = appointment(aid)
        denied = receipt_access(a)
        if denied is not None:
            return denied
        return render_template('receipt.html', a=a, qr=qr_data(a), standalone=False, receipt_owner=owns_appointment(a), local_now=now())
    @app.get('/receipt/<int:aid>/calendar')
    def appointment_calendar_download(aid):
        a = appointment(aid)
        denied = receipt_access(a)
        if denied is not None:
            return denied
        starts_at = slot_time(a, a['slot'])
        if a['status'] != 'booked' or starts_at <= now():
            abort(409, 'Calendar downloads are available for upcoming confirmed appointments only.')
        clinic = dict(db().execute("SELECT key,value FROM settings WHERE key IN ('clinic_name','address','phone')").fetchall())
        content = appointment_ical(a, starts_at.replace(tzinfo=LOCAL_TZ), clinic)
        return send_file(io.BytesIO(content), mimetype='text/calendar; charset=utf-8',
                         as_attachment=True, download_name=f'Appointment-{aid}.ics')
    @app.get('/receipt/<int:aid>/download')
    def receipt_download(aid):
        a = appointment(aid)
        denied = receipt_access(a)
        if denied is not None:
            return denied
        css = (ROOT / 'static' / 'care' / 'app.css').read_text(encoding='utf-8') + '\n' + (ROOT / 'static' / 'care' / 'receipt.css').read_text(encoding='utf-8')
        for font in ('display', 'inter', 'mono'):
            fontfile = ROOT / 'static' / 'care' / 'fonts' / f'{font}.woff2'
            if fontfile.exists():
                css = css.replace(f'fonts/{font}.woff2', 'data:font/woff2;base64,' + base64.b64encode(fontfile.read_bytes()).decode())
        from django.conf import settings
        inline_logo = 'data:image/png;base64,' + base64.b64encode((settings.BASE_DIR / 'assets' / 'logo.png').read_bytes()).decode()
        html = render_template('receipt.html', a=a, qr=qr_data(a), standalone=True, inline_css=css, inline_logo=inline_logo)
        return send_file(io.BytesIO(html.content), mimetype='text/html', as_attachment=True, download_name=f'Care-Receipt-{aid}.html')
    @app.get('/verify/<token>')
    def verify(token):
        a = db().execute('SELECT a.serial,a.status,a.doctor_name,s.date,s.start_time,s.interval,a.slot FROM appointments a JOIN schedules s ON s.id=a.schedule_id WHERE token=?', (token,)).fetchone()
        if not a:
            abort(404)
        return render_template('verify.html', a=a)
    @app.get('/workspace')
    @permission('dashboard')
    def dashboard():
        scope, params = '', []
        if g.user['role'] == 'doctor':
            scope = ' AND d.user_id=?'
            params = [g.user['id']]
        rows = db().execute('SELECT a.*,s.date,s.start_time,s.interval,u.name current_doctor FROM appointments a JOIN schedules s ON s.id=a.schedule_id JOIN doctors d ON d.id=s.doctor_id JOIN users u ON u.id=d.user_id WHERE s.date=?' + scope + ' ORDER BY a.serial', [now().date().isoformat()] + params).fetchall()
        counts = {status: sum(a['status'] == status for a in rows) for status in ('booked', 'serving', 'completed', 'cancelled')}
        return render_template('dashboard.html', appointments=rows, counts=counts)
    @app.route('/workspace/appointments', methods=['GET', 'POST'])
    @permission('appointments')
    def appointments():
        if request.method == 'POST':
            try:
                aid = number('id', 1, 2147483647)
                db().execute('BEGIN IMMEDIATE')
                a = appointment(aid)
                doctor_scope(schedule_row(a['schedule_id'])['doctor_id'])
                action = request.form.get('action')
                if action == 'serial':
                    if g.user['role'] == 'doctor':
                        abort(403)
                    serial = number('serial', 1, 10000)
                    other = db().execute('SELECT id FROM appointments WHERE schedule_id=? AND serial=? AND id!=?', (a['schedule_id'], serial, aid)).fetchone()
                    if other:
                        temporary = db().execute('SELECT MAX(serial)+1 FROM appointments WHERE schedule_id=?', (a['schedule_id'],)).fetchone()[0]
                        db().execute('UPDATE appointments SET serial=? WHERE id=?', (temporary, aid))
                        db().execute('UPDATE appointments SET serial=? WHERE id=?', (a['serial'], other['id']))
                    db().execute('UPDATE appointments SET serial=? WHERE id=?', (serial, aid))
                    audit(f'Changed serial of appointment #{aid} to {serial}' + (f'; swapped with #{other["id"]}' if other else ''))
                elif action == 'status':
                    status = request.form.get('status')
                    allowed = {'booked': ('serving', 'cancelled', 'no-show'), 'serving': ('completed', 'booked', 'no-show')}
                    if status not in allowed.get(a['status'], ()):
                        raise ValueError('That status change is not allowed. Refresh the queue.')
                    if status != 'cancelled' and a['date'] != now().date().isoformat():
                        raise ValueError('Queue actions are available on the appointment date.')
                    if status == 'serving' and db().execute("SELECT 1 FROM appointments WHERE schedule_id=? AND status='serving'", (a['schedule_id'],)).fetchone():
                        raise ValueError('Complete the patient currently being served first.')
                    db().execute('UPDATE appointments SET status=? WHERE id=?', (status, aid))
                    audit(f'Appointment #{aid} status → {status}')
                else:
                    raise ValueError('Unknown action.')
                db().commit()
                flash('Appointment updated.', 'success')
            except (ValueError, IntegrityError) as e:
                db().rollback()
                flash(str(e) if isinstance(e, ValueError) else 'The queue changed. Refresh and try again.', 'error')
            return redirect(url_for('appointments', date=request.form.get('filter_date', now().date().isoformat()), doctor=request.form.get('filter_doctor', '')))
        day = request.args.get('date', now().date().isoformat())
        try:
            datetime.strptime(day, '%Y-%m-%d')
        except ValueError:
            day = now().date().isoformat()
        doctor_id = query_id('doctor')
        doctor = str(doctor_id) if doctor_id is not None else ''
        sql = 'SELECT a.*,s.date,s.start_time,s.interval,d.id doctor_id,ad.patient_status FROM appointments a LEFT JOIN appointment_details ad ON ad.appointment_id=a.id JOIN schedules s ON s.id=a.schedule_id JOIN doctors d ON d.id=s.doctor_id WHERE s.date=?'
        params: list[str | int] = [day]
        if doctor_id is not None:
            sql += ' AND d.id=?'
            params.append(doctor_id)
        if g.user['role'] == 'doctor':
            sql += ' AND d.user_id=?'
            params.append(g.user['id'])
        rows = db().execute(sql + ' ORDER BY a.schedule_id,a.serial', params).fetchall()
        return render_template('appointments.html', appointments=rows, day=day, selected_doctor=doctor,
                               doctors=db().execute('SELECT d.id,u.name FROM doctors d JOIN users u ON u.id=d.user_id').fetchall())
    @app.route('/workspace/schedules', methods=['GET', 'POST'])
    @permission('schedules')
    def schedules():
        if request.method == 'POST':
            try:
                db().execute('BEGIN IMMEDIATE')
                if request.form.get('action') == 'routine_shifts':
                    did = number('doctor_id', 1, 2147483647)
                    doctor_scope(did)
                    if not db().execute('SELECT 1 FROM doctors d JOIN users u ON u.id=d.user_id WHERE d.id=? AND d.active=1 AND u.active=1', (did,)).fetchone():
                        raise ValueError('Choose an active doctor.')
                    selected = request.form.getlist('weekdays')
                    if not selected or any(value not in tuple(str(n) for n in range(7)) for value in selected):
                        raise ValueError('Choose at least one valid weekday.')
                    shifts = [(name, text(name+'_start_time', 5), text(name+'_end_time', 5))
                              for name in ('morning', 'evening') if request.form.get(name+'_enabled') == '1']
                    routine_ids, created, skipped = create_shift_routines(db(), did, sorted({int(value) for value in selected}),
                                                                         text('start_date', 10), text('end_date', 10, False), shifts,
                                                                         {name: number('patient_limit' if name+'_patient_limit' not in request.form and 'patient_limit' in request.form else name+'_patient_limit', 1, 200) for name, _, _ in shifts}, text('location', 200), now().date())
                    names = ' and '.join(name.title() for name, _, _ in shifts)
                    audit(f'Created {names} weekly routines {routine_ids}; published {created} sessions')
                    flash(f'{names} schedules saved. {created} sessions published. {skipped} overlapping dates kept unchanged. Morning and evening patient limits are separate.', 'success')
                elif request.form.get('action') == 'routine':
                    did = number('doctor_id', 1, 2147483647)
                    doctor_scope(did)
                    editing_routine = None
                    if request.form.get('routine_id'):
                        editing_routine = db().execute('SELECT * FROM schedule_routines WHERE id=?', (number('routine_id', 1, 2147483647),)).fetchone()
                        if not editing_routine:
                            abort(404)
                        doctor_scope(editing_routine['doctor_id'])
                        if did != editing_routine['doctor_id']:
                            raise ValueError('To schedule a different doctor, create a new routine.')
                    if not db().execute('SELECT 1 FROM doctors d JOIN users u ON u.id=d.user_id WHERE d.id=? AND d.active=1 AND u.active=1', (did,)).fetchone():
                        raise ValueError('Choose an active doctor.')
                    selected = request.form.getlist('weekdays')
                    if not selected or any(value not in tuple(str(n) for n in range(7)) for value in selected):
                        raise ValueError('Choose at least one valid weekday.')
                    weekdays = sorted({int(value) for value in selected})
                    first_day = text('start_date', 10)
                    last_day = text('end_date', 10, False)
                    start, end = text('start_time', 5), text('end_time', 5)
                    if not all(re.fullmatch(r'[0-9]{4}-[0-9]{2}-[0-9]{2}', value) for value in (first_day, last_day) if value) or not all(re.fullmatch(r'[0-9]{2}:[0-9]{2}', value) for value in (start, end)):
                        raise ValueError('Choose a valid date using the calendar and times in HH:MM format.')
                    first = datetime.strptime(first_day, '%Y-%m-%d').date()
                    last = datetime.strptime(last_day, '%Y-%m-%d').date() if last_day else None
                    if (first < now().date() and (not editing_routine or first_day != editing_routine['start_date'])) or (last and last < first):
                        raise ValueError('Choose today or a future start date, with an end date on or after it.')
                    if last and not any((first + timedelta(days=n)).weekday() in weekdays for n in range(min(7, (last-first).days+1))):
                        raise ValueError('The date range must include one of your selected weekdays.')
                    first_time = datetime.strptime(start, '%H:%M')
                    last_time = datetime.strptime(end, '%H:%M')
                    maximum = number('patient_limit', 1, 200)
                    planned_interval, planned_capacity = plan_session(start, end, maximum)
                    if 'interval' in request.form:
                        interval = number('interval', 5, 120)
                        capacity = int((last_time-first_time).total_seconds() // (interval*60))
                    else:
                        interval, capacity = planned_interval, planned_capacity
                    if not 1 <= capacity <= 200:
                        raise ValueError('Choose hours with 1–200 full appointment slots, ending after they start.')
                    location = text('location', 200)
                    others = db().execute('SELECT * FROM schedule_routines WHERE doctor_id=? AND active=1 AND start_time<? AND end_time>? AND id!=?', (did, end, start, editing_routine['id'] if editing_routine else -1)).fetchall()
                    for other in others:
                        overlap_start = max(first_day, other['start_date'])
                        overlap_end = min(last_day or '9999-12-31', other['end_date'] or '9999-12-31')
                        common_days = set(weekdays).intersection(json.loads(other['weekdays']))
                        if common_days and overlap_start <= overlap_end:
                            overlap_date = datetime.strptime(overlap_start, '%Y-%m-%d').date()
                            span = min(7, (datetime.strptime(overlap_end, '%Y-%m-%d').date()-overlap_date).days+1)
                            if any((overlap_date+timedelta(days=n)).weekday() in common_days for n in range(span)):
                                raise ValueError('This routine overlaps an active weekly routine for this doctor.')
                    values = (did, json.dumps(weekdays), first_day, last_day or None, start, end, interval, capacity, maximum, location)
                    if editing_routine:
                        # Rebuild only ordinary empty dates; receipts and holiday pauses are exceptions.
                        empty_dates = db().execute('SELECT s.id,rs.date FROM schedules s JOIN routine_sessions rs ON rs.schedule_id=s.id WHERE rs.routine_id=? AND s.date>=? AND (s.active=1 OR rs.paused_by_routine=1) AND NOT EXISTS (SELECT 1 FROM appointments WHERE schedule_id=s.id)',
                                                  (editing_routine['id'], now().date().isoformat())).fetchall()
                        for empty in empty_dates:
                            db().execute('UPDATE doctor_day_limits SET max_patients=? WHERE doctor_id=? AND date=? AND shift=? AND max_patients=? AND NOT EXISTS (SELECT 1 FROM appointments a JOIN schedules s ON s.id=a.schedule_id WHERE s.doctor_id=? AND s.date=? AND CASE WHEN s.start_time<\'12:00\' THEN \'morning\' ELSE \'evening\' END=? AND a.status!=\'cancelled\' GROUP BY s.doctor_id,s.date HAVING COUNT(*)>?)',
                                         (maximum, did, empty['date'], shift_label(start).lower(), editing_routine['max_patients'], did, empty['date'], shift_label(start).lower(), maximum))
                            db().execute('DELETE FROM routine_sessions WHERE schedule_id=?', (empty['id'],))
                            db().execute('DELETE FROM schedules WHERE id=?', (empty['id'],))
                        db().execute('UPDATE schedule_routines SET doctor_id=?,weekdays=?,start_date=?,end_date=?,start_time=?,end_time=?,interval=?,capacity=?,max_patients=?,location=?,generated_until=NULL WHERE id=?', values+(editing_routine['id'],))
                        routine_id = editing_routine['id']
                    else:
                        cur = db().execute('INSERT INTO schedule_routines(doctor_id,weekdays,start_date,end_date,start_time,end_time,interval,capacity,max_patients,location) VALUES (?,?,?,?,?,?,?,?,?,?)', values)
                        routine_id = cur.lastrowid
                    created, skipped = publish_routines(db(), now().date(), did)
                    audit(f'Saved weekly routine #{routine_id}; published {created} sessions; kept {skipped} overlapping dates unchanged')
                    flash(f'Weekly routine saved. {created} sessions published. {skipped} overlapping dates kept unchanged. Future dates will be added automatically.', 'success')
                elif request.form.get('action') == 'routine_delete':
                    routine = db().execute('SELECT * FROM schedule_routines WHERE id=?', (number('id', 1, 2147483647),)).fetchone()
                    if not routine:
                        abort(404)
                    doctor_scope(routine['doctor_id'])
                    removed, preserved = delete_routine(db(), routine, now().date())
                    audit(f'Deleted weekly routine #{routine["id"]}; removed {removed} empty future sessions; preserved {preserved} sessions with receipts')
                    flash('Weekly routine deleted. Empty future sessions removed; existing appointments and receipts kept, with new bookings paused.', 'success')
                elif request.form.get('action') == 'routine_toggle':
                    routine = db().execute('SELECT * FROM schedule_routines WHERE id=?', (number('id', 1, 2147483647),)).fetchone()
                    if not routine:
                        abort(404)
                    doctor_scope(routine['doctor_id'])
                    if not routine['active']:
                        others = db().execute('SELECT * FROM schedule_routines WHERE doctor_id=? AND active=1 AND start_time<? AND end_time>?',
                                              (routine['doctor_id'], routine['end_time'], routine['start_time'])).fetchall()
                        for other in others:
                            first = max(routine['start_date'], other['start_date'], now().date().isoformat())
                            last = min(routine['end_date'] or '9999-12-31', other['end_date'] or '9999-12-31')
                            common = set(json.loads(routine['weekdays'])).intersection(json.loads(other['weekdays']))
                            if first <= last and common:
                                first_date = datetime.strptime(first, '%Y-%m-%d').date()
                                span = min(7, (datetime.strptime(last, '%Y-%m-%d').date()-first_date).days+1)
                                if any((first_date+timedelta(days=n)).weekday() in common for n in range(span)):
                                    raise ValueError('Pause the overlapping weekly routine before resuming this one.')
                    db().execute('UPDATE schedule_routines SET active=1-active WHERE id=?', (routine['id'],))
                    future = (routine['id'], now().date().isoformat())
                    if routine['active']:
                        db().execute('UPDATE routine_sessions SET paused_by_routine=1 WHERE routine_id=? AND date>=? AND schedule_id IN (SELECT id FROM schedules WHERE active=1)', future)
                        db().execute('UPDATE schedules SET active=0 WHERE id IN (SELECT schedule_id FROM routine_sessions WHERE routine_id=? AND date>=? AND paused_by_routine=1)', future)
                    else:
                        db().execute('UPDATE schedules SET active=1 WHERE id IN (SELECT schedule_id FROM routine_sessions WHERE routine_id=? AND date>=? AND paused_by_routine=1)', future)
                        db().execute('UPDATE routine_sessions SET paused_by_routine=0 WHERE routine_id=? AND date>=?', future)
                        db().execute('UPDATE schedule_routines SET generated_until=NULL WHERE id=?', (routine['id'],))
                        publish_routines(db(), now().date(), routine['doctor_id'])
                    audit(f'Toggled weekly routine #{routine["id"]}')
                elif request.form.get('action') == 'day_pause':
                    did = number('doctor_id', 1, 2147483647)
                    doctor_scope(did)
                    day = text('date', 10)
                    if not re.fullmatch(r'[0-9]{4}-[0-9]{2}-[0-9]{2}', day) or datetime.strptime(day, '%Y-%m-%d').date() < now().date():
                        raise ValueError('Choose today or a future date for the day off.')
                    affected = db().execute('SELECT id FROM schedules WHERE doctor_id=? AND date=?', (did, day)).fetchall()
                    if not affected:
                        raise ValueError('There are no published sessions for this doctor on that date.')
                    for scheduled in affected:
                        db().execute('UPDATE routine_sessions SET paused_by_routine=0 WHERE schedule_id=?', (scheduled['id'],))
                    db().execute('UPDATE schedules SET active=0 WHERE doctor_id=? AND date=?', (did, day))
                    audit(f'Paused all sessions for doctor #{did} on {day}')
                    flash(f'Day off saved for {format_date(day)}. Existing appointments remain valid; contact booked patients if their visit must change.', 'success')
                elif request.form.get('action') == 'toggle':
                    s = schedule_row(number('id', 1, 2147483647))
                    doctor_scope(s['doctor_id'])
                    db().execute('UPDATE routine_sessions SET paused_by_routine=0 WHERE schedule_id=?', (s['id'],))
                    db().execute('UPDATE schedules SET active=1-active WHERE id=?', (s['id'],))
                    audit(f'Toggled booking availability of schedule #{s["id"]}')
                elif request.form.get('action') == 'limit':
                    s = schedule_row(number('id', 1, 2147483647))
                    doctor_scope(s['doctor_id'])
                    if s['date'] < now().date().isoformat():
                        raise ValueError('Daily patient limits can only be changed for today or a future date.')
                    maximum = number('patient_limit', 1, 200)
                    set_day_limit(s['doctor_id'], s['date'], maximum, s['start_time'])
                    audit(f'Set doctor #{s["doctor_id"]} daily patient limit to {maximum} on {s["date"]}')
                else:
                    did = number('doctor_id', 1, 2147483647)
                    doctor_scope(did)
                    editing = request.form.get('id', '')
                    existing = None
                    if editing:
                        existing = schedule_row(number('id', 1, 2147483647))
                        doctor_scope(existing['doctor_id'])
                        if db().execute('SELECT 1 FROM appointments WHERE schedule_id=?', (existing['id'],)).fetchone():
                            raise ValueError('Sessions with receipts cannot be edited. Pause bookings and publish a new session instead.')
                    if not db().execute('SELECT 1 FROM doctors d JOIN users u ON u.id=d.user_id WHERE d.id=? AND d.active=1 AND u.active=1', (did,)).fetchone():
                        raise ValueError('Choose an active doctor.')
                    day, start, end = text('date', 10), text('start_time', 5), text('end_time', 5)
                    if not re.fullmatch(r'[0-9]{4}-[0-9]{2}-[0-9]{2}', day) or not all(
                        re.fullmatch(r'[0-9]{2}:[0-9]{2}', value) for value in (start, end)
                    ):
                        raise ValueError('Choose a valid date using the calendar and times in HH:MM format.')
                    first = datetime.strptime(day + ' ' + start, '%Y-%m-%d %H:%M')
                    last = datetime.strptime(day + ' ' + end, '%Y-%m-%d %H:%M')
                    maximum = number('patient_limit', 1, 200)
                    planned_interval, planned_capacity = plan_session(start, end, maximum)
                    if 'interval' in request.form:
                        interval = number('interval', 5, 120)
                        capacity = int((last - first).total_seconds() // (interval * 60))
                    else:
                        interval, capacity = planned_interval, planned_capacity
                    if first <= now() or not 1 <= capacity <= 200:
                        raise ValueError('Choose a future session with 1–200 full appointment slots, ending after it starts.')
                    if db().execute('SELECT 1 FROM schedules WHERE doctor_id=? AND date=? AND start_time<? AND end_time>? AND id!=?', (did, day, end, start, int(editing) if editing else -1)).fetchone():
                        raise ValueError('This session overlaps another schedule for this doctor.')
                    set_day_limit(did, day, maximum, start)
                    values = (did, day, start, end, interval, capacity, text('location', 200))
                    if editing:
                        db().execute('UPDATE schedules SET doctor_id=?,date=?,start_time=?,end_time=?,interval=?,capacity=?,location=? WHERE id=?', values + (int(editing),))
                        audit(f'Edited schedule #{editing}')
                    else:
                        cur = db().execute('INSERT INTO schedules(doctor_id,date,start_time,end_time,interval,capacity,location) VALUES (?,?,?,?,?,?,?)', values)
                        audit(f'Created schedule #{cur.lastrowid}')
                db().commit()
                if request.form.get('action') not in ('routine', 'routine_shifts', 'routine_delete', 'day_pause'):
                    flash('Schedule updated. Pausing bookings keeps existing appointments valid.', 'success')
            except (ValueError, IntegrityError) as e:
                db().rollback()
                flash(str(e) if isinstance(e, ValueError) else 'Could not save schedule.', 'error')
            return redirect(url_for('schedules'))
        scope = ' WHERE d.user_id=?' if g.user['role'] == 'doctor' else ''
        params = [g.user['id']] if scope else []
        own = db().execute('SELECT id FROM doctors WHERE user_id=?', (g.user['id'],)).fetchone() if scope else None
        ensure_routines(db(), now().date(), own['id'] if own else None)
        docs = db().execute('SELECT d.id,u.name FROM doctors d JOIN users u ON u.id=d.user_id' + (scope + ' AND' if scope else ' WHERE') + ' d.active=1 AND u.active=1', params).fetchall()
        selected_doctor = query_id('doctor')
        if selected_doctor is not None:
            doctor_scope(selected_doctor)
        selected_date = request.args.get('date', '')
        if selected_date:
            try:
                if not re.fullmatch(r'[0-9]{4}-[0-9]{2}-[0-9]{2}', selected_date):
                    raise ValueError('Invalid date')
                datetime.strptime(selected_date, '%Y-%m-%d')
            except ValueError:
                selected_date = ''
        predicates, row_params = [], []
        if scope:
            predicates.append('d.user_id=?')
            row_params.append(g.user['id'])
        if selected_doctor is not None:
            predicates.append('d.id=?')
            row_params.append(selected_doctor)
        routine_scope = ' WHERE '+' AND '.join(predicates) if predicates else ''
        routine_params = list(row_params)
        if selected_date:
            predicates.append('s.date=?')
            row_params.append(selected_date)
        elif request.args.get('history') != '1':
            predicates.append('s.date>=?')
            row_params.append(now().date().isoformat())
        row_scope = ' WHERE '+' AND '.join(predicates) if predicates else ''
        rows = db().execute("SELECT s.*,u.name doctor_name,l.max_patients daily_limit,(SELECT COUNT(*) FROM appointments a WHERE a.schedule_id=s.id) receipts,(SELECT COUNT(*) FROM appointments a WHERE a.schedule_id=s.id AND a.status!='cancelled') booked,(SELECT COUNT(*) FROM appointments a JOIN schedules other ON other.id=a.schedule_id WHERE other.doctor_id=s.doctor_id AND other.date=s.date AND (other.start_time<'12:00')=(s.start_time<'12:00') AND a.status!='cancelled') daily_booked FROM schedules s JOIN doctors d ON d.id=s.doctor_id JOIN users u ON u.id=d.user_id LEFT JOIN doctor_day_limits l ON l.doctor_id=s.doctor_id AND l.date=s.date AND l.shift=CASE WHEN s.start_time<'12:00' THEN 'morning' ELSE 'evening' END" + row_scope + ' ORDER BY s.date,s.start_time', row_params).fetchall()
        edit = None
        edit_id = query_id('edit')
        if edit_id is not None:
            edit = schedule_row(edit_id)
            doctor_scope(edit['doctor_id'])
        limits = db().execute('SELECT l.* FROM doctor_day_limits l JOIN doctors d ON d.id=l.doctor_id' + scope, params).fetchall()
        routines = db().execute('SELECT r.*,u.name doctor_name FROM schedule_routines r JOIN doctors d ON d.id=r.doctor_id JOIN users u ON u.id=d.user_id' + routine_scope + ' ORDER BY u.name,r.id DESC', routine_params).fetchall()
        routine_edit = None
        routine_edit_id = query_id('routine_edit')
        if routine_edit_id is not None:
            routine_edit = db().execute('SELECT * FROM schedule_routines WHERE id=?', (routine_edit_id,)).fetchone()
            if not routine_edit:
                abort(404)
            doctor_scope(routine_edit['doctor_id'])
        rows = include_registrations(rows, session_count='booked')
        return render_template('schedules.html', schedules=rows, doctors=docs, edit=edit, day_limits=[dict(row) for row in limits],
                               routines=routines, weekdays=WEEKDAYS, routine_days=lambda r: [WEEKDAYS[n] for n in json.loads(r['weekdays'])],
                               routine_edit=routine_edit, selected_weekdays=json.loads(routine_edit['weekdays']) if routine_edit else [],
                               selected_doctor=selected_doctor, selected_date=selected_date, day_off_max=(now().date()+timedelta(days=59)).isoformat())
    @app.route('/workspace/doctors', methods=['GET', 'POST'])
    @permission('doctors')
    def doctors():
        if request.method == 'POST':
            try:
                name, addr = text('name', 100), email()
                specialty, qualification, bio = text('specialty', 100), text('qualification', 200), text('bio', 1000, False)
                fee = number('fee', 0, 100000)
                did = request.form.get('id', '')
                pw = password(required=not bool(did))
                db().execute('BEGIN IMMEDIATE')
                if did:
                    row = db().execute('SELECT * FROM doctors WHERE id=?', (did,)).fetchone()
                    if not row:
                        abort(404)
                    db().execute('UPDATE users SET name=?,email=? WHERE id=?', (name, addr, row['user_id']))
                    if pw:
                        db().execute('UPDATE users SET password_hash=? WHERE id=?', (pw, row['user_id']))
                        synchronize_password(row['user_id'])
                    db().execute('UPDATE doctors SET specialty=?,qualification=?,bio=?,fee=?,active=? WHERE id=?', (specialty, qualification, bio, fee, int(request.form.get('active') == 'on'), did))
                else:
                    uid = db().execute("INSERT INTO users(name,email,password_hash,role) VALUES (?,?,?,'doctor')", (name, addr, pw)).lastrowid
                    did = db().execute('INSERT INTO doctors(user_id,specialty,qualification,bio,fee) VALUES (?,?,?,?,?)', (uid, specialty, qualification, bio, fee)).lastrowid
                sync_doctor_profile(did)
                audit(f'Saved doctor #{did}')
                db().commit()
                flash('Doctor profile saved.', 'success')
                return redirect(url_for('doctors'))
            except (ValueError, IntegrityError) as e:
                db().rollback()
                flash(str(e) if isinstance(e, ValueError) else 'That email belongs to another user.', 'error')
        edit = db().execute('SELECT d.*,u.name,u.email FROM doctors d JOIN users u ON u.id=d.user_id WHERE d.id=?', (request.args.get('edit', -1),)).fetchone()
        return render_template('doctors.html', doctors=db().execute('SELECT d.*,u.name,u.email FROM doctors d JOIN users u ON u.id=d.user_id ORDER BY u.name').fetchall(), edit=edit)
    @app.route('/workspace/users', methods=['GET', 'POST'])
    @permission('users')
    def users():
        # Delegated users may inspect this page but only administrators assign authority.
        if request.method == 'POST':
            if g.user['role'] != 'admin':
                abort(403)
            try:
                name, addr = text('name', 100), email()
                role = request.form.get('role')
                if role not in ('staff', 'patient', 'admin'):
                    raise ValueError('Choose staff, patient or administrator. Create doctors on the Doctors page.')
                uid = request.form.get('id', '')
                pw = password(required=not bool(uid))
                active = int(request.form.get('active') == 'on')
                perms = json.dumps([p for p in request.form.getlist('permissions') if p in PAGES]) if role == 'staff' else '[]'
                db().execute('BEGIN IMMEDIATE')
                if uid:
                    u = db().execute('SELECT * FROM users WHERE id=?', (uid,)).fetchone()
                    if not u or u['role'] == 'doctor':
                        raise ValueError('Edit doctor accounts on the Doctors page.')
                    if u['id'] == g.user['id'] and (role != 'admin' or not active):
                        raise ValueError('You cannot remove your own administrator access.')
                    if u['role'] == 'admin' and (role != 'admin' or not active) and not db().execute("SELECT 1 FROM users WHERE role='admin' AND active=1 AND id!=?", (u['id'],)).fetchone():
                        raise ValueError('Keep at least one active administrator.')
                    db().execute('UPDATE users SET name=?,email=?,role=?,permissions=?,active=? WHERE id=?', (name, addr, role, perms, active, uid))
                    reconcile_identity_role(uid)
                    if pw:
                        db().execute('UPDATE users SET password_hash=? WHERE id=?', (pw, uid))
                        synchronize_password(uid)
                else:
                    uid = db().execute('INSERT INTO users(name,email,password_hash,role,permissions,active) VALUES (?,?,?,?,?,?)', (name, addr, pw, role, perms, active)).lastrowid
                audit(f'Saved user #{uid} with role {role}')
                db().commit()
                flash('User and page permissions saved.', 'success')
                return redirect(url_for('users'))
            except (ValueError, IntegrityError) as e:
                db().rollback()
                flash(str(e) if isinstance(e, ValueError) else 'That email already belongs to a user.', 'error')
        edit = db().execute("SELECT * FROM users WHERE id=? AND role!='doctor'", (request.args.get('edit', -1),)).fetchone() if g.user['role'] == 'admin' else None
        return render_template('users.html', users=db().execute('SELECT u.id,u.name,u.email,u.role,u.permissions,u.active,d.id doctor_id FROM users u LEFT JOIN doctors d ON d.user_id=u.id ORDER BY u.id DESC').fetchall(), edit=edit, selected_permissions=json.loads(edit['permissions']) if edit else [])
    @app.route('/workspace/settings', methods=['GET', 'POST'])
    @permission('settings')
    def settings():
        if request.method == 'POST':
            try:
                if request.form.get('action') == 'homepage_ticker':
                    if g.user['role'] != 'admin':
                        abort(403)
                    value = text('homepage_ticker_text', 2000, required=False)
                    db().execute('INSERT INTO settings(key,value) VALUES (?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value',
                                 ('homepage_ticker_text', value))
                    values = {}
                elif request.form.get('action') == 'faq':
                    if g.user['role'] != 'admin':
                        abort(403)
                    questions = request.form.getlist('faq_question')
                    answers = request.form.getlist('faq_answer')
                    removed = set(request.form.getlist('faq_remove'))
                    items = []
                    for index, (question, answer) in enumerate(zip(questions, answers)):
                        question, answer = question.strip(), answer.strip()
                        if str(index) in removed or (not question and not answer):
                            continue
                        if not question or not answer:
                            raise ValueError('Each FAQ needs both a question and an answer.')
                        if len(question) > 200 or len(answer) > 2000:
                            raise ValueError('FAQ questions must be at most 200 characters and answers at most 2000 characters.')
                        items.append({'q': question, 'a': answer})
                    if len(items) > FAQ_LIMIT:
                        raise ValueError(f'You can save up to {FAQ_LIMIT} questions.')
                    db().execute('INSERT INTO settings(key,value) VALUES (?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value',
                                 ('faq_items', json.dumps(items, ensure_ascii=False)))
                    values = {}
                elif request.form.get('action') == 'patient_types':
                    if g.user['role'] != 'admin':
                        abort(403)
                    values = {k: text(k, maximum, required=not k.endswith('_note')) for k, maximum in
                              [('patient_type_title', 120), ('patient_type_intro', 500), ('infertility_label', 40),
                               ('pregnant_label', 40), ('infertility_note', 1500), ('pregnant_note', 1500)]}
                else:
                    values = {k: text(k, maximum) for k, maximum in [('clinic_name', 100), ('address', 300), ('phone', 30), ('receipt_note', 500)]}
                    values['whatsapp'] = text('whatsapp', 30, required=False)
                    values['map_url'] = text('map_url', 1000, required=False)
                    if values['map_url'] and not values['map_url'].startswith('https://'):
                        raise ValueError('The Google Maps link must start with https://')
                for k, v in values.items():
                    db().execute('INSERT INTO settings(key,value) VALUES (?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value', (k, v))
                audit('Updated clinic settings')
                db().commit()
                flash('Clinic settings saved.', 'success')
            except ValueError as e:
                db().rollback()
                flash(str(e), 'error')
        return render_template('settings.html')
    @app.get('/workspace/audit', endpoint='audit')
    @permission('audit')
    def audit_page():
        rows = db().execute('SELECT a.*,u.name FROM audit a LEFT JOIN users u ON u.id=a.user_id ORDER BY a.id DESC LIMIT 300').fetchall()
        return render_template('audit.html', logs=rows)
    app.jinja_env.filters['permission_labels'] = lambda value: ', '.join(PAGES[p] for p in json.loads(value) if p in PAGES) or 'No pages assigned'
    @app.route('/account', methods=['GET', 'POST'])
    @login_required
    def account():
        if request.method == 'POST':
            try:
                if not check_password_hash(g.user['password_hash'], request.form.get('current_password', '')):
                    raise ValueError('Your current password is incorrect.')
                pw = password()
                db().execute('UPDATE users SET password_hash=? WHERE id=?', (pw, g.user['id']))
                synchronize_password(g.user['id'])
                audit('Changed account password')
                db().commit()
                establish_hospital_session(g.user['id'], request.form.get('password', ''))
                flash('Password changed.', 'success')
            except ValueError as e:
                flash(str(e), 'error')
        return render_template('account.html')
    @app.errorhandler(400)
    @app.errorhandler(403)
    @app.errorhandler(404)
    @app.errorhandler(413)
    def error(err):
        titles = {400: 'Please refresh and try again.', 403: 'This page needs permission.', 404: 'We could not find that page.', 413: 'That request is too large.'}
        return render_template('message.html', title=titles[err.code], message=err.description if err.code == 400 else 'Return to your workspace or contact the clinic for help.'), err.code
    return app
