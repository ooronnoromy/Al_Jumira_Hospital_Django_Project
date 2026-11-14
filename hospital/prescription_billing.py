"""Resolve the latest consultation's investigations for pathology billing."""
import json
import unicodedata

from django.db.models import Q

from .models import DoctorPrescription, DoctorPrescriptionDraft, Service

PRESCRIPTION_BILLING_REFERENCE = 'Dr. Jannatul Fardous'


def _object(value):
    try:
        parsed = json.loads(value or '{}')
        return parsed if isinstance(parsed, dict) else {}
    except (ValueError, TypeError):
        return {}


def _name(value):
    return ' '.join(unicodedata.normalize('NFKC', str(value or '')).split()).casefold()


def prescribed_tests_for_patient(patient):
    # Reception creates a separate row for each visit. A UHID identifies the
    # person, so the doctor and billing desk may have selected different rows.
    root_id = patient.source_patient_id or patient.pk
    person = Q(patient_id=root_id) | Q(patient__source_patient_id=root_id)
    draft = DoctorPrescriptionDraft.objects.filter(person).order_by('-updated_at', '-id').first()
    saved = DoctorPrescription.objects.filter(person).order_by('-prescription_date', '-id').first()
    source = None
    investigations = ''
    discount_value = ''
    prescribing_doctor = ''
    draft_time = str(draft.updated_at or '') if draft else ''
    saved_time = str(saved.created_at or saved.prescription_date or '') if saved else ''
    if draft and (not saved or draft_time >= saved_time):
        fields = _object(draft.draft_json).get('fields')
        investigations = fields.get('investigations', '') if isinstance(fields, dict) else ''
        discount_value = fields.get('testDiscountPercent', '') if isinstance(fields, dict) else ''
        prescribing_doctor = draft.doctor.name if draft.doctor_id else ''
        source = {'kind': 'draft', 'id': draft.pk, 'patient_id': draft.patient_id,
                  'date': draft_time[:10], 'prescription_no': ''}
    elif saved:
        investigations = _object(saved.clinical_json).get('investigations', '')
        discount_value = _object(saved.clinical_json).get('test_discount_percent', '')
        prescribing_doctor = saved.doctor.name if saved.doctor_id else ''
        source = {'kind': 'saved', 'id': saved.pk, 'patient_id': saved.patient_id,
                  'date': saved.prescription_date, 'prescription_no': saved.prescription_no}

    # Use only the latest consultation, including when its test list is empty.
    # Combining history would silently bill tests from older consultations.
    names = []
    seen = set()
    for line in str(investigations or '').splitlines():
        key = _name(line)
        if key and key not in seen:
            names.append(' '.join(line.split()))
            seen.add(key)
    services = (Service.objects.filter(type__iexact='test')
                .filter(Q(is_active=1) | Q(is_active__isnull=True)).order_by('id'))
    catalog = {}
    for service in services:
        catalog.setdefault(_name(service.name), []).append(service)
    tests, unmatched = [], []
    for name in names:
        matches = catalog.get(_name(name), [])
        if len(matches) == 1:
            service = matches[0]
            tests.append({'id': service.pk, 'name': service.name, 'price': float(service.price or 0)})
        else:
            # Unknown or duplicate catalog names need a billing user's choice;
            # guessing a service could charge for the wrong investigation.
            unmatched.append(name)
    from .prescription_discounts import test_discount_percent
    try:
        discount = float(test_discount_percent(discount_value)) if names else 0
    except ValueError:
        discount = 0
    return {'success': True, 'tests': tests, 'unmatched': unmatched, 'source': source,
            'test_discount_percent': discount, 'prescribing_doctor': prescribing_doctor,
            'billing_reference': PRESCRIPTION_BILLING_REFERENCE if tests else '',
            'draft_updated_at': draft_time if source and source['kind'] == 'draft' else None}
