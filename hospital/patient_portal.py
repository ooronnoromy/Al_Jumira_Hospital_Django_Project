"""Patient-only access, deliberately separate from staff authentication."""
import time
from functools import wraps

from django.core.cache import cache
from django.db.models import Q
from django.http import Http404, HttpResponse
from django.shortcuts import redirect, render, get_object_or_404
from django.utils.crypto import constant_time_compare, salted_hmac
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods, require_POST

from care.booking_validation import normalize_phone
from .models import Patient, TestBill, TestBillItem, DischargeBill
from .patient_identity import patient_id_from_uhid

SESSION_KEY = 'patient_portal_identity'
SESSION_SECONDS = 30 * 60


def phone(value):
    try:
        return normalize_phone(value or '')
    except ValueError:
        return ''


def credential(patient):
    return salted_hmac('patient-portal', f'{patient.pk}:{patient.uhid_number}:{phone(patient.phone)}').hexdigest()


def current_patient(request):
    identity = request.session.get(SESSION_KEY)
    if not isinstance(identity, dict):
        return None
    patient = Patient.objects.filter(pk=identity.get('id'), source_patient_id__isnull=True).first()
    if (not patient or identity.get('expires', 0) <= time.time()
            or not phone(patient.phone)
            or not constant_time_compare(identity.get('credential', ''), credential(patient))):
        request.session.pop(SESSION_KEY, None)
        return None
    return patient


def patient_required(view):
    @wraps(view)
    @never_cache
    def wrapped(request, *args, **kwargs):
        patient = current_patient(request)
        if patient is None:
            return redirect('patient_portal:login')
        return view(request, patient, *args, **kwargs)
    return wrapped


def patient_visits(patient):
    # A return visit is another row linked to the permanent patient identity.
    return Patient.objects.filter(Q(pk=patient.pk) | Q(source_patient_id=patient.pk))


def patient_items(patient):
    return TestBillItem.objects.filter(test_bill__patient__in=patient_visits(patient)).select_related('test_bill__patient', 'service')


def outstanding_due(patient):
    """Match the due-collection desk, excluding refunded visits and test bills."""
    from decimal import Decimal
    from .transaction_workspace import money

    visits = patient_visits(patient)
    doctor_dues = visits.filter(doctor_due_amount__gt=0, patientvisitreturn__isnull=True).values_list('doctor_due_amount', flat=True)
    test_dues = TestBill.objects.filter(patient__in=visits, due_amount__gt=0,
                                       testbillreturn__isnull=True).values_list('due_amount', flat=True)
    discharge_dues = DischargeBill.objects.filter(patient__in=visits, due_amount__gt=0).values_list('due_amount', flat=True)
    return sum((money(value) for values in (doctor_dues, test_dues, discharge_dues)
                for value in values), Decimal('0.00'))


def payment_notice(request, patient, due, status=200):
    return render(request, 'patient_portal/reports.html',
                  {'patient': patient, 'outstanding_due': due}, status=status)


def ready(item):
    return bool((item.result_value or '').strip())


@never_cache
@require_http_methods(['GET', 'POST'])
def login(request):
    if current_patient(request):
        return redirect('patient_portal:reports')
    error, status = '', 200
    uhid = request.POST.get('uhid', '').strip()[:30]
    if request.method == 'POST':
        # Hash identifiers in the cache; do not store phone numbers in logs or keys.
        number = uhid.upper().removeprefix('AJH').strip().lstrip('0')
        keys = ['patient-portal:' + salted_hmac('patient-portal-rate', value).hexdigest()
                for value in ('uhid:' + number, 'ip:' + request.META.get('REMOTE_ADDR', ''))]
        if any(cache.get(key, 0) >= 10 for key in keys):
            error, status = 'Too many login attempts. Please try again in 15 minutes.', 429
        else:
            patient_id = patient_id_from_uhid(uhid) if number.isascii() and number.isdigit() and len(number) <= 10 and int(number) <= 2147483647 else None
            patient = Patient.objects.filter(pk=patient_id).first() if patient_id else None
            submitted_phone = phone(request.POST.get('phone', ''))
            if patient and submitted_phone and constant_time_compare(submitted_phone, phone(patient.phone)):
                request.session.cycle_key()
                request.session[SESSION_KEY] = {'id': patient.pk, 'credential': credential(patient),
                                                'expires': time.time() + SESSION_SECONDS}
                return redirect('patient_portal:reports')
            for key in keys:
                if not cache.add(key, 1, 900):
                    try:
                        cache.incr(key)
                    except ValueError:
                        cache.set(key, 1, 900)
            error = 'UHID or phone number did not match. Please check the details on your hospital receipt.'
    return render(request, 'patient_portal/login.html', {'error': error, 'uhid': uhid}, status=status)


@require_http_methods(['GET'])
@patient_required
def reports(request, patient):
    due = outstanding_due(patient)
    if due > 0:
        return payment_notice(request, patient, due)
    items = list(patient_items(patient).order_by('-test_bill__created_at', '-pk'))
    for item in items:
        item.ready = ready(item)
    available_count = sum(item.ready for item in items)
    return render(request, 'patient_portal/reports.html', {
        'patient': patient, 'items': items, 'available_count': available_count,
        'pending_count': len(items) - available_count,
    })


@require_http_methods(['GET'])
@patient_required
def report(request, patient, item_id):
    item = get_object_or_404(patient_items(patient), pk=item_id)
    due = outstanding_due(patient)
    if due > 0:
        return payment_notice(request, patient, due, status=403)
    if not ready(item):
        raise Http404('This report is not available yet.')
    if request.GET.get('download') == '1':
        from .patient_report_pdf import report_pdf
        response = HttpResponse(report_pdf(patient, item), content_type='application/pdf')
        response['Content-Disposition'] = f'attachment; filename="AJH-{patient.uhid_number}-report-{item.pk}.pdf"'
        return response
    from .patient_report_pdf import report_html
    return HttpResponse(report_html(patient, item), content_type='text/html; charset=utf-8')


@never_cache
@require_POST
def logout(request):
    request.session.pop(SESSION_KEY, None)
    request.session.cycle_key()
    return redirect('patient_portal:login')
