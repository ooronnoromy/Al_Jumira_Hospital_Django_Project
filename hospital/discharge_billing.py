"""Discharge Bill page: prepare a new discharge bill, or update a saved one.

Saving is a POST (it creates the bill and discharges the patient), never a GET link.

Updating a saved bill follows docs/transaction-accounting.md: later due collections and due
discounts (DueSettlement rows) are dated cash events and stay exactly as recorded. An update
changes only what was billed and paid at discharge, so the ledger re-derives the same later
events and the bill can never become overpaid.
"""
import hashlib
import json
from datetime import date
from decimal import Decimal, InvalidOperation

from django.db import transaction
from django.db.models import Q, Sum

from .compat import redirect, render_template, request, url_for
from .models import Admission, DischargeBill, DueSettlement

CENT = Decimal('0.01')
LIMIT = Decimal('10000000')
PAYMENT_METHODS = ('Cash', 'Bkash', 'Nagad', 'Card', 'Bank')
DELIVERY_TYPES = ('NVD', 'LUCS', 'Other')
OTHER_ADMISSION_REASONS = ('Doctor Advice', 'Emergency Admission', 'Surgery', 'Observation',
                           'Accident / Trauma', 'Fever / Infection', 'General Treatment', 'Other')
# (field, label, icon); the bed charge is a daily rate multiplied by the stay days.
CHARGES = (
    ('bed_charge', 'Bed charge per day', 'fa-bed'),
    ('doctor_fee', 'Doctor fee', 'fa-user-doctor'),
    ('medicine_charge', 'Medicine', 'fa-pills'),
    ('pathology_charge', 'Pathology', 'fa-flask'),
    ('service_charge', 'Service charge', 'fa-hand-holding-medical'),
    ('other_charge', 'Other charge', 'fa-receipt'),
)


def money(value, label):
    try:
        amount = Decimal(str(value).strip() or '0')
    except (InvalidOperation, ValueError):
        raise ValueError(f'Enter a valid amount for {label.lower()}.')
    if not amount.is_finite() or amount < 0 or amount > LIMIT:
        raise ValueError(f'{label} must be between 0 and 1,00,00,000.')
    return amount.quantize(CENT)


def dec(value):
    return Decimal(str(value or 0)).quantize(CENT)


def stay_days(admission_date, discharge_date):
    try:
        start = date.fromisoformat((admission_date or '')[:10])
    except ValueError:
        return 1
    if discharge_date < start:
        raise ValueError('The discharge date cannot be before the admission date.')
    return (discharge_date - start).days + 1


def bill_version(bill):
    """Detect edits and due collections even within the same timestamp second."""
    values = [field.value_from_object(bill) for field in bill._meta.concrete_fields]
    return hashlib.sha256(json.dumps(values, default=str).encode('utf-8')).hexdigest()


def delivery_remarks(remarks):
    """Read the delivery label saved with the bill's printable remarks."""
    first, separator, note = (remarks or '').partition('\n')
    other_prefix = 'Admission type: Other ('
    if first.startswith(other_prefix) and first.endswith(')'):
        return 'Other', first[len(other_prefix):-1], note if separator else ''
    for delivery_type in DELIVERY_TYPES:
        if first in (f'Delivery type: {delivery_type}', f'Admission type: {delivery_type}'):
            return delivery_type, '', note if separator else ''
    return '', '', remarks or ''


def read_bill_form(form, admission_date):
    """Validated bill-time values from the form (raises ValueError with a message for staff)."""
    try:
        discharge_date = date.fromisoformat(form.get('discharge_date', '').strip())
    except ValueError:
        raise ValueError('Choose a valid discharge date.')
    delivery_type = form.get('delivery_type', '').strip()
    if delivery_type not in DELIVERY_TYPES:
        raise ValueError('Choose NVD, LUCS or Other for the admission type.')
    other_reason = form.get('other_reason', '').strip() if delivery_type == 'Other' else ''
    if delivery_type == 'Other' and other_reason not in OTHER_ADMISSION_REASONS:
        raise ValueError('Choose a reason from the Other admission dropdown.')
    if not form.get('paid', '').strip():
        raise ValueError('Enter the paid amount (enter 0 if nothing is paid).')
    values = {field: money(form.get(field, ''), label) for field, label, _ in CHARGES}
    values.update(discharge_date=discharge_date.isoformat(), stay_days=stay_days(admission_date, discharge_date),
                  discount=money(form.get('discount', ''), 'Discount'), paid=money(form.get('paid', ''), 'Paid amount'),
                  payment_method=form.get('payment_method', 'Cash'), remarks=form.get('remarks', '').strip()[:500],
                  delivery_type=delivery_type, other_reason=other_reason)
    if values['payment_method'] not in PAYMENT_METHODS:
        raise ValueError('Choose a valid payment method.')
    return values


def bill_amounts(values, later_paid=Decimal(0), later_discount=Decimal(0)):
    """Stored amounts for the bill, keeping later due collections and due discounts."""
    total = values['bed_charge'] * values['stay_days'] + sum(values[f] for f, _, _ in CHARGES[1:])
    if total <= 0:
        raise ValueError('Enter at least one charge before saving the discharge bill.')
    if values['discount'] > total:
        raise ValueError('The discount cannot be more than the bill total.')
    net_at_discharge = total - values['discount']
    paid_at_discharge = min(values['paid'], net_at_discharge)
    gross = net_at_discharge - later_discount
    paid = paid_at_discharge + later_paid
    if paid > gross:
        raise ValueError(
            f'This would make the bill overpaid by Tk {paid - gross:,.2f}: Tk {later_paid:,.2f} was collected '
            f'and Tk {later_discount:,.2f} discounted after discharge. Raise the charges or lower the discount.')
    return dict(total_amount=total, discount=values['discount'] + later_discount, gross_amount=gross,
                paid_amount=paid, due_amount=gross - paid, change_amount=max(values['paid'] - net_at_discharge, Decimal(0)))


def later_settlements(bill_id):
    totals = DueSettlement.objects.filter(source='discharge', source_id=bill_id).aggregate(
        paid=Sum('collection_amount'), discount=Sum('discount_amount'))
    return dec(totals['paid']), dec(totals['discount'])


def apply(bill, values, amounts):
    for field, _, _ in CHARGES:
        setattr(bill, field, float(values[field]))
    for field, amount in amounts.items():
        setattr(bill, field, float(amount))
    bill.discharge_date, bill.stay_days = values['discharge_date'], values['stay_days']
    type_note = (f"Admission type: Other ({values['other_reason']})" if values['delivery_type'] == 'Other'
                 else f"Delivery type: {values['delivery_type']}")
    bill.remarks = f"{type_note}\n{values['remarks']}".rstrip()
    bill.payment_method = values['payment_method']


# ----- Saving --------------------------------------------------------------------------

def save_new_bill(admission_id):
    """POST from the Discharge Bill page: save the bill, discharge the patient, open the print."""
    from .legacy_views import add_log, current_timestamp_text, get_current_actor
    with transaction.atomic():
        admission = Admission.objects.select_for_update().select_related('patient').filter(pk=admission_id).first()
        if not admission:
            return redirect(url_for('discharge_bill', message='Admission record not found.'))
        saved = DischargeBill.objects.filter(admission_id=admission_id).first()
        if saved:  # A second click or an old form never overwrites a saved bill.
            return redirect(url_for('saved_discharge_bill_print', bill_id=saved.pk))
        if admission.status != 'Admitted':
            return redirect(url_for('discharge_bill', message='This patient is already discharged.'))
        try:
            values = read_bill_form(request.form, admission.admission_date)
            amounts = bill_amounts(values)
        except ValueError as error:
            return redirect(url_for('discharge_bill', admission_id=admission_id, message=str(error)))
        stamp = current_timestamp_text()
        bill = DischargeBill(admission=admission, patient=admission.patient,
                             patient_uhid=admission.patient.source_patient_id or admission.patient_id,
                             bill_no=f'DB-{admission.pk}', admission_date=admission.admission_date,
                             prepared_by=get_current_actor()[2], created_at=stamp, updated_at=stamp)
        apply(bill, values, amounts)
        bill.save()
        changed = Admission.objects.filter(pk=admission.pk).exclude(status='Discharged').update(
            status='Discharged', discharged_at=admission.discharged_at or stamp)
        if changed:
            add_log(admission.patient_id, 'Patient discharged after discharge bill print')
    return redirect(url_for('saved_discharge_bill_print', bill_id=bill.pk))


def update_discharge_bill(bill_id):
    """POST: correct a saved discharge bill; every change is written to the activity log."""
    from .legacy_views import add_log, current_timestamp_text, isadmin, isuser
    if not isadmin() and not isuser():
        return redirect(url_for('login'))
    if request.method != 'POST':
        return redirect(url_for('discharge_bill', bill_id=bill_id))
    with transaction.atomic():
        bill = DischargeBill.objects.select_for_update().select_related('admission').filter(pk=bill_id).first()
        if not bill:
            return redirect(url_for('discharge_bill', message='Discharge bill not found.'))
        if (request.form.get('updated_at') != (bill.updated_at or '')
                or request.form.get('version') != bill_version(bill)):
            return redirect(url_for('discharge_bill', bill_id=bill_id,
                                    message='Someone changed this bill (or collected a due) while you were editing. Check the amounts and save again.'))
        later_paid, later_discount = later_settlements(bill.pk)
        try:
            values = read_bill_form(request.form, bill.admission_date or bill.admission.admission_date)
            amounts = bill_amounts(values, later_paid, later_discount)
        except ValueError as error:
            return redirect(url_for('discharge_bill', bill_id=bill_id, message=str(error)))
        before = {f: dec(getattr(bill, f)) for f in ('total_amount', 'gross_amount', 'paid_amount', 'due_amount')}
        apply(bill, values, amounts)
        bill.updated_at = current_timestamp_text()
        bill.save()
        changes = ', '.join(f'{label} Tk {before[f]:,.2f} → Tk {dec(getattr(bill, f)):,.2f}'
                            for f, label in (('total_amount', 'total'), ('gross_amount', 'net'),
                                             ('paid_amount', 'paid'), ('due_amount', 'due'))
                            if before[f] != dec(getattr(bill, f)))
        add_log(bill.patient_id, f'Discharge bill {bill.bill_no} updated' + (f': {changes}' if changes else ' (details only)'))
    return redirect(url_for('discharge_bill', bill_id=bill_id, success=f'Bill {bill.bill_no} updated.'))


# ----- Page ----------------------------------------------------------------------------

def admission_card(admission, today):
    patient = admission.patient
    try:
        days = max(1, (today - date.fromisoformat((admission.admission_date or '')[:10])).days + 1)
    except ValueError:
        days = None
    return dict(id=admission.pk, name=patient.name, phone=patient.phone or '', uhid=patient.source_patient_id or patient.pk,
                bed=admission.room_number or '', doctor=admission.doctor.name if admission.doctor else 'Not assigned',
                days=days, admitted=(admission.admission_date or '')[:10])


def bed_rate_hint(label):
    """The ward's daily bed charge from the Bed Board, offered as a starting value."""
    from .models import Bed
    bed = Bed.objects.select_related('ward').filter(label=label).first() if label else None
    return dec(bed.ward.daily_charge) if bed and bed.ward.daily_charge else None


def requested_id(value):
    """Malformed or oversized URL IDs must not reach the database adapter."""
    if not value.isascii() or not value.isdigit() or len(value) > 19:
        return None
    result = int(value)
    return result if 0 < result <= 9223372036854775807 else None


def discharge_bill_page():
    from .legacy_views import current_calendar_date_text, get_current_actor, isadmin, isuser
    if not isadmin() and not isuser():
        return redirect(url_for('login'))
    today = date.fromisoformat(current_calendar_date_text())
    args = request.args
    query = args.get('q', '').strip()[:80]
    active = list(Admission.objects.filter(status='Admitted').select_related('patient', 'doctor').order_by('-pk'))
    if args.get('display') == 'plain':
        return render_template('discharge_bill_display_check.html', active=active)
    bill, admission = None, None
    if args.get('bill_id'):
        bill = DischargeBill.objects.select_related('admission__patient', 'admission__doctor').filter(
            pk=requested_id(args['bill_id'])).first()
        if not bill:
            return redirect(url_for('discharge_bill', message='Discharge bill not found.'))
        admission = bill.admission
    elif args.get('admission_id'):
        admission = Admission.objects.select_related('patient', 'doctor').filter(
            pk=requested_id(args['admission_id'])).first()
        bill = DischargeBill.objects.filter(admission=admission).first() if admission else None
        if admission and not bill and admission.status != 'Admitted':
            admission = None
        if admission is None:
            return redirect(url_for('discharge_bill', message='Admission record not found or already discharged.'))
    if admission is None and active and not args.get('tab') and not args.get('message') and not query:
        return redirect(url_for('discharge_bill', admission_id=active[0].pk))

    saved = DischargeBill.objects.select_related('patient').order_by('-pk')
    if query:
        saved = saved.filter(Q(patient__name__icontains=query) | Q(bill_no__icontains=query) | Q(patient__phone__icontains=query))
    tab = 'saved' if args.get('tab') == 'saved' or query or (bill and not args.get('tab')) else 'active'

    form = settlements = None
    if bill:
        delivery_type, other_reason, remarks = delivery_remarks(bill.remarks)
        later_paid, later_discount = later_settlements(bill.pk)
        settlements = dict(paid=later_paid, discount=later_discount,
                           rows=DueSettlement.objects.filter(source='discharge', source_id=bill.pk).order_by('created_at', 'pk'))
        form = {field: dec(getattr(bill, field)) for field, _, _ in CHARGES}
        form.update(discharge_date=(bill.discharge_date or '')[:10] or today.isoformat(),
                    discount=dec(bill.discount) - later_discount, paid=dec(bill.paid_amount) - later_paid + dec(bill.change_amount),
                    payment_method=bill.payment_method or 'Cash', remarks=remarks, delivery_type=delivery_type,
                    other_reason=other_reason)
    elif admission:
        form = {field: Decimal(0) for field, _, _ in CHARGES}
        form.update(discharge_date=max(today.isoformat(), (admission.admission_date or '')[:10]),
                    discount=Decimal(0), paid=Decimal(0), payment_method='Cash', remarks='', delivery_type='', other_reason='')
        hint = bed_rate_hint(admission.room_number)
        if hint:
            form['bed_charge'] = hint
    selected = None
    if admission:
        patient = admission.patient
        selected = dict(admission_card(admission, today), age=patient.age, age_unit=patient.age_unit or 'Y',
                        gender=patient.gender or '', address=patient.address or '', reason=admission.reason or '',
                        guardian=admission.guardian_name or '', relation=admission.guardian_relation or '',
                        admission_date=((bill.admission_date if bill else None) or admission.admission_date or '')[:10],
                        status=admission.status)
    return render_template(
        'discharge_bill.html', active=[admission_card(a, today) for a in active], saved_bills=list(saved[:100]),
        saved_total=saved.count(), tab=tab, query=query, selected=selected, bill=bill, form=form,
        settlements=settlements, charges=CHARGES, payment_methods=PAYMENT_METHODS, today=today.isoformat(),
        prepared_by=get_current_actor()[2], message=args.get('message', ''), success=args.get('success', ''),
        version=bill_version(bill) if bill else '', other_admission_reasons=OTHER_ADMISSION_REASONS,
    )
