"""Explicit account and doctor links between appointments and hospital workflows."""
import json
import secrets
from django.db import transaction
from django.db.models import Q
from werkzeug.security import check_password_hash, generate_password_hash
from hospital.models import Admin, User, UserPermission, Doctor as HospitalDoctor
from .models import Account, HospitalIdentity, Doctor

# Hospital staff retain their HMS page grants. These mappings grant only the
# corresponding appointment pages; they do not grant new clinical permissions.
PAGE_MAP = {'dashboard': 'dashboard', 'patients_serial': 'appointments',
            'doctors': 'doctors', 'duty_management': 'schedules', 'logs': 'audit'}


def account_permissions(staff):
    return sorted({PAGE_MAP[key] for key in UserPermission.objects.filter(user=staff).values_list('page_key', flat=True) if key in PAGE_MAP})


def account_password_hash(account_id):
    """A linked hospital identity is the authority for shared credentials."""
    link = HospitalIdentity.objects.filter(account_id=account_id).select_related('administrator', 'staff').first()
    if link:
        return (link.administrator or link.staff).password
    return Account.objects.get(pk=account_id).password_hash


def authenticate_hospital_identity(identifier, password):
    """Link only after verifying the authoritative HMS account's password."""
    candidates = [(Admin, 'administrator', 'admin'), (User, 'staff', 'staff')]
    for model, kind, role in candidates:
        for identity in model.objects.filter(Q(username=identifier) | Q(email__iexact=identifier)):
            if not check_password_hash(identity.password, password[:129]):
                continue
            with transaction.atomic():
                # Lock the HMS identity to serialize first-login linking.
                identity = model.objects.select_for_update().get(pk=identity.pk)
                link = HospitalIdentity.objects.filter(**{kind: identity}).select_related('account').first()
                if link:
                    if not link.account.active or link.account.role == 'patient':
                        return None
                    account = link.account
                    account.password_hash = identity.password
                    account.save(update_fields=['password_hash'])
                else:
                    email = (identity.email or '').strip().lower()
                    if not email or Account.objects.filter(email__iexact=email).exists():
                        email = f'hms-{kind}-{identity.pk}@staff.internal.invalid'
                    account = Account.objects.create(name=identity.username, email=email,
                                                     password_hash=identity.password, role=role,
                                                     permissions=json.dumps(account_permissions(identity)) if role == 'staff' else '[]')
                    HospitalIdentity.objects.create(account=account, **{kind: identity})
            from .runtime import Row
            fields = [field.attname for field in Account._meta.concrete_fields]
            return Row(fields, [getattr(account, field) for field in fields])
    return None


def establish_hospital_session(account_id, password):
    from .runtime import current
    from django.utils.crypto import salted_hmac
    account = Account.objects.get(pk=account_id)
    store = current().request.session
    # Every account needs a credential stamp, including patients without an HMS
    # identity, so changing a password revokes other browser sessions.
    store['care:credential'] = salted_hmac('care.shared-login', account.password_hash).hexdigest()
    if account.role == 'patient':
        return
    with transaction.atomic():
        account = Account.objects.select_for_update().get(pk=account_id)
        link = HospitalIdentity.objects.filter(account=account).select_related('administrator', 'staff').first()
        if not link:
            kind, model = ('administrator', Admin) if account.role == 'admin' else ('staff', User)
            # Matching an email alone never claims another account.
            candidate = next((item for item in model.objects.filter(email__iexact=account.email)
                              if check_password_hash(item.password, password[:129])), None)
            if candidate and HospitalIdentity.objects.filter(**{kind: candidate}).exists():
                candidate = None
            if not candidate:
                email = account.email if not model.objects.filter(email__iexact=account.email).exists() else None
                username = 'care-' + secrets.token_hex(8)
                candidate = model.objects.create(username=username, email=email, password=account.password_hash)
            link = HospitalIdentity.objects.create(account=account, **{kind: candidate})
        identity = link.administrator or link.staff
        store = current().request.session
        store['user_id'] = identity.pk
        store['username'] = identity.username
        store['role'] = 'admin' if link.administrator_id else 'user'
        # Store a hash fingerprint rather than a password hash in the session.
        store['care:credential'] = salted_hmac('care.shared-login', account.password_hash).hexdigest()


def sync_doctor_profile(doctor_id):
    """Write only the explicitly linked hospital profile, creating one if needed."""
    doctor = Doctor.objects.select_related('user', 'hms_doctor').get(pk=doctor_id)
    profile = doctor.hms_doctor
    if profile is None:
        profile = HospitalDoctor.objects.create(name=doctor.user.name, email=doctor.user.email, phone='',
                                                specialization=doctor.specialty, designation=doctor.qualification,
                                                department=doctor.specialty, license_number='', availability='',
                                                experience=0, room_number='', consultation_fee=doctor.fee, is_active=doctor.active)
        doctor.hms_doctor = profile
        doctor.save(update_fields=['hms_doctor'])
    else:
        profile.name, profile.specialization, profile.designation = doctor.user.name, doctor.specialty, doctor.qualification
        profile.email, profile.consultation_fee, profile.is_active = doctor.user.email, doctor.fee, doctor.active
        profile.save(update_fields=['name', 'specialization', 'designation', 'email', 'consultation_fee', 'is_active'])


def synchronize_password(account_id):
    account = Account.objects.get(pk=account_id)
    link = HospitalIdentity.objects.filter(account=account).select_related('administrator', 'staff').first()
    if link:
        identity = link.administrator or link.staff
        identity.password = account.password_hash
        identity.save(update_fields=['password'])


def reconcile_identity_role(account_id):
    """Replace authority explicitly when an administrator changes a linked role."""
    account = Account.objects.get(pk=account_id)
    link = HospitalIdentity.objects.filter(account=account).select_related('administrator', 'staff').first()
    if not link:
        return
    wanted_admin = account.role == 'admin'
    if wanted_admin == bool(link.administrator_id) and account.role != 'patient':
        return
    old = link.administrator or link.staff
    old.password = generate_password_hash(secrets.token_urlsafe(48))
    old.save(update_fields=['password'])
    if account.role == 'patient':
        # Retain the link so the old HMS username cannot create a new staff account.
        return
    model = Admin if wanted_admin else User
    identity = model.objects.create(username='care-' + secrets.token_hex(8), password=account.password_hash, email=None)
    link.administrator = identity if wanted_admin else None
    link.staff = None if wanted_admin else identity
    link.save(update_fields=['administrator', 'staff'])


class SharedStaffMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        from django.utils.crypto import salted_hmac, constant_time_compare
        account_id = request.session.get('care:uid')
        if account_id:
            account = Account.objects.filter(pk=account_id, active=1).first()
            link = HospitalIdentity.objects.filter(account_id=account_id).select_related('administrator', 'staff').first()
            invalid = account is None
            if account and account.role == 'patient':
                for key in ('user_id', 'role', 'username'):
                    request.session.pop(key, None)
                link = None
            if account and not link:
                stamp = request.session.get('care:credential', '')
                expected = salted_hmac('care.shared-login', account.password_hash).hexdigest()
                invalid = not constant_time_compare(stamp, expected)
            if account and link:
                identity = link.administrator or link.staff
                invalid = account.role == 'patient' or bool((account.role == 'admin') != bool(link.administrator_id))
                # A changed password invalidates old sessions in both workspaces.
                stamp = request.session.get('care:credential', '')
                expected = salted_hmac('care.shared-login', identity.password).hexdigest()
                invalid = invalid or not constant_time_compare(stamp, expected)
            if invalid:
                guest = request.session.get('care:guest_key')
                request.session.flush()
                if guest:
                    request.session['care:guest_key'] = guest
            elif link and account.password_hash != identity.password:
                Account.objects.filter(pk=account_id).update(password_hash=identity.password)
        return self.get_response(request)


def before_hospital_mutation(sql, params):
    """Keep the HMS's raw deletion workflows compatible with explicit links."""
    import re
    match = re.match(r'\s*DELETE\s+FROM\s+(admins|users|doctors)\s+WHERE\s+id\s*=\s*\?', sql, re.I)
    if not match or not params:
        return
    table, identity_id = match[1].lower(), params[0]
    if table == 'doctors':
        Doctor.objects.filter(hms_doctor_id=identity_id).update(active=0, hms_doctor=None)
        return
    key = 'administrator_id' if table == 'admins' else 'staff_id'
    links = HospitalIdentity.objects.filter(**{key: identity_id})
    Account.objects.filter(pk__in=links.values('account_id')).update(active=0)
    links.delete()


def after_hospital_mutation(sql):
    """Reflect HMS doctor edits in explicitly linked booking profiles."""
    import re
    if not re.match(r'\s*UPDATE\s+doctors\b', sql, re.I):
        return
    for doctor in Doctor.objects.exclude(hms_doctor=None).select_related('hms_doctor'):
        profile = doctor.hms_doctor
        Doctor.objects.filter(pk=doctor.pk).update(specialty=profile.specialization,
            qualification=profile.designation or '', fee=round(profile.consultation_fee or 0), active=profile.is_active)
        Account.objects.filter(pk=doctor.user_id).update(name=profile.name)
