"""Bounded, permission-aware data for the hospital overview dashboard."""
from datetime import date, datetime, timedelta
from django.db.models import Count, Q, Sum, TextField, Value
from django.db.models.functions import Coalesce, NullIf
from .models import Patient, TestBill, TestBillReturn, PatientVisitReturn, DischargeBill


def monthly_billing(month):
    """Net billing events in the month, consistent with All Transactions."""
    from decimal import Decimal
    from .models import Admission, DoctorFeeDueCollection, DueSettlement
    from .transaction_workspace import money

    def total(query, field):
        return money(query.aggregate(total=Sum(field))['total'])

    doctors = Patient.objects.filter(created_at__startswith=month)
    pathology = TestBill.objects.filter(created_at__startswith=month)
    discharge = DischargeBill.objects.filter(created_at__startswith=month)
    doctor = total(doctors, 'doctor_fee')
    doctor += total(DoctorFeeDueCollection.objects.filter(patient_id__in=doctors.values('pk')), 'discount_amount')
    doctor -= total(DoctorFeeDueCollection.objects.filter(created_at__startswith=month), 'discount_amount')
    tests = money(pathology.aggregate(total=Sum(Coalesce('testbillreturn__original_total_amount', 'total_amount')))['total'])
    tests += total(DueSettlement.objects.filter(source='pathology', source_id__in=pathology.values('pk')), 'discount_amount')
    tests -= total(DueSettlement.objects.filter(source='pathology', created_at__startswith=month), 'discount_amount')
    discharges = total(discharge, 'gross_amount')
    discharges += total(DueSettlement.objects.filter(source='discharge', source_id__in=discharge.values('pk')), 'discount_amount')
    discharges -= total(DueSettlement.objects.filter(source='discharge', created_at__startswith=month), 'discount_amount')
    admissions = total(Admission.objects.filter(created_at__startswith=month), 'admission_fee')
    returns = Decimal(0)
    for entry in PatientVisitReturn.objects.filter(return_date__startswith=month).select_related('patient'):
        returns += max(money(entry.patient.doctor_fee) - money(entry.patient.doctor_paid_amount), Decimal(0)) + money(entry.refund_amount)
    for entry in TestBillReturn.objects.filter(return_date__startswith=month):
        returns += max(money(entry.original_total_amount) - money(entry.original_received_amount), Decimal(0)) + money(entry.refund_amount)
    return float(doctor + tests + discharges + admissions - returns)


def dashboard_details(today, *, patients_allowed, finances_allowed, appointments_allowed):
    today = date.fromisoformat(today)
    month = today.strftime('%Y-%m')
    previous_month = (today.replace(day=1) - timedelta(days=1)).strftime('%Y-%m')
    data = {'recent_patients': [], 'today_appointments': [], 'today_appointment_count': 0,
            'monthly_revenue': None, 'revenue_change': None, 'patient_change': None,
            'dashboard_month': today.strftime('%B %Y'), 'dashboard_date': today.isoformat()}
    if patients_allowed:
        counts = Patient.objects.aggregate(
            current=Count('id', filter=Q(created_at__startswith=month)),
            previous=Count('id', filter=Q(created_at__startswith=previous_month)))
        if counts['previous']:
            data['patient_change'] = round((counts['current'] - counts['previous']) * 100 / counts['previous'])
        for patient in Patient.objects.order_by('-id').values(
                'id', 'source_patient_id', 'name', 'age', 'age_unit', 'gender', 'phone', 'created_at')[:5]:
            try:
                patient['registration_date'] = datetime.fromisoformat(patient['created_at']).strftime('%d %b %Y')
            except (TypeError, ValueError):
                patient['registration_date'] = '—'
            data['recent_patients'].append(patient)
    if finances_allowed:
        current, previous = monthly_billing(month), monthly_billing(previous_month)
        data['monthly_revenue'] = current
        if previous > 0:
            data['revenue_change'] = round((current - previous) * 100 / previous)
    if appointments_allowed:
        from care.models import Appointment
        # Display saved appointment records, never sample patients from a mockup.
        visits = Appointment.objects.filter(schedule__date=today).exclude(status='cancelled').select_related('schedule').order_by('schedule__start_time', 'slot', 'id')
        data['today_appointment_count'] = visits.count()
        for visit in visits[:5]:
            start = datetime.combine(today, visit.schedule.start_time) + timedelta(minutes=visit.slot * visit.schedule.interval)
            data['today_appointments'].append({
                'id': visit.pk, 'patient_name': visit.patient_name, 'age': visit.age,
                'serial': visit.serial, 'doctor_name': visit.doctor_name,
                'time': start.strftime('%I:%M %p'), 'status': visit.get_status_display() if hasattr(visit, 'get_status_display') else visit.status.title(),
            })
    return data
