"""Allocate the two daily numbers: desk Ticket No and Care appointment Serial No.

Both restart at 1 every day and are independent of each other. Call the
allocators while holding the shared Care WriteLock. Issued numbers, including
cancelled/returned ones, stay used for that calendar day.
"""
from datetime import date, timedelta

from django.db.models import Max

from hospital.models import Patient
from .models import Appointment


def registered_visits(day):
    day = date.fromisoformat(str(day))
    return Patient.objects.filter(created_at__gte=day.isoformat(),
        created_at__lt=(day + timedelta(days=1)).isoformat(), daily_patient_id__isnull=False)


def next_daily_serial(day):
    """Next Care appointment Serial No: 1, 2, 3... per day, counting only bookings."""
    return (Appointment.objects.filter(schedule__date=day).aggregate(highest=Max('serial'))['highest'] or 0) + 1


def next_desk_ticket(day):
    """Next hospital-desk Ticket No: 1, 2, 3... per day, counting only desk registrations.

    A booked patient also gets the next Ticket No when registered; their booking
    number is kept separately as Serial No.
    """
    return (registered_visits(day).aggregate(highest=Max('daily_patient_id'))['highest'] or 0) + 1
