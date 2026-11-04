"""Allocate daily receipt numbers across hospital visits and online bookings.

Call the allocator while holding the shared Care WriteLock. Issued numbers,
including cancelled/returned receipts, remain reserved for that calendar day.
"""
from datetime import date, timedelta

from django.db import transaction
from django.db.models import Max

from hospital.models import Patient
from .booking_validation import normalize_phone, patient_identity
from .models import Appointment, Audit, WriteLock


def registered_visits(day):
    day = date.fromisoformat(str(day))
    return Patient.objects.filter(created_at__gte=day.isoformat(),
        created_at__lt=(day + timedelta(days=1)).isoformat(), daily_patient_id__isnull=False)


def next_daily_serial(day):
    registered = registered_visits(day).aggregate(highest=Max('daily_patient_id'))['highest'] or 0
    booked = Appointment.objects.filter(schedule__date=day).aggregate(highest=Max('serial'))['highest'] or 0
    return max(registered, booked) + 1


def _identity(name, phone):
    try:
        phone = normalize_phone(phone or '')
    except ValueError:
        phone = (phone or '').strip()
    return patient_identity(name or ''), phone


@transaction.atomic
def repair_registration_serial_conflicts(day, doctor_id, apply=False):
    """Preview or repair booked receipts colliding with another registered visit.

    Only the supplied date and doctor are changed. Times, tokens, clinical data
    and completed/cancelled appointments are preserved. Each change is audited.
    """
    WriteLock.objects.select_for_update().get(pk=1)
    registrations = {p.daily_patient_id: p for p in registered_visits(day)}
    appointments = Appointment.objects.select_for_update().filter(
        schedule__date=day, schedule__doctor_id=doctor_id, status='booked').order_by('id')
    following = next_daily_serial(day)
    changes = []
    for appointment in appointments:
        registered = registrations.get(appointment.serial)
        if not registered or _identity(registered.name, registered.phone) == _identity(appointment.patient_name, appointment.phone):
            continue
        changes.append({'appointment_id': appointment.pk, 'old_serial': appointment.serial, 'new_serial': following})
        if apply:
            previous = appointment.serial
            appointment.serial = following
            appointment.save(update_fields=['serial'])
            Audit.objects.create(action=f'Corrected appointment #{appointment.pk} receipt serial {previous} to {following}; hospital registration conflict on {day}.')
        following += 1
    return changes
