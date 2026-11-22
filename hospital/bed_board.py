"""Bed Board: wards and beds with live status, linked to admissions and discharge.

Occupancy is never stored: a bed is occupied while an admission with status 'Admitted' has
the bed's label in admissions.room_number, the rule the admission form already used. A bed
shows Cleaning once its last patient was discharged after the bed was last marked ready, so
both discharge paths (discharge button and discharge bill print) are covered unchanged.
"""
import re
from datetime import date

from django.db import transaction
from django.db.models import Max

from .compat import redirect, render_template, request, url_for
from .models import Admission, Bed, BedEvent, Ward

STATUS_INFO = {
    'free': ('Free', 'fa-circle-check'),
    'occupied': ('Occupied', 'fa-bed'),
    'cleaning': ('Cleaning', 'fa-broom'),
    'maintenance': ('Maintenance', 'fa-screwdriver-wrench'),
    'reserved': ('Reserved', 'fa-bookmark'),
}
STATUS_ORDER = ('free', 'occupied', 'cleaning', 'reserved', 'maintenance')
LABEL_PATTERN = re.compile(r'^[A-Za-z0-9][A-Za-z0-9 ./-]{0,39}$')


def now_text():
    from .legacy_views import current_timestamp_text
    return current_timestamp_text()


def actor_name():
    from .legacy_views import get_current_actor
    return get_current_actor()[2]


def ensure_default_beds():
    """First use: create the hospital's existing fixed bed list as wards and beds."""
    if Ward.objects.exists():
        return
    from .legacy_views import BED_NUMBER_OPTIONS
    stamp = now_text()
    for order, label in enumerate(BED_NUMBER_OPTIONS):
        floor = label[0] if label[:1].isdigit() else ''
        ward, _ = Ward.objects.get_or_create(name=f'Floor {floor}' if floor else 'Rooms',
                                             defaults={'floor': floor, 'sort_order': int(floor or 0)})
        Bed.objects.get_or_create(label=label, defaults={'ward': ward, 'sort_order': order,
                                                         'ready_since': stamp, 'updated_at': stamp})


def active_beds():
    ensure_default_beds()
    return list(Bed.objects.filter(is_active=True, ward__is_active=True).select_related('ward'))


def bed_states(beds=None):
    """{label: {bed, status, admission, extra}} for the given (default: all active) beds."""
    beds = active_beds() if beds is None else list(beds)
    labels = [bed.label for bed in beds]
    occupants, extra = {}, {}
    for admission in (Admission.objects.filter(status='Admitted', room_number__in=labels)
                      .select_related('patient', 'doctor').order_by('pk')):
        if admission.room_number in occupants:
            extra[admission.room_number] = extra.get(admission.room_number, 0) + 1
        else:
            occupants[admission.room_number] = admission
    last_discharge = dict(Admission.objects.filter(status='Discharged', room_number__in=labels)
                          .values('room_number').annotate(last=Max('discharged_at')).values_list('room_number', 'last'))
    states = {}
    for bed in beds:
        admission = occupants.get(bed.label)
        if admission:
            status = 'occupied'
        elif bed.status == 'maintenance':
            status = 'maintenance'
        elif bed.status == 'cleaning' or (last_discharge.get(bed.label) or '') > bed.ready_since:
            status = 'cleaning'
        elif bed.status == 'reserved':
            status = 'reserved'
        else:
            status = 'free'
        states[bed.label] = dict(bed=bed, status=status, admission=admission, extra=extra.get(bed.label, 0))
    return states


def occupancy_summary():
    counts = dict.fromkeys(STATUS_ORDER, 0)
    for state in bed_states().values():
        counts[state['status']] += 1
    total = sum(counts.values())
    in_service = total - counts['maintenance']
    return dict(counts=counts, total=total, in_service=in_service,
                occupied_pct=round(counts['occupied'] / in_service * 100) if in_service else 0)


# ----- Admission form integration -------------------------------------------------------

def admission_bed_options():
    """(labels in board order, {label: reason} for beds that cannot take a new patient now)."""
    states = bed_states()
    unavailable = {label: STATUS_INFO[state['status']][0] for label, state in states.items()
                   if state['status'] in ('cleaning', 'maintenance')}
    reserved = {label: state['bed'].reserved_for for label, state in states.items() if state['status'] == 'reserved'}
    return list(states), unavailable, reserved


def lock_bed_for_admission(label):
    """Lock the chosen bed for this request; return (bed, error message)."""
    ensure_default_beds()
    bed = (Bed.objects.select_for_update().select_related('ward')
           .filter(label=label, is_active=True, ward__is_active=True).first())
    if not bed:
        return None, 'Please select a valid bed number.'
    status = bed_states([bed])[label]['status']
    if status == 'cleaning':
        return None, f'Bed {label} is waiting for cleaning. Mark it ready on the Bed Board first.'
    if status == 'maintenance':
        return None, f'Bed {label} is under maintenance. Choose another bed.'
    return bed, None


def record_admission(bed, admission_id, patient_name):
    """A new admission starts a fresh stay: clear any reservation and cleaning state."""
    stamp = now_text()
    bed.status, bed.reserved_for, bed.ready_since, bed.updated_at, bed.updated_by = 'ready', '', stamp, stamp, actor_name()
    bed.save(update_fields=['status', 'reserved_for', 'ready_since', 'updated_at', 'updated_by'])
    log(bed, 'admitted', f'{patient_name} admitted', admission_id)


def log(bed, action, detail='', admission_id=None):
    BedEvent.objects.create(bed=bed, action=action, detail=detail[:255], admission_id=admission_id,
                            actor=actor_name(), created_at=now_text())


# ----- Pages ----------------------------------------------------------------------------

def signed_in():
    from .legacy_views import isadmin, isuser
    return isadmin() or isuser()


def days_admitted(admission, today):
    try:
        return max((today - date.fromisoformat((admission.admission_date or '')[:10])).days, 0) + 1
    except ValueError:
        return None


def bed_board():
    from .legacy_views import current_calendar_date_text, format_uhid, isadmin
    if not signed_in():
        return redirect(url_for('login'))
    today = date.fromisoformat(current_calendar_date_text())
    states = bed_states()
    status_filter = request.args.get('status', '')
    status_filter = status_filter if status_filter in STATUS_INFO else ''
    ward_filter = request.args.get('ward', '')
    counts = dict.fromkeys(STATUS_ORDER, 0)
    wards = {}
    for label, state in states.items():
        counts[state['status']] += 1
        bed, admission = state['bed'], state['admission']
        group = wards.setdefault(bed.ward_id, dict(ward=bed.ward, beds=[], counts=dict.fromkeys(STATUS_ORDER, 0)))
        group['counts'][state['status']] += 1
        if status_filter and state['status'] != status_filter:
            continue
        tile = dict(label=label, status=state['status'], status_label=STATUS_INFO[state['status']][0],
                    icon=STATUS_INFO[state['status']][1], note=bed.note, reserved_for=bed.reserved_for,
                    extra=state['extra'], since=bed.updated_at)
        if admission:
            tile.update(patient=admission.patient.name, uhid=format_uhid(admission.patient.source_patient_id or admission.patient_id),
                        admitted=(admission.admission_date or '')[:10], days=days_admitted(admission, today),
                        doctor=admission.doctor.name if admission.doctor else '', admission_id=admission.pk)
        group['beds'].append(tile)
    groups = sorted(wards.values(), key=lambda g: (g['ward'].sort_order, g['ward'].name.lower()))
    for group in groups:
        group['in_service'] = sum(group['counts'].values()) - group['counts']['maintenance']
    if ward_filter.isdigit():
        groups = [g for g in groups if str(g['ward'].pk) == ward_filter]
    labels = set(states)
    unplaced = (Admission.objects.filter(status='Admitted').exclude(room_number__in=labels)
                .select_related('patient').order_by('pk'))
    total = sum(counts.values())
    in_service = total - counts['maintenance']
    return render_template(
        'bed_board.html', groups=groups, counts=counts, total=total, status_info=STATUS_INFO, status_order=STATUS_ORDER,
        occupied_pct=round(counts['occupied'] / in_service * 100) if in_service else 0,
        free_beds=[label for label, state in states.items() if state['status'] in ('free', 'reserved')],
        all_wards=[g['ward'] for g in sorted(wards.values(), key=lambda g: (g['ward'].sort_order, g['ward'].name.lower()))],
        status_filter=status_filter, ward_filter=ward_filter, unplaced=list(unplaced),
        recent=BedEvent.objects.select_related('bed')[:12], admin=isadmin(),
        message=request.args.get('message', ''), success=request.args.get('success', ''),
    )


def bed_board_action():
    from .legacy_views import add_log
    if not signed_in():
        return redirect(url_for('login'))
    if request.method != 'POST':
        return redirect(url_for('bed_board'))
    action, label = request.form.get('action', ''), request.form.get('bed', '').strip()
    back = {key: request.form.get(key) for key in ('ward', 'status') if request.form.get(key)}

    def done(**result):
        return redirect(url_for('bed_board', **back, **result))

    ensure_default_beds()
    with transaction.atomic():
        target = request.form.get('target', '').strip() if action == 'move' else ''
        locked = {bed.label: bed for bed in Bed.objects.select_for_update().select_related('ward')
                  .filter(label__in=[label, target], is_active=True, ward__is_active=True).order_by('label')}
        bed = locked.get(label)
        if not bed:
            return done(message='Bed not found. Refresh the board and try again.')
        state = bed_states([bed])[label]
        stamp, by = now_text(), actor_name()

        def save(status, **fields):
            bed.status, bed.updated_at, bed.updated_by = status, stamp, by
            for name, value in fields.items():
                setattr(bed, name, value)
            bed.save()

        if action in ('ready', 'cleaning', 'maintenance', 'reserve') and state['status'] == 'occupied':
            return done(message=f'Bed {label} has a patient. Move or discharge the patient first.')
        if action == 'ready':
            save('ready', reserved_for='', note='', ready_since=stamp)
            log(bed, 'ready', 'Marked ready')
            return done(success=f'Bed {label} is ready for the next patient.')
        if action == 'cleaning':
            save('cleaning')
            log(bed, 'cleaning', 'Sent for cleaning')
            return done(success=f'Bed {label} marked for cleaning.')
        if action == 'maintenance':
            note = request.form.get('note', '').strip()[:200]
            save('maintenance', note=note, reserved_for='')
            log(bed, 'maintenance', note or 'Out of service')
            return done(success=f'Bed {label} is out of service.')
        if action == 'reserve':
            name = request.form.get('reserved_for', '').strip()[:120]
            if state['status'] != 'free':
                return done(message=f'Only a free bed can be reserved. Bed {label} is {state["status"]}.')
            if not name:
                return done(message='Enter who the bed is reserved for.')
            save('reserved', reserved_for=name)
            log(bed, 'reserved', f'Reserved for {name}')
            return done(success=f'Bed {label} reserved for {name}.')
        if action == 'move':
            new_bed = locked.get(target)
            if state['status'] != 'occupied':
                return done(message=f'Bed {label} has no admitted patient to move.')
            if not new_bed or target == label:
                return done(message='Choose a different, valid bed to move the patient to.')
            new_status = bed_states([new_bed])[target]['status']
            if new_status not in ('free', 'reserved'):
                return done(message=f'Bed {target} is not free ({new_status}).')
            admission = (Admission.objects.select_for_update().select_related('patient')
                         .filter(pk=state['admission'].pk, status='Admitted', room_number=label).first())
            if not admission:
                return done(message='This admission changed meanwhile. Refresh the board and try again.')
            ward = 'Cabin' if target.lower().startswith('cabin') else 'Room'
            Admission.objects.filter(pk=admission.pk).update(room_number=target, ward=ward)
            save('cleaning')
            new_bed.status, new_bed.reserved_for, new_bed.ready_since = 'ready', '', stamp
            new_bed.updated_at, new_bed.updated_by = stamp, by
            new_bed.save()
            log(bed, 'moved_out', f'{admission.patient.name} moved to bed {target}', admission.pk)
            log(new_bed, 'moved_in', f'{admission.patient.name} moved from bed {label}', admission.pk)
            add_log(admission.patient_id, f'Bed changed from {label} to {target}')
            return done(success=f'{admission.patient.name} moved from bed {label} to bed {target}.')
    return done(message='Unknown action.')


def clean_label(text):
    label = re.sub(r'\s+', ' ', (text or '').strip())
    return label if LABEL_PATTERN.match(label) else None


def bed_setup():
    from django.http import HttpResponseForbidden
    from .legacy_views import isadmin
    if not signed_in():
        return redirect(url_for('login'))
    if not isadmin():
        return HttpResponseForbidden('Ward and bed setup is available to administrators only.')
    ensure_default_beds()
    if request.method == 'POST':
        with transaction.atomic():
            message, success = setup_action(request.form)
        return redirect(url_for('bed_setup', message=message or None, success=success or None))
    states = bed_states(Bed.objects.select_related('ward'))
    used_labels = set(Admission.objects.filter(room_number__in=list(states)).values_list('room_number', flat=True))
    wards = []
    for ward in Ward.objects.all():
        beds = [dict(bed=state['bed'], status=state['status'], used=label in used_labels)
                for label, state in states.items() if state['bed'].ward_id == ward.pk]
        wards.append(dict(ward=ward, beds=beds, occupied=sum(b['status'] == 'occupied' for b in beds)))
    return render_template('bed_setup.html', wards=wards, kinds=Ward.KIND_CHOICES,
                           message=request.args.get('message', ''), success=request.args.get('success', ''))


def setup_action(form):
    """Apply one setup form; return (error message, success message)."""
    from decimal import Decimal, InvalidOperation
    action = form.get('action', '')
    stamp = now_text()

    def ward_fields():
        name = re.sub(r'\s+', ' ', form.get('name', '').strip())[:80]
        kind = form.get('kind', 'general')
        try:
            charge = Decimal(form.get('daily_charge') or '0')
            order = int(form.get('sort_order') or 0)
        except (InvalidOperation, ValueError):
            raise ValueError('Enter a valid daily charge and display order.')
        if not name:
            raise ValueError('Enter a ward name.')
        if kind not in dict(Ward.KIND_CHOICES) or not charge.is_finite() or charge < 0 or charge >= Decimal('1e8') or not 0 <= order <= 9999:
            raise ValueError('Check the ward type, daily charge and display order.')
        return dict(name=name, kind=kind, floor=form.get('floor', '').strip()[:40], daily_charge=charge, sort_order=order)

    try:
        if action in ('add_ward', 'edit_ward'):
            fields = ward_fields()
            ward = Ward.objects.filter(pk=form.get('ward_id')).first() if action == 'edit_ward' else Ward()
            if ward is None:
                return 'Ward not found.', ''
            if Ward.objects.filter(name__iexact=fields['name']).exclude(pk=ward.pk).exists():
                return f'A ward named {fields["name"]} already exists.', ''
            for name, value in fields.items():
                setattr(ward, name, value)
            ward.save()
            return '', f'Ward {ward.name} saved.'
        if action == 'toggle_ward':
            ward = Ward.objects.filter(pk=form.get('ward_id')).first()
            if not ward:
                return 'Ward not found.', ''
            if ward.is_active and any(s['status'] == 'occupied' for s in bed_states(ward.beds.filter(is_active=True)).values()):
                return f'{ward.name} has admitted patients. Move them before closing the ward.', ''
            ward.is_active = not ward.is_active
            ward.save(update_fields=['is_active'])
            return '', f'{ward.name} {"reopened" if ward.is_active else "closed"}.'
        if action == 'add_beds':
            ward = Ward.objects.filter(pk=form.get('ward_id')).first()
            if not ward:
                return 'Choose a ward for the new beds.', ''
            raw = [part for part in re.split(r'[,\n]', form.get('labels', '')) if part.strip()]
            labels = [clean_label(part) for part in raw]
            if not raw or None in labels:
                return 'Bed names may use letters, numbers, spaces, ".", "/" and "-" (up to 40 characters).', ''
            existing = set(Bed.objects.filter(label__in=labels).values_list('label', flat=True))
            order = (ward.beds.aggregate(m=Max('sort_order'))['m'] or 0) + 1
            created = []
            for label in dict.fromkeys(labels):
                if label not in existing:
                    Bed.objects.create(ward=ward, label=label, sort_order=order, ready_since=stamp, updated_at=stamp,
                                       updated_by=actor_name())
                    created.append(label)
                    order += 1
            skipped = f' Already existed: {", ".join(sorted(existing))}.' if existing else ''
            return ('', f'Added {len(created)} bed{"s" if len(created) != 1 else ""} to {ward.name}.{skipped}') if created \
                else ('No new beds added.' + skipped, '')
        if action in ('edit_bed', 'toggle_bed'):
            bed = Bed.objects.select_for_update().filter(pk=form.get('bed_id')).first()
            if not bed:
                return 'Bed not found.', ''
            occupied = bed_states([bed])[bed.label]['status'] == 'occupied'
            if action == 'toggle_bed':
                if bed.is_active and occupied:
                    return f'Bed {bed.label} has a patient. Move the patient first.', ''
                bed.is_active = not bed.is_active
                bed.updated_at, bed.updated_by = stamp, actor_name()
                bed.save()
                return '', f'Bed {bed.label} {"back in use" if bed.is_active else "removed from the board"}.'
            label = clean_label(form.get('label'))
            ward = Ward.objects.filter(pk=form.get('ward_id')).first()
            try:
                order = int(form.get('sort_order') or 0)
            except ValueError:
                order = -1
            if not label or not ward or not 0 <= order <= 9999:
                return 'Check the bed name, ward and display order.', ''
            if label != bed.label:
                if Admission.objects.filter(room_number=bed.label).exists():
                    return (f'Bed {bed.label} appears on past admissions, so its name stays. '
                            'Remove it from the board and add a new bed instead.'), ''
                if Bed.objects.filter(label=label).exclude(pk=bed.pk).exists():
                    return f'A bed named {label} already exists.', ''
            bed.label, bed.ward, bed.sort_order = label, ward, order
            bed.updated_at, bed.updated_by = stamp, actor_name()
            bed.save()
            return '', f'Bed {bed.label} saved.'
    except ValueError as error:
        return str(error), ''
    return 'Unknown action.', ''
