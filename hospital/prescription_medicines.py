"""A prescription medicine catalog independent of pharmacy stock and billing."""
import json
from collections import Counter
from datetime import timedelta

from django import forms
from django.core.paginator import Paginator
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.http import Http404, QueryDict
from django.utils import timezone
from django.utils.http import urlencode

from .compat import jsonify, redirect, render_template, request, url_for
from .models import (DoctorPrescription, DoctorPrescriptionDraft, MedicineTransaction,
                     PrescriptionMedicine, PrescriptionShortcut)
from .prescription_records import _authenticated


def add_catalog_names(names):
    added = 0
    for value in names:
        if not isinstance(value, str):
            continue
        name = ' '.join(value.split())[:200]
        if name:
            _, created = PrescriptionMedicine.objects.get_or_create(name_key=name.casefold(), defaults={'name': name})
            added += int(created)
    return added


def import_existing_medicines():
    added = add_catalog_names(MedicineTransaction.objects.order_by().values_list('medicine_name', flat=True).distinct())
    sources = [(DoctorPrescription.objects.values_list('medicines_json', flat=True), False),
               (DoctorPrescriptionDraft.objects.values_list('draft_json', flat=True), True),
               (PrescriptionShortcut.objects.filter(kind='template').values_list('data_json', flat=True), True)]
    for rows, nested in sources:
        for raw in rows.iterator():
            try:
                data = json.loads(raw or ('{}' if nested else '[]'))
                items = data.get('medicines', []) if nested and isinstance(data, dict) else data
                if isinstance(items, list):
                    added += add_catalog_names(item.get('name') for item in items if isinstance(item, dict))
            except (ValueError, TypeError):
                continue
    return added


class MedicineForm(forms.ModelForm):
    class Meta:
        model = PrescriptionMedicine
        fields = ['name', 'generic_name', 'strength', 'dosage_form', 'manufacturer', 'notes', 'is_active']

    def clean_name(self):
        name = ' '.join(self.cleaned_data['name'].split())
        existing = PrescriptionMedicine.objects.filter(name_key=name.casefold())
        if self.instance.pk:
            existing = existing.exclude(pk=self.instance.pk)
        if existing.exists():
            raise forms.ValidationError('This medicine is already in the catalog. Edit its existing entry instead.')
        return name


def catalog_options():
    return list(PrescriptionMedicine.objects.filter(is_active=True).values('id', 'name', 'generic_name', 'strength', 'dosage_form'))


PAGE_SIZE = 24
FILTER_KEYS = ('q', 'status', 'form', 'letter', 'details', 'sort', 'page')
SORTS = {'name': ('name', 'id'), 'name_desc': ('-name', '-id'),
         'newest': ('-created_at', '-id'), 'updated': ('-updated_at', '-id')}
MISSING_DETAILS = Q(generic_name='') | Q(strength='') | Q(dosage_form='')
# (words found in the dosage form, icon, colour tone)
FORM_LOOKS = [(('tablet', 'tab'), 'fa-tablets', 'blue'), (('capsule', 'cap'), 'fa-capsules', 'red'),
              (('syrup', 'suspension', 'solution', 'drop', 'liquid'), 'fa-prescription-bottle', 'amber'),
              (('injection', 'infusion', 'vial', 'ampoule', 'inj'), 'fa-syringe', 'green'),
              (('cream', 'ointment', 'gel', 'lotion'), 'fa-pump-medical', 'violet'),
              (('inhaler', 'spray', 'nebul'), 'fa-wind', 'teal')]


def form_look(dosage_form):
    text = (dosage_form or '').casefold()
    for words, icon, tone in FORM_LOOKS:
        if any(word in text for word in words):
            return icon, tone
    return 'fa-pills', 'navy'


def _filters(source):
    """The catalog filters from a query mapping, cleaned."""
    values = {key: (source.get(key) or '').strip()[:200] for key in FILTER_KEYS}
    if values['status'] not in ('active', 'inactive'):
        values['status'] = ''
    if values['sort'] not in SORTS:
        values['sort'] = 'name'
    if values['details'] != 'missing':
        values['details'] = ''
    letter = values['letter'][:1].upper()
    values['letter'] = letter if letter == '#' or ('A' <= letter <= 'Z') else ''
    if not values['page'].isdigit():
        values['page'] = ''
    return values


def _catalog_url(values, **changes):
    params = {**values, **changes}
    if params.get('sort') == 'name':
        params['sort'] = ''
    return url_for('prescription_medicines', **{key: value or None for key, value in params.items()})


def _render_catalog(form=None, status=200):
    values = _filters(request.args)
    keyword, state = values['q'], values['status']
    rows = PrescriptionMedicine.objects.all()
    if keyword:
        rows = rows.filter(Q(name__icontains=keyword) | Q(generic_name__icontains=keyword)
                           | Q(manufacturer__icontains=keyword) | Q(strength__icontains=keyword)
                           | Q(dosage_form__icontains=keyword))
    if state:
        rows = rows.filter(is_active=state == 'active')
    if values['form']:
        rows = rows.filter(dosage_form__iexact=values['form'])
    if values['details']:
        rows = rows.filter(MISSING_DETAILS)
    if values['letter'] == '#':
        rows = rows.exclude(name__regex=r'^[A-Za-z]')
    elif values['letter']:
        rows = rows.filter(name__istartswith=values['letter'])
    page = Paginator(rows.order_by(*SORTS[values['sort']]), PAGE_SIZE).get_page(values['page'] or None)
    page.object_list = list(page.object_list)
    for medicine in page.object_list:
        medicine.icon, medicine.tone = form_look(medicine.dosage_form)

    everything = PrescriptionMedicine.objects.all()
    total = everything.count()
    active = everything.filter(is_active=True).count()
    forms_seen, labels = Counter(), {}
    for value in everything.exclude(dosage_form='').values_list('dosage_form', flat=True):
        key = ' '.join(value.split()).casefold()
        if key:
            forms_seen[key] += 1
            labels.setdefault(key, ' '.join(value.split()))
    form_facets = [{'label': labels[key], 'count': count, 'icon': form_look(key)[0],
                    'selected': key == values['form'].casefold()} for key, count in forms_seen.most_common(8)]
    initials = {name[:1].upper() for name in everything.values_list('name', flat=True) if name}
    letters = [{'letter': letter, 'has': letter in initials, 'selected': letter == values['letter']}
               for letter in 'ABCDEFGHIJKLMNOPQRSTUVWXYZ']
    if any(not ('A' <= initial <= 'Z') for initial in initials):
        letters.append({'letter': '#', 'has': True, 'selected': values['letter'] == '#'})
    current = {key: values[key] for key in FILTER_KEYS if key != 'page'}
    filtered = any(values[key] for key in ('q', 'status', 'form', 'letter', 'details'))
    return render_template(
        'prescription_medicines.html', form=form or MedicineForm(initial={'is_active': True}),
        page=page, keyword=keyword, state=state, filters=values, filtered=filtered,
        filter_url=lambda **changes: _catalog_url(current, **changes),
        back_query=urlencode({key: value for key, value in values.items() if value}),
        total=total, active=active, inactive=total - active,
        active_percent=round(active * 100 / total) if total else 0,
        incomplete=everything.filter(MISSING_DETAILS).count(),
        recent=everything.filter(created_at__gte=timezone.now() - timedelta(days=30)).count(),
        form_facets=form_facets, letters=letters,
        notice=request.args.get('notice', ''), imported=request.args.get('added', '0')), status


def _back_to_catalog(**extra):
    """Return to the list the user came from (same search, filters and page)."""
    values = _filters(QueryDict(request.form.get('back', '')[:1000]))
    return redirect(_catalog_url(values, **extra))


def prescription_medicines():
    if not _authenticated():
        return redirect(url_for('login'))
    form = None
    entry_id = request.args.get('edit', '')
    if entry_id:
        entry = PrescriptionMedicine.objects.filter(pk=entry_id).first() if entry_id.isdigit() and len(entry_id) < 10 else None
        if entry is None:
            raise Http404('Medicine not found')
        form = MedicineForm(instance=entry)
    return _render_catalog(form)


def save_prescription_medicine():
    if not _authenticated():
        return redirect(url_for('login'))
    entry_id = request.form.get('medicine_id', '')
    entry = None
    if entry_id:
        entry = PrescriptionMedicine.objects.filter(pk=entry_id).first() if entry_id.isdigit() and len(entry_id) < 10 else None
        if entry is None:
            raise Http404('Medicine not found')
    form = MedicineForm(request.form, instance=entry)
    if form.is_valid():
        try:
            with transaction.atomic():
                medicine = form.save()
                from .legacy_views import add_system_log
                add_system_log(f'Prescription medicine saved: {medicine.name}')
            return _back_to_catalog(notice='saved')
        except IntegrityError:
            form.add_error('name', 'This medicine is already in the catalog.')
    return _render_catalog(form, 400)


def import_prescription_medicines():
    if not _authenticated():
        return redirect(url_for('login'))
    with transaction.atomic():
        added = import_existing_medicines()
    return redirect(url_for('prescription_medicines', notice='imported', added=added))


def toggle_prescription_medicine():
    """Switch one medicine on or off for prescribing."""
    wants_json = request.headers.get('X-Requested-With') == 'XMLHttpRequest'
    if not _authenticated():
        return (jsonify({'success': False, 'error': 'Authentication required.'}), 401) if wants_json else redirect(url_for('login'))
    entry_id = request.form.get('medicine_id', '')
    entry = PrescriptionMedicine.objects.filter(pk=entry_id).first() if entry_id.isdigit() and len(entry_id) < 10 else None
    if entry is None:
        raise Http404('Medicine not found')
    entry.is_active = not entry.is_active
    entry.save(update_fields=['is_active', 'updated_at'])
    from .legacy_views import add_system_log
    add_system_log(f"Prescription medicine {'enabled' if entry.is_active else 'disabled'}: {entry.name}")
    if wants_json:
        total = PrescriptionMedicine.objects.count()
        active = PrescriptionMedicine.objects.filter(is_active=True).count()
        return jsonify({'success': True, 'is_active': entry.is_active, 'total': total, 'active': active,
                        'inactive': total - active})
    return _back_to_catalog(notice='updated')


def prescription_medicine_options():
    if not _authenticated():
        return jsonify({'success': False, 'error': 'Authentication required.'}), 401
    response = jsonify({'success': True, 'medicines': catalog_options()})
    response['Cache-Control'] = 'no-store'
    return response
