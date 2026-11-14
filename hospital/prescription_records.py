"""Doctor prescription records: find any patient (today or old), read a person's
prescription history across every visit, and save prescriptions safely.

A returning patient gets a new `patients` row per visit; every row of the same
person shares the UHID ``COALESCE(source_patient_id, id)``. History and search
are therefore grouped by UHID, while a prescription is attached to one visit row.
"""
import json
import re

from django.db import IntegrityError, transaction
from django.db.models import Count, IntegerField, Max, Q
from django.db.models.functions import Coalesce

from .compat import jsonify, request, url_for
from .models import Doctor, DoctorPrescription, DoctorPrescriptionDraft, Patient, TestBillItem, TestBillReturn

SEARCH_LIMIT = 30
HISTORY_LIMIT = 50
MAX_MEDICINES = 40
FIELD_LIMIT = 4000
# Draft/form field ids -> stored keys (kept identical to the print/saved views).
VITAL_FIELDS = {'bp': 'bp', 'pulse': 'pulse', 'temperature': 'temperature', 'weight': 'weight'}
CLINICAL_FIELDS = {
    'complaints': 'complaints', 'presentIllness': 'present_illness', 'visitType': 'visit_type',
    'obstetricHistory': 'obstetric_history', 'menstrualHistory': 'menstrual_history',
    'findings': 'findings', 'diagnosis': 'diagnosis', 'investigations': 'investigations',
    'advice': 'advice', 'followup': 'followup',
    'testDiscountPercent': 'test_discount_percent',
}
MEDICINE_KEYS = ('name', 'dose', 'duration', 'instruction')


def _person(prefix=''):
    """UHID expression (the first visit's id, shared by every visit of a person).
    Use prefix='patient__' when querying prescriptions instead of patients."""
    visit_id = 'patient_id' if prefix else 'id'
    return Coalesce(f'{prefix}source_patient_id', visit_id, output_field=IntegerField())


def _authenticated():
    from .legacy_views import isadmin, isuser
    return isadmin() or isuser()


def create_prescription_patient():
    """Create a patient for direct prescribing without allocating a reception ticket."""
    if not _authenticated():
        return jsonify({'success': False, 'error': 'Authentication required.'}), 401
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return jsonify({'success': False, 'error': 'Enter the patient details.'}), 400
    name = ' '.join(str(payload.get('name') or '').split())
    age_text = str(payload.get('age', '')).strip()
    age_unit = str(payload.get('age_unit') or 'Y').upper()
    gender = str(payload.get('gender') or '').strip()
    limits = {'Y': 150, 'M': 1800, 'D': 55000}
    if not name or len(name) > 150:
        return jsonify({'success': False, 'error': 'Enter a patient name of up to 150 characters.'}), 400
    if age_unit not in limits or not re.fullmatch(r'[0-9]{1,5}', age_text) or int(age_text) > limits[age_unit]:
        return jsonify({'success': False, 'error': 'Enter a valid whole-number age and age unit.'}), 400
    if gender not in ('Female', 'Male', 'Other'):
        return jsonify({'success': False, 'error': 'Select the patient sex.'}), 400
    doctor_id = str(payload.get('doctor_id') or '')
    doctor = Doctor.objects.filter(pk=int(doctor_id), is_active=1).first() if re.fullmatch(r'[0-9]{1,9}', doctor_id) else None
    if not doctor:
        return jsonify({'success': False, 'error': 'Select an active prescribing doctor.'}), 400
    from .legacy_views import add_system_log, current_calendar_date_text, current_timestamp_text, get_current_actor
    _, _, actor_name = get_current_actor()
    with transaction.atomic():
        patient = Patient.objects.create(
            name=name, age=int(age_text), age_unit=age_unit, gender=gender,
            phone=_clean(payload.get('phone'), 30), address=_clean(payload.get('address'), 500),
            dob='', blood_group='', patient_status='NEW', doctor_name=doctor.name,
            doctor_designation=doctor.designation or '', created_at=current_timestamp_text(),
            daily_patient_id=None, served_by=actor_name,
        )
        add_system_log('Patient created from prescription page', patient_id=patient.id)
    data = patient_payload(patient, current_calendar_date_text(), {(doctor.name or '').strip().lower(): doctor.id})
    return jsonify({'success': True, 'patient': data}), 201


def _clean(value, limit=FIELD_LIMIT):
    return str(value if value is not None else '').strip()[:limit]


def _uhid(patient):
    return patient.source_patient_id or patient.id


def open_patient_draft(patient):
    """Find unfinished work across reception visits for the same UHID."""
    uhid = _uhid(patient)
    return (DoctorPrescriptionDraft.objects
            .filter(Q(patient_id=uhid) | Q(patient__source_patient_id=uhid))
            .order_by('-updated_at', '-id').first())


def patient_investigation_results(patient, names=None, since=None):
    """Latest billed test per name, limited to the current consultation's dates.

    A newer pending test must not inherit an older test's value. Returned bills
    and other people's tests never supply prescription results.
    """
    uhid = _uhid(patient)
    if since is None:
        draft = open_patient_draft(patient)
        data = _loads(draft.draft_json, {}) if draft else {}
        since = data.get('started_at') or (data.get('fields') or {}).get('prescriptionDate')
    from .legacy_views import current_calendar_date_text
    since = str(since or current_calendar_date_text())[:10]
    rows = (TestBillItem.objects.select_related('service', 'test_bill')
            .filter(Q(test_bill__patient_id=uhid) | Q(test_bill__patient__source_patient_id=uhid))
            .exclude(test_bill_id__in=TestBillReturn.objects.values('test_bill_id'))
            .order_by('-test_bill__created_at', '-test_bill_id', '-id'))
    if re.fullmatch(r'\d{4}-\d{2}-\d{2}', since):
        rows = rows.filter(test_bill__created_at__gte=since)
    latest = {}
    for item in rows:
        key = ' '.join(item.test_name.split()).casefold()
        if key not in latest:
            latest[key] = {
                'name': item.test_name, 'result': item.result_value or '',
                'unit': (item.service.unit or '') if item.service else '',
                'date': (item.result_updated_at or item.test_bill.created_at or '')[:10],
            }
    if names is None:
        return list(latest.values())
    return [dict(latest.get(' '.join(name.split()).casefold(),
                            {'result': '', 'unit': '', 'date': ''}), name=name)
            for name in names]


def _active_doctor_ids_by_name():
    return {name.strip().lower(): pk for pk, name in
            Doctor.objects.filter(is_active=1).order_by('id').values_list('id', 'name').reverse()}


def _loads(text, default):
    try:
        value = json.loads(text or '')
        return value if isinstance(value, type(default)) else default
    except (TypeError, ValueError):
        return default


def patient_payload(patient, today, doctor_ids=None, stats=None):
    """Patient dict in the shape the prescription page already uses, plus history info."""
    doctor_ids = doctor_ids if doctor_ids is not None else _active_doctor_ids_by_name()
    stats = stats or {}
    visit_date = (patient.created_at or '')[:10]
    from .legacy_views import format_uhid
    return {
        'id': patient.id,
        'uhid': _uhid(patient),
        'uhid_display': format_uhid(_uhid(patient)),
        'daily_patient_id': patient.daily_patient_id if patient.daily_patient_id is not None else '',
        'name': patient.name,
        'age': patient.age,
        'age_unit': patient.age_unit or 'Y',
        'gender': patient.gender,
        'phone': patient.phone,
        'address': patient.address or '',
        'blood_group': patient.blood_group or '',
        'medical_history': patient.medical_history or '',
        'doctor_name': patient.doctor_name or '',
        'referer_name': patient.referer_name or '',
        'doctor_id': doctor_ids.get((patient.doctor_name or '').strip().lower()),
        'patient_status': (patient.patient_status or '').upper(),
        'visit_date': visit_date,
        'is_today': visit_date == today,
        'visit_count': stats.get('visit_count', 1),
        'prescription_count': stats.get('prescription_count', 0),
        'last_prescription_date': stats.get('last_prescription_date', ''),
        'last_diagnosis': stats.get('last_diagnosis', ''),
    }


def person_stats(uhids):
    """Visit and prescription counts per UHID, with the latest diagnosis."""
    uhids = list({int(u) for u in uhids if u is not None})
    if not uhids:
        return {}
    stats = {u: {'visit_count': 0, 'prescription_count': 0, 'last_prescription_date': '', 'last_diagnosis': ''}
             for u in uhids}
    visits = (Patient.objects.annotate(person=_person())
              .filter(person__in=uhids).values('person').annotate(n=Count('id')))
    for row in visits:
        stats[row['person']]['visit_count'] = row['n']
    prescriptions = (DoctorPrescription.objects
                     .annotate(person=_person('patient__'))
                     .filter(person__in=uhids))
    for row in prescriptions.values('person').annotate(n=Count('id'), last=Max('prescription_date')):
        stats[row['person']].update(prescription_count=row['n'], last_prescription_date=row['last'] or '')
    seen = set()
    for person, clinical in prescriptions.order_by('-prescription_date', '-id').values_list('person', 'clinical_json'):
        if person not in seen:
            seen.add(person)
            stats[person]['last_diagnosis'] = _clean(_loads(clinical, {}).get('diagnosis'), 160)
    return stats


def latest_visit_per_person(uhids):
    """The newest visit row for each UHID, preserving the order given."""
    latest = {}
    rows = (Patient.objects.annotate(person=_person())
            .filter(person__in=list(uhids)).order_by('-id'))
    for patient in rows:
        latest.setdefault(patient.person, patient)
    return [latest[u] for u in uhids if u in latest]


def payload_for_patient_id(patient_id, today):
    """Full payload for one visit row (used when a profile links an old patient)."""
    patient = Patient.objects.filter(pk=patient_id).first()
    if not patient:
        return None
    return patient_payload(patient, today, stats=person_stats([_uhid(patient)]).get(_uhid(patient)))


def search_prescription_patients():
    """GET ?q=â€¦ searches every patient on record; ?recent=1 lists recently prescribed people."""
    if not _authenticated():
        return jsonify({'success': False, 'error': 'Authentication required.'}), 401
    from .legacy_views import current_calendar_date_text
    today = current_calendar_date_text()
    query = _clean(request.args.get('q'), 80)
    recent = request.args.get('recent') == '1'

    if recent:
        uhids = []
        rows = (DoctorPrescription.objects
                .annotate(person=_person('patient__'))
                .order_by('-id').values_list('person', flat=True)[:400])
        for person in rows:
            if person not in uhids:
                uhids.append(person)
            if len(uhids) >= SEARCH_LIMIT:
                break
    elif len(query) >= 2 or (query.upper().removeprefix('AJH').strip().isdigit()):
        digits = re.sub(r'\D', '', query)
        from .patient_identity import patient_id_from_uhid
        uhid_text = query.upper().removeprefix('AJH').strip()
        condition = Q(name__icontains=query)
        if len(digits) >= 3:
            condition |= Q(phone__icontains=digits)
        if uhid_text.isdigit():
            condition |= Q(person=patient_id_from_uhid(uhid_text) or -1)
            # Ticket numbers repeat every day, so only today's ticket is meaningful.
            if not query.upper().startswith('AJH'):
                condition |= Q(daily_patient_id=int(uhid_text), created_at__startswith=today)
        uhids = []
        matches = (Patient.objects.annotate(person=_person())
                   .filter(condition).order_by('-id').values_list('person', flat=True)[:600])
        for person in matches:
            if person not in uhids:
                uhids.append(person)
            if len(uhids) >= SEARCH_LIMIT:
                break
    else:
        return jsonify({'success': True, 'patients': [],
                        'message': 'Type at least 2 letters of a name, a phone number or a UHID.'})

    doctor_ids = _active_doctor_ids_by_name()
    stats = person_stats(uhids)
    patients = [patient_payload(p, today, doctor_ids, stats.get(_uhid(p)))
                for p in latest_visit_per_person(uhids)]
    return jsonify({'success': True, 'patients': patients,
                    'message': '' if patients else 'No patient found. Check the spelling, phone or UHID.'})


def prescription_payload(prescription):
    clinical = _loads(prescription.clinical_json, {})
    vitals = _loads(prescription.vitals_json, {})
    return {
        'id': prescription.id,
        'prescription_id': prescription.id,
        'patient_id': prescription.patient_id,
        'doctor_id': prescription.doctor_id,
        'prescription_no': prescription.prescription_no,
        'date': prescription.prescription_date,
        'doctor': prescription.doctor.name if prescription.doctor_id else '',
        'vitals': vitals,
        'fields': {**{field: vitals.get(key, '') for field, key in VITAL_FIELDS.items()},
                   **{field: clinical.get(key, '') for field, key in CLINICAL_FIELDS.items()},
                   'prescriptionDate': prescription.prescription_date},
        'clinical': clinical,
        'medicines': [m for m in _loads(prescription.medicines_json, []) if isinstance(m, dict)],
        'view_url': url_for('saved_doctor_prescription', prescription_id=prescription.id),
        'print_url': url_for('saved_doctor_prescription', prescription_id=prescription.id, auto_print='1'),
    }


def today_doctor_prescriptions():
    """Reopen every prescription saved today without creating a new record."""
    if not _authenticated():
        return jsonify({'success': False, 'error': 'Authentication required.'}), 401
    from .legacy_views import current_calendar_date_text
    today = current_calendar_date_text()
    rows = (DoctorPrescription.objects.select_related('doctor', 'patient')
            .filter(prescription_date=today).order_by('-id'))
    return jsonify({'success': True, 'date': today, 'prescriptions': [
        {'prescription': prescription_payload(row), 'patient': patient_payload(row.patient, today)}
        for row in rows]})


def prescription_patient_history(patient_id):
    """Every saved prescription of the person behind this visit row, newest first."""
    if not _authenticated():
        return jsonify({'success': False, 'error': 'Authentication required.'}), 401
    patient = Patient.objects.filter(pk=patient_id).first()
    if not patient:
        return jsonify({'success': False, 'error': 'Patient not found.'}), 404
    uhid = _uhid(patient)
    prescriptions = (DoctorPrescription.objects.select_related('doctor')
                     .filter(Q(patient_id=uhid) | Q(patient__source_patient_id=uhid))
                     .order_by('-prescription_date', '-id')[:HISTORY_LIMIT])
    visits = Patient.objects.annotate(person=_person()).filter(person=uhid)
    first_visit = visits.order_by('id').values_list('created_at', flat=True).first() or ''
    return jsonify({
        'success': True, 'uhid': uhid,
        'visit_count': visits.count(), 'first_visit': first_visit[:10],
        'prescriptions': [prescription_payload(p) for p in prescriptions],
        'investigation_results': patient_investigation_results(patient),
    })


def _next_prescription_number():
    from .legacy_views import current_invoice_date_code
    prefix = f'RX-{current_invoice_date_code()}-'
    highest = 0
    for number in DoctorPrescription.objects.filter(prescription_no__startswith=prefix).values_list('prescription_no', flat=True):
        suffix = number[len(prefix):]
        if suffix.isdigit():
            highest = max(highest, int(suffix))
    return f'{prefix}{highest + 1:03d}'


def save_doctor_prescription():
    """POST JSON: save a final prescription. Never overwrites another prescription;
    re-saving the same consultation (``prescription_id``) updates that record."""
    if not _authenticated():
        return jsonify({'success': False, 'error': 'Authentication required.'}), 401
    from .legacy_views import add_system_log, current_calendar_date_text, current_timestamp_text, get_current_actor

    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return jsonify({'success': False, 'error': 'Invalid prescription data.'}), 400
    patient_id = _clean(payload.get('patient_id'), 20)
    if not patient_id.isdigit():
        return jsonify({'success': False, 'error': 'Select a patient before saving.'}), 400
    patient = Patient.objects.filter(pk=int(patient_id)).first()
    if not patient:
        return jsonify({'success': False, 'error': 'Patient not found.'}), 404

    # The registered doctor wins; a manually chosen doctor is only a fallback.
    doctor_ids = _active_doctor_ids_by_name()
    doctor_id = doctor_ids.get((patient.doctor_name or '').strip().lower())
    requested_doctor = _clean(payload.get('doctor_id'), 20)
    if doctor_id is None and requested_doctor.isdigit():
        doctor_id = int(requested_doctor)
    doctor = Doctor.objects.filter(pk=doctor_id, is_active=1).first() if doctor_id else None
    if not doctor:
        return jsonify({'success': False, 'error': 'This patient has no assigned doctor. Update the registration first.'}), 400

    fields = payload.get('fields') if isinstance(payload.get('fields'), dict) else {}
    vitals = {key: _clean(fields.get(field_id), 60) for field_id, key in VITAL_FIELDS.items()}
    clinical = {key: _clean(fields.get(field_id)) for field_id, key in CLINICAL_FIELDS.items()}
    from .prescription_discounts import test_discount_percent
    try:
        clinical['test_discount_percent'] = test_discount_percent(fields.get('testDiscountPercent'))
    except ValueError as error:
        return jsonify({'success': False, 'error': str(error)}), 400
    clinical['investigation_results'] = patient_investigation_results(
        patient, [name.strip() for name in clinical['investigations'].splitlines() if name.strip()])
    medicines = []
    for item in payload.get('medicines') or []:
        if not isinstance(item, dict):
            continue
        medicine = {key: _clean(item.get(key), 200) for key in MEDICINE_KEYS}
        if medicine['name']:
            medicines.append(medicine)
    medicines = medicines[:MAX_MEDICINES]
    if not medicines and not any(clinical[key] for key in ('complaints', 'findings', 'diagnosis', 'investigations', 'advice', 'obstetric_history', 'menstrual_history')):
        return jsonify({'success': False, 'error': 'The prescription is empty. Add complaints, diagnosis, tests or medicines first.'}), 400

    # A prescription is dated the day it is written. The browser's date is not trusted:
    # a draft restored from an earlier day would otherwise back-date today's prescription.
    values = dict(patient_id=patient.id, doctor_id=doctor.id,
                  vitals_json=json.dumps(vitals, ensure_ascii=False),
                  clinical_json=json.dumps(clinical, ensure_ascii=False),
                  medicines_json=json.dumps(medicines, ensure_ascii=False))
    existing_id = _clean(payload.get('prescription_id'), 20)
    prescription = None
    if existing_id:
        if not existing_id.isdigit():
            return jsonify({'success': False, 'error': 'Invalid prescription.'}), 400
        prescription = DoctorPrescription.objects.filter(pk=int(existing_id)).first()
        if not prescription or prescription.patient_id != patient.id:
            return jsonify({'success': False, 'error': 'This prescription belongs to another patient. Start a new prescription.'}), 409
        for key, value in values.items():
            setattr(prescription, key, value)
        prescription.save()
        action = 'updated'
    else:
        # Unique number allocated on the server; retry if another doctor took it first.
        for _ in range(5):
            try:
                with transaction.atomic():
                    prescription = DoctorPrescription.objects.create(
                        prescription_no=_next_prescription_number(), prescription_date=current_calendar_date_text(),
                        created_by=get_current_actor()[2], created_at=current_timestamp_text(), **values)
                break
            except IntegrityError:
                prescription = None
        if prescription is None:
            return jsonify({'success': False, 'error': 'Could not assign a prescription number. Please try again.'}), 503
        action = 'saved'

    from .prescription_medicines import add_catalog_names
    add_catalog_names(medicine['name'] for medicine in medicines)
    uhid = _uhid(patient)
    drafts = DoctorPrescriptionDraft.objects.filter(Q(patient_id=uhid) | Q(patient__source_patient_id=uhid))
    if not existing_id:
        drafts.delete()
    else:
        # Editing an earlier saved prescription must not erase a separate,
        # unfinished consultation for the same patient.
        for draft in drafts:
            if str(_loads(draft.draft_json, {}).get('prescription_id') or '') == str(existing_id):
                draft.delete()
    add_system_log(f'Prescription {action}: {prescription.prescription_no} for {patient.name}', patient_id=patient.id)
    return jsonify({
        'success': True, 'updated': action == 'updated',
        'prescription_id': prescription.id, 'prescription_no': prescription.prescription_no,
        'prescription_date': prescription.prescription_date,
        'view_url': url_for('saved_doctor_prescription', prescription_id=prescription.id),
        'print_url': url_for('saved_doctor_prescription', prescription_id=prescription.id, auto_print='1'),
    })
