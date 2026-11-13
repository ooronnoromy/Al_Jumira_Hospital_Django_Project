"""Permanent hospital UHIDs, separate from reception visit row IDs."""
from django.db.models import Max


def allocate_uhid_number(using='default'):
    """Call inside an atomic block holding Care's registration write lock.

    The counter is transactional, never reuses a deleted patient's number,
    and is not advanced by return visits or rolled-back registrations.
    """
    from .models import Patient, PatientUhidCounter
    counter, _ = PatientUhidCounter.objects.using(using).get_or_create(pk=1)
    counter = PatientUhidCounter.objects.using(using).select_for_update().get(pk=counter.pk)
    highest = Patient.objects.using(using).aggregate(n=Max('uhid_number'))['n'] or 0
    counter.last_number = max(counter.last_number, highest) + 1
    counter.save(using=using, update_fields=['last_number'])
    return counter.last_number


def identity_map():
    """One lookup per request for all legacy template/receipt formatters."""
    from .compat import get_current_request
    from .models import Patient
    try:
        current = get_current_request()
    except RuntimeError:
        current = None
    if current is not None and hasattr(current, '_patient_identity_map'):
        return current._patient_identity_map
    rows = list(Patient.objects.values_list('id', 'source_patient_id', 'uhid_number'))
    roots = {pk: number or pk for pk, source, number in rows if not source}
    mapping = {pk: roots.get(source or pk, number or source or pk) for pk, source, number in rows}
    if current is not None:
        current._patient_identity_map = mapping
    return mapping


def invalidate_identity_map():
    from .compat import get_current_request
    try:
        current = get_current_request()
        if hasattr(current, '_patient_identity_map'):
            del current._patient_identity_map
    except RuntimeError:
        pass


def patient_id_from_uhid(value):
    """Resolve the public number to a master row; internal IDs stay unchanged."""
    from .models import Patient
    number = str(value or '').strip().upper().removeprefix('AJH').strip()
    if not number.isdigit():
        return None
    return Patient.objects.filter(uhid_number=int(number), source_patient_id__isnull=True).values_list('id', flat=True).first()
