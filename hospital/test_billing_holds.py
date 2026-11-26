"""Pathology billing "Hold": park an in-progress bill and resume it from any computer.

A held bill is a draft (patient, ticked catalogue tests, discount, received amount, payment
method, reference). Nothing is billed or paid until it is resumed and saved through the
normal Test Billing form. Rows are closed as resumed/discarded, never deleted, and every
action is written to the activity log.
"""
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

from django.db import transaction
from django.utils import timezone

from .compat import jsonify, request
from .models import HeldTestBill, Patient, Service

PAYMENT_METHODS = ('Cash', 'Bkash', 'Nagad', 'Card', 'Due')
MAX_TESTS = 200
CENT = Decimal('0.01')


def _signed_in():
    from .legacy_views import isadmin, isuser
    return isadmin() or isuser()


def _actor():
    from .legacy_views import get_current_actor
    return get_current_actor()[2] or ''


def _log(text, patient_id=None):
    from .legacy_views import add_system_log
    add_system_log(text, patient_id=patient_id)


def _error(message, status=400):
    return jsonify({'success': False, 'error': message}), status


def _money(value, field, maximum=None):
    try:
        amount = Decimal(str(value if value not in (None, '') else 0)).quantize(CENT, ROUND_HALF_UP)
    except (InvalidOperation, ValueError):
        raise ValueError(f'{field} must be a number.')
    if amount < 0 or not amount.is_finite():
        raise ValueError(f'{field} cannot be negative.')
    if maximum is not None and amount > maximum:
        raise ValueError(f'{field} cannot be more than {maximum}.')
    return amount


def _local_text(moment):
    return timezone.localtime(moment).strftime('%d %b %Y, %I:%M %p') if moment else ''


def _summary(hold):
    """List entry for the Held bills dialog."""
    from .legacy_views import format_uhid
    patient = hold.patient
    return {
        'id': hold.pk,
        'patient_id': hold.patient_id,
        'patient_name': (patient.name if patient else '') or hold.patient_name or 'No patient',
        'uhid': format_uhid(patient.source_patient_id or patient.pk) if patient else '-',
        'phone': (patient.phone if patient else '') or '',
        'test_count': len(hold.test_ids or []),
        'subtotal': f'{hold.subtotal:.2f}',
        'note': hold.note,
        'held_by': hold.held_by or 'Staff',
        'held_at': _local_text(hold.held_at),
    }


def held_test_bills():
    """GET: open held bills, newest first (shared by every billing computer)."""
    if not _signed_in():
        return _error('Please sign in again.', 401)
    holds = HeldTestBill.objects.filter(status='held').select_related('patient')[:100]
    return jsonify({'success': True, 'holds': [_summary(hold) for hold in holds]})


def hold_test_bill():
    """POST JSON: park the current bill."""
    if not _signed_in():
        return _error('Please sign in again.', 401)
    if request.method != 'POST':
        return _error('Use POST to hold a bill.', 405)
    data = request.get_json(silent=True) or {}
    try:
        raw_ids = data.get('test_ids') or []
        if not isinstance(raw_ids, list) or not raw_ids:
            raise ValueError('Select at least one test before holding the bill.')
        if len(raw_ids) > MAX_TESTS:
            raise ValueError('Too many tests in one bill.')
        try:
            wanted = sorted({int(value) for value in raw_ids})
        except (TypeError, ValueError):
            raise ValueError('The selected tests are not valid.')
        services = {service.pk: service for service in Service.objects.filter(pk__in=wanted)}
        if len(services) != len(wanted):
            raise ValueError('Some selected tests are no longer in the catalogue. Refresh the page and try again.')
        patient = None
        if data.get('patient_id'):
            try:
                patient = Patient.objects.filter(pk=int(data['patient_id'])).first()
            except (TypeError, ValueError):
                patient = None
            if not patient:
                raise ValueError('The selected patient was not found.')
        source = data.get('discount_source') if data.get('discount_source') in ('flat', 'percentage') else 'flat'
        discount = _money(data.get('discount_value'), 'Discount', Decimal('100') if source == 'percentage' else None)
        received = _money(data.get('received_amount'), 'Received amount')
        method = data.get('payment_method') if data.get('payment_method') in PAYMENT_METHODS else 'Cash'
    except ValueError as error:
        return _error(str(error))

    subtotal = sum((Decimal(str(services[pk].price or 0)) for pk in wanted), Decimal('0')).quantize(CENT)
    hold = HeldTestBill.objects.create(
        patient=patient,
        patient_name=(patient.name if patient else '')[:200],
        test_ids=wanted,
        subtotal=subtotal,
        discount_source=source,
        discount_value=discount,
        received_amount=received,
        payment_method=method,
        referred_by=str(data.get('referred_by') or '').strip()[:200],
        note=str(data.get('note') or '').strip()[:200],
        held_by=_actor()[:150],
    )
    _log(f'Pathology bill held #{hold.pk}: {hold.patient_name or "no patient"}, '
         f'{len(wanted)} test(s), Tk {subtotal:.2f}', patient_id=hold.patient_id)
    return jsonify({'success': True, 'hold': _summary(hold),
                    'open_count': HeldTestBill.objects.filter(status='held').count()})


def _close(hold_id, status):
    """Lock and close one held bill; returns (hold, error_response)."""
    with transaction.atomic():
        # Lock only the held_test_bills row: PostgreSQL refuses FOR UPDATE on the
        # nullable (LEFT JOIN) patient side. SQLite ignores row locks, so tests miss this.
        hold = (HeldTestBill.objects.select_for_update(of=('self',)).select_related('patient')
                .filter(pk=hold_id).first())
        if not hold:
            return None, _error('This held bill was not found.', 404)
        if hold.status != 'held':
            verb = 'resumed' if hold.status == 'resumed' else 'discarded'
            who = f' by {hold.closed_by}' if hold.closed_by else ''
            return None, _error(f'This bill was already {verb}{who}.', 409)
        hold.status = status
        hold.closed_by = _actor()[:150]
        hold.closed_at = timezone.now()
        hold.save(update_fields=['status', 'closed_by', 'closed_at'])
    return hold, None


def resume_held_test_bill(hold_id):
    """POST: take a held bill back into the billing form (only one computer can)."""
    if not _signed_in():
        return _error('Please sign in again.', 401)
    if request.method != 'POST':
        return _error('Use POST to resume a bill.', 405)
    hold, failure = _close(hold_id, 'resumed')
    if failure:
        return failure
    _log(f'Pathology held bill #{hold.pk} resumed: {hold.patient_name or "no patient"}', patient_id=hold.patient_id)
    return jsonify({
        'success': True,
        'bill': {
            'id': hold.pk,
            'patient_id': hold.patient_id,
            'patient_name': hold.patient_name,
            'test_ids': [str(pk) for pk in hold.test_ids or []],
            'discount_source': hold.discount_source,
            'discount_value': f'{hold.discount_value:.2f}',
            'received_amount': f'{hold.received_amount:.2f}',
            'payment_method': hold.payment_method,
            'referred_by': hold.referred_by,
            'note': hold.note,
        },
        'open_count': HeldTestBill.objects.filter(status='held').count(),
    })


def discard_held_test_bill(hold_id):
    """POST: close a held bill without billing it (the row is kept)."""
    if not _signed_in():
        return _error('Please sign in again.', 401)
    if request.method != 'POST':
        return _error('Use POST to discard a bill.', 405)
    hold, failure = _close(hold_id, 'discarded')
    if failure:
        return failure
    _log(f'Pathology held bill #{hold.pk} discarded: {hold.patient_name or "no patient"}', patient_id=hold.patient_id)
    return jsonify({'success': True, 'open_count': HeldTestBill.objects.filter(status='held').count()})
