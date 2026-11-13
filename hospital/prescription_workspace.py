"""Prescription dashboard and paginated patient histories, grouped by UHID."""
from collections import Counter
from datetime import date, timedelta

from django.core.paginator import Paginator
from django.db.models import Count, F, Max, Min, OuterRef, Q, Subquery
from django.http import Http404

from .compat import redirect, render_template, request, url_for
from .models import DoctorPrescription, DoctorPrescriptionDraft, Patient
from .prescription_records import _authenticated, _clean, _loads, _person, person_stats, prescription_payload

# How many recent prescriptions feed the "common diagnoses" and "medicine summary" panels.
INSIGHT_SAMPLE = 300


def _lines(text):
    return [line.strip(' -•\t') for line in str(text or '').splitlines() if line.strip(' -•\t')]


def _top_counts(values, limit):
    """Most common values, case-insensitive, keeping the first spelling seen."""
    counts, spelling = Counter(), {}
    for value in values:
        key = value.casefold()
        counts[key] += 1
        spelling.setdefault(key, value)
    return [{'name': spelling[key], 'count': count} for key, count in counts.most_common(limit)]


def _parse_day(text):
    try:
        return date.fromisoformat(str(text)[:10])
    except ValueError:
        return date.today()


def prescription_dashboard():
    if not _authenticated():
        return redirect(url_for('login'))
    from .legacy_views import current_calendar_date_text
    today_text = current_calendar_date_text()
    today = _parse_day(today_text)
    records = DoctorPrescription.objects.annotate(person=_person('patient__'))

    totals = records.aggregate(saved=Count('id'), patients=Count('person', distinct=True))
    totals['today'] = records.filter(prescription_date=today_text).count()
    totals['drafts'] = DoctorPrescriptionDraft.objects.count()

    # Last 7 days, oldest first, for the trend bars.
    days = [today - timedelta(days=offset) for offset in range(6, -1, -1)]
    per_day = dict(records.filter(prescription_date__in=[day.isoformat() for day in days]).order_by()
                   .values('prescription_date').annotate(n=Count('id')).values_list('prescription_date', 'n'))
    peak = max(per_day.values(), default=0) or 1
    trend = [{'label': day.strftime('%a'), 'date': day.isoformat(), 'count': per_day.get(day.isoformat(), 0),
              'height': round(per_day.get(day.isoformat(), 0) * 100 / peak), 'today': day == today} for day in days]
    totals['week'] = sum(item['count'] for item in trend)

    month_start = (today - timedelta(days=29)).isoformat()
    top_doctors = list(records.filter(prescription_date__gte=month_start).order_by()
                       .values('doctor__name').annotate(n=Count('id')).order_by('-n')[:5])
    doctor_peak = max((row['n'] for row in top_doctors), default=0) or 1
    for row in top_doctors:
        row['width'] = round(row['n'] * 100 / doctor_peak)

    sample = records.order_by('-prescription_date', '-id').values_list('clinical_json', flat=True)[:INSIGHT_SAMPLE]
    diagnoses = _top_counts((line for clinical in sample for line in _lines(_loads(clinical, {}).get('diagnosis'))), 6)

    recent = []
    for record in records.select_related('patient', 'doctor').order_by('-prescription_date', '-id')[:10]:
        clinical = _loads(record.clinical_json, {})
        recent.append({
            'record': record, 'person': record.person,
            'diagnosis': _clean(' · '.join(_lines(clinical.get('diagnosis'))), 90),
            'medicine_count': len([m for m in _loads(record.medicines_json, []) if isinstance(m, dict) and m.get('name')]),
            'print_url': url_for('saved_doctor_prescription', prescription_id=record.id, auto_print='1'),
        })

    drafts = []
    for draft in DoctorPrescriptionDraft.objects.select_related('patient', 'doctor').order_by('-updated_at', '-id')[:5]:
        fields = _loads(draft.draft_json, {}).get('fields') or {}
        drafts.append({'patient': draft.patient, 'patient_id': draft.patient_id, 'updated_at': draft.updated_at,
                       'doctor': draft.doctor.name if draft.doctor_id else 'Unassigned',
                       'diagnosis': _clean(fields.get('diagnosis') or fields.get('complaints'), 80)})

    return render_template('prescription_dashboard.html', totals=totals, recent=recent, trend=trend,
                           top_doctors=top_doctors, diagnoses=diagnoses, drafts=drafts, today=today_text)


PATIENT_SORTS = {'name': 'Name (A–Z)', 'recent': 'Latest prescription', 'visits': 'Most visits'}


def prescription_patients():
    if not _authenticated():
        return redirect(url_for('login'))
    keyword = request.args.get('q', '').strip()[:120]
    sort = request.args.get('sort', 'name')
    sort = sort if sort in PATIENT_SORTS else 'name'
    only_with_rx = request.args.get('has') == 'rx'

    visits = Patient.objects.annotate(person=_person())
    if keyword:
        matching = Q(name__icontains=keyword) | Q(phone__icontains=keyword)
        number = keyword.upper().removeprefix('AJH').strip()
        if number.isdecimal():
            from .patient_identity import patient_id_from_uhid
            matching |= Q(person=patient_id_from_uhid(number) or -1)
        people = visits.filter(matching).values('person')
        visits = visits.filter(person__in=people)
    latest = visits.order_by().values('person').annotate(latest=Max('id')).values('latest')

    person_rx = DoctorPrescription.objects.annotate(p=_person('patient__')).filter(p=OuterRef('person'))
    patients = Patient.objects.filter(pk__in=latest).annotate(
        person=_person(),
        last_rx=Subquery(person_rx.order_by('-prescription_date', '-id').values('prescription_date')[:1]),
    )
    if only_with_rx:
        patients = patients.filter(last_rx__isnull=False)
    if sort == 'recent':
        patients = patients.order_by(F('last_rx').desc(nulls_last=True), 'name', 'id')
    elif sort == 'visits':
        visit_counts = (Patient.objects.annotate(p=_person()).filter(p=OuterRef('person')).order_by()
                        .values('p').annotate(n=Count('id')).values('n')[:1])
        patients = patients.annotate(visit_total=Subquery(visit_counts)).order_by(F('visit_total').desc(nulls_last=True), 'name', 'id')
    else:
        patients = patients.order_by('name', 'id')

    page = Paginator(patients, 24).get_page(request.args.get('page'))
    stats = person_stats(patient.source_patient_id or patient.id for patient in page)
    entries = [{'patient': patient, 'uhid': patient.source_patient_id or patient.id,
                **stats[patient.source_patient_id or patient.id]} for patient in page]
    return render_template('prescription_patients.html', entries=entries, page=page, keyword=keyword,
                           sort=sort, sorts=PATIENT_SORTS, only_with_rx=only_with_rx)


def patient_prescription_page(patient_id):
    if not _authenticated():
        return redirect(url_for('login'))
    selected = Patient.objects.filter(pk=patient_id).first()
    if selected is None:
        raise Http404('Patient not found')
    uhid = selected.source_patient_id or selected.id
    visits = Patient.objects.annotate(person=_person()).filter(person=uhid)
    patient = visits.order_by('-id').first()
    all_records = (DoctorPrescription.objects.select_related('doctor', 'patient')
                   .annotate(person=_person('patient__')).filter(person=uhid))
    total = all_records.count()
    summary = all_records.aggregate(first=Min('prescription_date'), last=Max('prescription_date'),
                                    doctors=Count('doctor', distinct=True))

    # Medicines and diagnoses across the patient's prescriptions (newest first).
    medicines, diagnoses = {}, []
    newest = all_records.order_by('-prescription_date', '-id')
    latest_vitals = {}
    for record_date, medicines_json, clinical_json, vitals_json in newest.values_list(
            'prescription_date', 'medicines_json', 'clinical_json', 'vitals_json')[:INSIGHT_SAMPLE]:
        if not latest_vitals:
            latest_vitals = {key: value for key, value in _loads(vitals_json, {}).items() if str(value or '').strip()}
            latest_vitals_date = record_date
        for medicine in _loads(medicines_json, []):
            name = str(medicine.get('name') or '').strip() if isinstance(medicine, dict) else ''
            if not name:
                continue
            item = medicines.setdefault(name.casefold(), {'name': name, 'count': 0, 'last_date': record_date,
                                                          'dose': medicine.get('dose') or '', 'duration': medicine.get('duration') or ''})
            item['count'] += 1
        for line in _lines(_loads(clinical_json, {}).get('diagnosis')):
            if not any(line.casefold() == seen['name'].casefold() for seen in diagnoses):
                diagnoses.append({'name': line, 'date': record_date})
    medicine_summary = sorted(medicines.values(), key=lambda item: (-item['count'], item['name'].casefold()))[:12]

    selected_date = request.args.get('date', '').strip()[:10]
    keyword = request.args.get('q', '').strip()[:120]
    records = all_records
    if selected_date:
        records = records.filter(prescription_date=selected_date)
    if keyword:
        records = records.filter(Q(prescription_no__icontains=keyword) | Q(clinical_json__icontains=keyword)
                                 | Q(medicines_json__icontains=keyword) | Q(doctor__name__icontains=keyword))
    filtered = records.count()
    page = Paginator(records.order_by('-prescription_date', '-id'), 10).get_page(request.args.get('page'))
    entries = [prescription_payload(record) for record in page]
    drafts = (DoctorPrescriptionDraft.objects.select_related('doctor', 'patient')
              .annotate(person=_person('patient__')).filter(person=uhid).order_by('-updated_at', '-id'))
    draft_entries = [{'date': draft.updated_at, 'doctor': draft.doctor.name if draft.doctor else 'Unassigned',
                      'patient_id': draft.patient_id,
                      'diagnosis': (_loads(draft.draft_json, {}).get('fields') or {}).get('diagnosis', '')}
                     for draft in drafts]
    return render_template('patient_prescription_history.html', patient=patient, uhid=uhid,
                           entries=entries, page=page, total=total, filtered=filtered,
                           selected_date=selected_date, keyword=keyword, summary=summary,
                           visit_count=visits.count(), drafts=draft_entries,
                           medicine_summary=medicine_summary, diagnoses=diagnoses[:8],
                           latest_vitals=latest_vitals,
                           latest_vitals_date=latest_vitals_date if latest_vitals else '')
