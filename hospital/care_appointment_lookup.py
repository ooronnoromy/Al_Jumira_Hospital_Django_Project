"""Read care bookings for the hospital registration picker."""
from datetime import date

from django.db.models import Q
from django.http import JsonResponse
from django.utils import timezone

from care.booking_validation import patient_identity, phone_aliases
from care.models import Appointment
from .compat import request
from .models import Patient


def search_care_appointments():
    from .legacy_views import isadmin, isuser, format_uhid

    def respond(data, status=200):
        response = JsonResponse(data, status=status)
        response['Cache-Control'] = 'no-store'
        return response

    if not isadmin() and not isuser():
        return respond({'success': False, 'error': 'Sign in to search appointments.'}, 401)
    if request.method != 'GET':
        return respond({'success': False, 'error': 'Use GET to search appointments.'}, 405)
    day = request.args.get('date', '').strip() or timezone.localdate().isoformat()
    try:
        selected_date = date.fromisoformat(day)
    except ValueError:
        return respond({'success': False, 'error': 'Choose a valid appointment date.'}, 400)
    keyword = request.args.get('keyword', '').strip()[:100]
    appointments = Appointment.objects.filter(schedule__date=selected_date).exclude(status='cancelled')
    if keyword:
        match = (Q(patient_name__icontains=keyword) | Q(phone__icontains=keyword)
                 | Q(doctor_name__icontains=keyword) | Q(schedule__doctor__hms_doctor__name__icontains=keyword))
        if keyword.isdigit() and len(keyword) <= 9:
            match |= Q(serial=int(keyword)) | Q(pk=int(keyword))
        appointments = appointments.filter(match)
    total = appointments.count()
    rows = list(appointments.select_related('schedule__doctor__hms_doctor', 'appointmentdetail')
                .order_by('schedule__start_time', 'slot', 'id')[:30])
    phones = {alias for row in rows for alias in phone_aliases(row.phone)}
    masters = list(Patient.objects.filter(source_patient_id__isnull=True, phone__in=phones)
                   .values('id', 'name', 'phone')) if phones else []
    patients = []
    for row in rows:
        detail = getattr(row, 'appointmentdetail', None)
        doctor = row.schedule.doctor.hms_doctor
        matches = [p for p in masters if p['phone'] in phone_aliases(row.phone)
                   and patient_identity(p['name']) == patient_identity(row.patient_name)]
        existing_id = matches[0]['id'] if len(matches) == 1 else None
        minutes = row.schedule.start_time.hour * 60 + row.schedule.start_time.minute + row.slot * row.schedule.interval
        hour, minute = divmod(minutes, 60)
        patients.append({
            'appointment_id': row.pk, 'serial': row.serial, 'id': existing_id,
            'uhid_display': format_uhid(existing_id) if existing_id else '',
            'name': row.patient_name, 'phone': row.phone, 'age': row.age, 'age_unit': 'Y',
            'gender': {'female': 'Female', 'male': 'Male', 'other': 'Other'}.get(detail.gender if detail else '', ''),
            'blood_group': detail.blood_group if detail and detail.blood_group != 'unknown' else '',
            'address': row.patient_address,
            'patient_status': 'OLD' if existing_id or (detail and detail.patient_status == 'returning') else 'NEW',
            'doctor_name': doctor.name if doctor else row.doctor_name,
            'doctor_designation': doctor.designation if doctor else '',
            'doctor_fee': row.fee, 'referer_name': 'Self',
            'date': day, 'time': f'{hour % 12 or 12:02d}:{minute:02d} {"PM" if hour >= 12 else "AM"}',
            'status': row.status,
        })
    return respond({'success': True, 'patients': patients, 'total': total})
