"""Django-managed appointment tables, isolated from the existing HMS tables."""
from django.db import models
from django.db.models import Q, F
from django.db.models.functions import Lower, Now


class Account(models.Model):
    name = models.CharField(max_length=100)
    email = models.CharField(max_length=200, unique=True)
    password_hash = models.TextField()
    role = models.CharField(max_length=16, choices=[(r, r) for r in ('admin', 'doctor', 'staff', 'patient')])
    permissions = models.TextField(default='[]', db_default='[]')
    active = models.IntegerField(default=1, db_default=1)
    created_at = models.DateTimeField(db_default=Now())

    class Meta:
        db_table = 'care_users'
        constraints = [models.UniqueConstraint(Lower('email'), name='care_email_ci_unique'),
                       models.CheckConstraint(condition=Q(role__in=['admin', 'doctor', 'staff', 'patient']), name='care_account_role')]


class Doctor(models.Model):
    user = models.OneToOneField(Account, models.PROTECT)
    hms_doctor = models.OneToOneField('hospital.Doctor', models.SET_NULL, null=True, blank=True)
    specialty = models.CharField(max_length=100)
    qualification = models.CharField(max_length=200)
    bio = models.TextField(default='', db_default='')
    fee = models.IntegerField()
    active = models.IntegerField(default=1, db_default=1)

    class Meta:
        db_table = 'care_doctors'
        constraints = [models.CheckConstraint(condition=Q(fee__gte=0), name='care_doctor_fee')]


class Schedule(models.Model):
    doctor = models.ForeignKey(Doctor, models.PROTECT)
    date = models.DateField()
    start_time = models.TimeField()
    end_time = models.TimeField()
    interval = models.IntegerField()
    capacity = models.IntegerField()
    location = models.CharField(max_length=200)
    active = models.IntegerField(default=1, db_default=1)
    created_at = models.DateTimeField(db_default=Now())

    class Meta:
        db_table = 'care_schedules'
        indexes = [models.Index(fields=['doctor', 'date'], name='care_schedule_doctor_date')]
        constraints = [models.CheckConstraint(condition=Q(interval__gte=5, interval__lte=120), name='care_schedule_interval'),
                       models.CheckConstraint(condition=Q(capacity__gte=1, capacity__lte=200), name='care_schedule_capacity')]


class Appointment(models.Model):
    token = models.CharField(max_length=100, unique=True)
    patient = models.ForeignKey(Account, models.PROTECT, null=True, blank=True)
    guest_key = models.CharField(max_length=100, null=True, blank=True, db_index=True)
    schedule = models.ForeignKey(Schedule, models.PROTECT)
    serial = models.IntegerField()
    slot = models.IntegerField()
    patient_name = models.CharField(max_length=100)
    phone = models.CharField(max_length=25)
    age = models.IntegerField()
    patient_address = models.CharField(max_length=500, default='', db_default='')
    reason = models.TextField(default='', db_default='')
    fee = models.IntegerField()
    doctor_name = models.CharField(max_length=100)
    specialty = models.CharField(max_length=100)
    location = models.CharField(max_length=200)
    status = models.CharField(max_length=16, default='booked', db_default='booked')
    created_at = models.DateTimeField(db_default=Now())

    class Meta:
        db_table = 'care_appointments'
        indexes = [models.Index(fields=['patient', 'status'], name='care_patient_status')]
        constraints = [
            models.UniqueConstraint(fields=['schedule', 'serial'], name='care_session_serial'),
            models.UniqueConstraint(fields=['schedule', 'slot'], condition=~Q(status='cancelled'), name='care_occupied_slot'),
            models.UniqueConstraint(fields=['schedule', 'patient'], condition=~Q(status='cancelled'), name='care_patient_session'),
            models.UniqueConstraint(fields=['schedule'], condition=Q(status='serving'), name='care_one_serving'),
            models.UniqueConstraint(F('schedule'), F('phone'), Lower('patient_name'), condition=Q(patient__isnull=True) & ~Q(status='cancelled'), name='care_guest_patient_session'),
            models.CheckConstraint(condition=Q(serial__gt=0, slot__gte=0), name='care_appointment_position'),
            models.CheckConstraint(condition=Q(status__in=['booked', 'serving', 'completed', 'cancelled', 'no-show']), name='care_appointment_status'),
            models.CheckConstraint(condition=(Q(patient__isnull=False, guest_key__isnull=True) | Q(patient__isnull=True, guest_key__isnull=False)), name='care_appointment_ownership'),
        ]


class DayLimit(models.Model):
    doctor = models.ForeignKey(Doctor, models.PROTECT)
    date = models.DateField()
    shift = models.CharField(max_length=7, default='evening', db_default='evening', choices=[('morning', 'Morning'), ('evening', 'Evening')])
    max_patients = models.IntegerField()

    class Meta:
        db_table = 'care_doctor_day_limits'
        constraints = [models.UniqueConstraint(fields=['doctor', 'date', 'shift'], name='care_doctor_date_shift_limit'),
                       models.CheckConstraint(condition=Q(shift__in=['morning', 'evening']), name='care_daily_limit_shift'),
                       models.CheckConstraint(condition=Q(max_patients__gte=1, max_patients__lte=200), name='care_daily_limit_range')]


class AppointmentDetail(models.Model):
    appointment = models.OneToOneField(Appointment, models.CASCADE, primary_key=True)
    patient_type = models.CharField(max_length=16)
    blood_group = models.CharField(max_length=7, blank=True, default='', db_default='')
    gender = models.CharField(max_length=16, blank=True, default='', db_default='', choices=[('female', 'Female'), ('male', 'Male'), ('other', 'Other'), ('undisclosed', 'Prefer not to say')])
    patient_status = models.CharField(max_length=16, choices=[('new', 'New patient'), ('returning', 'Returning patient')], null=True, blank=True)
    booked_by_user = models.ForeignKey(Account, models.SET_NULL, null=True, blank=True)

    class Meta:
        db_table = 'care_appointment_details'
        constraints = [models.CheckConstraint(condition=Q(patient_type__in=['infertility', 'pregnant']), name='care_patient_type'),
                       models.CheckConstraint(condition=Q(patient_status__isnull=True) | Q(patient_status__in=['new', 'returning']), name='care_visit_patient_status')]


class Routine(models.Model):
    doctor = models.ForeignKey(Doctor, models.PROTECT)
    weekdays = models.TextField()
    start_date = models.DateField()
    end_date = models.DateField(null=True, blank=True)
    start_time = models.TimeField()
    end_time = models.TimeField()
    interval = models.IntegerField()
    capacity = models.IntegerField()
    max_patients = models.IntegerField()
    location = models.CharField(max_length=200)
    active = models.IntegerField(default=1, db_default=1)
    generated_until = models.DateField(null=True, blank=True)
    created_at = models.DateTimeField(db_default=Now())

    class Meta:
        db_table = 'care_schedule_routines'
        constraints = [models.CheckConstraint(condition=Q(interval__gte=5, interval__lte=120), name='care_routine_interval'),
                       models.CheckConstraint(condition=Q(capacity__gte=1, capacity__lte=200), name='care_routine_capacity'),
                       models.CheckConstraint(condition=Q(max_patients__gte=1, max_patients__lte=200), name='care_routine_limit')]


class RoutineSession(models.Model):
    routine = models.ForeignKey(Routine, models.CASCADE)
    date = models.DateField()
    schedule = models.OneToOneField(Schedule, models.CASCADE)
    paused_by_routine = models.IntegerField(default=0, db_default=0)

    class Meta:
        db_table = 'care_routine_sessions'
        constraints = [models.UniqueConstraint(fields=['routine', 'date'], name='care_routine_date')]


class ClinicSetting(models.Model):
    key = models.CharField(max_length=80, primary_key=True)
    value = models.TextField()

    class Meta:
        db_table = 'care_settings'


class Audit(models.Model):
    user = models.ForeignKey(Account, models.SET_NULL, null=True, blank=True)
    action = models.TextField()
    created_at = models.DateTimeField(db_default=Now())

    class Meta:
        db_table = 'care_audit'


class LoginAttempt(models.Model):
    key = models.CharField(max_length=200, primary_key=True)
    count = models.IntegerField()
    until = models.FloatField()

    class Meta:
        db_table = 'care_login_attempts'


class WriteLock(models.Model):
    """A row lock preserves SQLite's serialized cross-session write semantics."""
    id = models.IntegerField(primary_key=True)

    class Meta:
        db_table = 'care_write_lock'


class HospitalIdentity(models.Model):
    account = models.OneToOneField(Account, models.CASCADE)
    administrator = models.OneToOneField('hospital.Admin', models.CASCADE, null=True, blank=True)
    staff = models.OneToOneField('hospital.User', models.CASCADE, null=True, blank=True)

    class Meta:
        db_table = 'care_hospital_identity'
        constraints = [models.CheckConstraint(condition=(Q(administrator__isnull=False, staff__isnull=True) | Q(administrator__isnull=True, staff__isnull=False)), name='care_hms_identity_kind')]
