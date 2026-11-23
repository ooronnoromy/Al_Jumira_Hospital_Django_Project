"""Update a registered daily visit (doctor ticket) from the Patient Registration page.

What can change:
* the patient's details (name, age, gender, phone, blood group, address, emergency phone),
  updated on the master profile and every visit, exactly like the Patients Profile editor;
* this visit's patient status, referer, payment method and the amount paid at registration.

What cannot change:
* the doctor and fee: Care counts each doctor's booked capacity from these visit rows
  (care/registration_capacity.py). A wrong doctor is corrected with Visit Return + a new visit;
* returned visits; later doctor-fee due collections and discounts (DoctorFeeDueCollection),
  which stay as recorded (docs/transaction-accounting.md), so the visit can never be overpaid.
"""
import hashlib
from decimal import Decimal, InvalidOperation

from django.db import transaction
from django.db.models import Sum

from .compat import redirect, request, url_for
from .models import DoctorFeeDueCollection, Patient, PatientVisitReturn

CENT = Decimal('0.01')
GENDERS = ('Female', 'Male', 'Other')
BLOOD_GROUPS = ('B+', 'B-', 'A-', 'A+', 'AB+', 'AB-', 'O+', 'O-')
STATUSES = ('OLD', 'NEW')
AGE_UNITS = ('Y', 'M', 'D')
PAYMENT_METHODS = (('Cash', 'Cash'), ('Bkash', 'bKash'), ('Nagad', 'Nagad'), ('Card', 'Card'), ('Bank', 'Bank'))
REFERERS = ('Self', 'MD', 'Sobuj')


def dec(value):
    return Decimal(str(value or 0)).quantize(CENT)


def later_collections(visit_id):
    totals = DoctorFeeDueCollection.objects.filter(patient_id=visit_id).aggregate(
        paid=Sum('collection_amount'), discount=Sum('discount_amount'))
    return dec(totals['paid']), dec(totals['discount'])


def version(visit):
    """Changes when the visit's money, details or due collections change (stale-form check)."""
    count = DoctorFeeDueCollection.objects.filter(patient_id=visit.pk).count()
    text = '|'.join(str(v) for v in (visit.name, visit.phone, visit.age, visit.address, visit.doctor_fee,
                                      visit.doctor_paid_amount, visit.doctor_due_amount, visit.doctor_payment_method,
                                      visit.referer_name, visit.patient_status, count))
    return hashlib.sha256(text.encode('utf-8')).hexdigest()[:24]


def updatable_visit(patient_id, lock=False):
    """(visit, error message)."""
    rows = Patient.objects.select_for_update() if lock else Patient.objects
    visit = rows.filter(pk=patient_id).first()
    if not visit:
        return None, 'Patient visit not found.'
    if not visit.daily_patient_id:
        return None, 'This is a profile without a daily visit. Edit it from Patients Profile.'
    if PatientVisitReturn.objects.filter(patient_id=visit.pk).exists():
        return None, f'Ticket {visit.daily_patient_id} was returned, so it can no longer be changed.'
    return visit, None


def edit_visit_context(patient_id):
    """Values for the Update dialog on the registration page."""
    from .legacy_views import format_uhid
    visit, error = updatable_visit(patient_id)
    if error:
        return {'error': error}
    later_paid, later_discount = later_collections(visit.pk)
    fee_now = dec(visit.doctor_fee)
    return dict(
        id=visit.pk, ticket=visit.daily_patient_id, serial=visit.serial_no or '', uhid=format_uhid(visit.source_patient_id or visit.pk),
        name=visit.name or '', age=visit.age if visit.age is not None else '', age_unit=(visit.age_unit or 'Y').upper(),
        gender=visit.gender or '', phone=visit.phone or '', blood_group=visit.blood_group or '', address=visit.address or '',
        emergency_phone=visit.emergency_contact_phone or '', status=visit.patient_status or '', referer=visit.referer_name or '',
        doctor=visit.doctor_name or '', designation=visit.doctor_designation or '', date=(visit.created_at or '')[:10],
        fee=fee_now + later_discount, later_paid=later_paid, later_discount=later_discount,
        paid=dec(visit.doctor_paid_amount) - later_paid, method=visit.doctor_payment_method or 'Cash',
        due=dec(visit.doctor_due_amount), version=version(visit),
        referers=REFERERS if (visit.referer_name or '') in REFERERS or not visit.referer_name else REFERERS + (visit.referer_name,),
        genders=GENDERS, blood_groups=BLOOD_GROUPS, statuses=STATUSES, age_units=AGE_UNITS, methods=PAYMENT_METHODS,
    )


def read_form(form, visit, referers):
    def text(name, limit):
        return (form.get(name) or '').strip()[:limit]
    values = dict(name=text('name', 150), age=text('age', 3), age_unit=text('age_unit', 1).upper(), gender=text('gender', 10),
                  phone=text('phone', 15), blood_group=text('blood_group', 3), address=text('address', 500),
                  emergency_phone=text('emergency_contact_phone', 11), status=text('patient_status', 3).upper(),
                  referer=text('referer_name', 60), method=text('doctor_payment_method', 10))
    if not all(values[k] for k in ('name', 'age', 'gender', 'phone', 'blood_group', 'address', 'status', 'referer')):
        raise ValueError('Please fill in all required fields.')
    if not values['age'].isdigit() or int(values['age']) > 150:
        raise ValueError('Please enter a valid age.')
    if values['age_unit'] not in AGE_UNITS or values['gender'] not in GENDERS or values['blood_group'] not in BLOOD_GROUPS \
            or values['status'] not in STATUSES or values['referer'] not in referers:
        raise ValueError('Please choose valid options for age unit, gender, blood group, status and referer.')
    if not values['phone'].isdigit() or not 7 <= len(values['phone']) <= 15:
        raise ValueError('Please enter a valid phone number.')
    if values['emergency_phone'] and (not values['emergency_phone'].isdigit() or len(values['emergency_phone']) < 7):
        raise ValueError('Please enter a valid emergency contact number.')
    if values['method'] not in dict(PAYMENT_METHODS):
        raise ValueError('Please select a valid payment type.')
    try:
        paid = Decimal((form.get('doctor_paid_amount') or '0').strip() or '0')
    except InvalidOperation:
        raise ValueError('Enter a valid paid amount.')
    if not paid.is_finite() or paid < 0:
        raise ValueError('Enter a valid paid amount.')
    values['paid'] = paid.quantize(CENT)
    return values


def update_patient_visit(patient_id):
    from .legacy_views import add_system_log, isadmin, isuser
    if not isadmin() and not isuser():
        return redirect(url_for('login'))
    if request.method != 'POST':
        return redirect(url_for('patients_registration', view='list', edit_visit=patient_id))
    with transaction.atomic():
        visit, error = updatable_visit(patient_id, lock=True)
        back = dict(view='list', date=(visit.created_at or '')[:10] if visit else None)
        if error:
            return redirect(url_for('patients_registration', error=error, **back))

        def fail(message):
            return redirect(url_for('patients_registration', edit_visit=visit.pk, error=message, **back))

        if request.form.get('version') != version(visit):
            return fail('This visit changed (or a due was collected) while you were editing. Check it and save again.')
        context = edit_visit_context(visit.pk)
        try:
            values = read_form(request.form, visit, context['referers'])
        except ValueError as message:
            return fail(str(message))
        later_paid, later_discount = context['later_paid'], context['later_discount']
        fee_now, original_fee = dec(visit.doctor_fee), context['fee']
        if values['paid'] > original_fee:
            return fail(f'Paid at registration cannot be more than the doctor fee (Tk {original_fee:,.2f}).')
        paid_total = values['paid'] + later_paid
        if paid_total > fee_now:
            return fail(f'This would overpay the ticket by Tk {paid_total - fee_now:,.2f}: Tk {later_paid:,.2f} was collected '
                        f'and Tk {later_discount:,.2f} discounted after registration.')

        before = dict(name=visit.name, phone=visit.phone, paid=dec(visit.doctor_paid_amount),
                      method=visit.doctor_payment_method, referer=visit.referer_name, status=visit.patient_status)
        root = visit.source_patient_id or visit.pk
        # Personal details belong to the person: keep the master profile and all visits in step.
        Patient.objects.filter(pk=root).update(**shared(values))
        Patient.objects.filter(source_patient_id=root).update(**shared(values))
        Patient.objects.filter(pk=visit.pk).update(
            patient_status=values['status'], referer_name=values['referer'], doctor_payment_method=values['method'],
            doctor_paid_amount=float(paid_total), doctor_due_amount=float(fee_now - paid_total))
        after = dict(name=values['name'], phone=values['phone'], paid=paid_total, method=values['method'],
                     referer=values['referer'], status=values['status'])
        changes = '; '.join(f'{label} {fmt(before[key])} → {fmt(after[key])}' for key, label in (
            ('name', 'name'), ('phone', 'phone'), ('paid', 'paid'), ('method', 'payment'),
            ('referer', 'referer'), ('status', 'status')) if fmt(before[key]) != fmt(after[key]))
        add_system_log(f'Daily visit updated: Ticket {visit.daily_patient_id}, {values["name"]}'
                       + (f' ({changes})' if changes else ' (details only)'), visit.pk)
    from .patient_identity import invalidate_identity_map
    invalidate_identity_map()
    return redirect(url_for('patients_registration', success=f'Ticket {visit.daily_patient_id} updated.', **back))


def shared(values):
    return dict(name=values['name'], age=int(values['age']), age_unit=values['age_unit'], gender=values['gender'],
                phone=values['phone'], blood_group=values['blood_group'], address=values['address'],
                emergency_contact_phone=values['emergency_phone'])


def fmt(value):
    return f'Tk {value:,.2f}' if isinstance(value, Decimal) else str(value or '-')
