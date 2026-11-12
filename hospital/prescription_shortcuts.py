"""One-click prescription shortcuts for doctors.

* Templates: a named set of notes, tests, medicines, advice and follow-up that a doctor
  applies with one click. Private to the account that made it unless shared.
* Quick phrases: a doctor's own one-click text for a note field (complaints, diagnosis…).
* Suggestions: learned from recent saved prescriptions — the most used phrases, tests and
  medicines, and each medicine's usual dose / duration / instruction.
"""
import json
from collections import Counter, defaultdict

from django.db.models import F, Q

from .compat import jsonify, request
from .models import DoctorPrescription, PrescriptionShortcut

NOTE_FIELDS = ('complaints', 'presentIllness', 'findings', 'diagnosis', 'investigations', 'advice', 'followup')
PHRASE_FIELDS = ('complaints', 'presentIllness', 'findings', 'diagnosis', 'advice', 'followup')
CLINICAL_KEYS = {  # stored clinical_json key -> form field id
    'complaints': 'complaints', 'present_illness': 'presentIllness', 'findings': 'findings',
    'diagnosis': 'diagnosis', 'advice': 'advice', 'followup': 'followup',
}
MEDICINE_KEYS = ('name', 'dose', 'duration', 'instruction')
NAME_LIMIT = 80
PHRASE_LIMIT = 200
FIELD_LIMIT = 4000
MAX_MEDICINES = 40
MAX_TEMPLATES_PER_ACCOUNT = 200
MAX_PHRASES_PER_ACCOUNT = 400
SUGGESTION_SAMPLE = 500  # most recent prescriptions used to learn suggestions
SUGGESTION_TOP = 14


def _actor():
    from .legacy_views import get_current_actor, isadmin, isuser
    if not (isadmin() or isuser()):
        return None
    user_id, role, name = get_current_actor()
    try:
        return {'id': int(user_id), 'role': role, 'name': name or '', 'admin': isadmin()}
    except (TypeError, ValueError):
        return None


def _now():
    from .legacy_views import current_timestamp_text
    return current_timestamp_text()


def _clean(value, limit):
    return str(value if value is not None else '').strip()[:limit]


def _loads(text, default):
    try:
        value = json.loads(text or '')
    except (TypeError, ValueError):
        return default
    return value if isinstance(value, type(default)) else default


def _is_owner(shortcut, actor):
    return shortcut.owner_role == actor['role'] and shortcut.owner_id == actor['id']


def _visible(actor):
    mine = Q(owner_role=actor['role'], owner_id=actor['id'])
    return PrescriptionShortcut.objects.filter(mine | Q(kind='template', is_shared=True))


def _clean_template_data(data):
    data = data if isinstance(data, dict) else {}
    raw_fields = data.get('fields') if isinstance(data.get('fields'), dict) else {}
    fields = {key: _clean(raw_fields.get(key), FIELD_LIMIT) for key in NOTE_FIELDS}
    fields = {key: value for key, value in fields.items() if value}
    medicines = []
    for item in data.get('medicines') or []:
        if isinstance(item, dict):
            medicine = {key: _clean(item.get(key), 200) for key in MEDICINE_KEYS}
            if medicine['name']:
                medicines.append(medicine)
    return {'fields': fields, 'medicines': medicines[:MAX_MEDICINES]}


def _payload(shortcut, actor):
    data = _loads(shortcut.data_json, {})
    item = {
        'id': shortcut.id, 'kind': shortcut.kind, 'name': shortcut.name,
        'is_shared': shortcut.is_shared, 'use_count': shortcut.use_count,
        'owner_name': shortcut.owner_name, 'mine': _is_owner(shortcut, actor),
        'can_edit': _is_owner(shortcut, actor) or actor['admin'],
    }
    if shortcut.kind == 'phrase':
        item['field'] = data.get('field', '')
    else:
        item.update(_clean_template_data(data))
    return item


def _lines(text):
    for line in str(text or '').replace('\r', '\n').split('\n'):
        line = line.strip(' \t-•*').strip()
        if 1 < len(line) <= 120:
            yield line


def _suggestions():
    """Most used phrases / tests / medicines, and each medicine's usual dose, from recent prescriptions."""
    phrases = {field: Counter() for field in PHRASE_FIELDS}
    labels = {}
    tests = Counter()
    medicine_counts = Counter()
    medicine_details = defaultdict(Counter)
    rows = (DoctorPrescription.objects.order_by('-id')
            .values_list('clinical_json', 'medicines_json')[:SUGGESTION_SAMPLE])

    def count(counter, text):
        key = text.lower()
        counter[key] += 1
        labels.setdefault(key, text)

    for clinical_json, medicines_json in rows:
        clinical = _loads(clinical_json, {})
        for stored_key, field in CLINICAL_KEYS.items():
            for line in _lines(clinical.get(stored_key)):
                count(phrases[field], line)
        for line in _lines(clinical.get('investigations')):
            count(tests, line)
        for medicine in _loads(medicines_json, []):
            if not isinstance(medicine, dict):
                continue
            name = _clean(medicine.get('name'), 200)
            if not name:
                continue
            count(medicine_counts, name)
            detail = tuple(_clean(medicine.get(key), 200) for key in ('dose', 'duration', 'instruction'))
            if any(detail):
                medicine_details[name.lower()][detail] += 1

    def top(counter):
        return [labels[key] for key, _ in counter.most_common(SUGGESTION_TOP)]

    defaults = {}
    for key, details in medicine_details.items():
        dose, duration, instruction = details.most_common(1)[0][0]
        defaults[key] = {'dose': dose, 'duration': duration, 'instruction': instruction}
    return {
        'phrases': {field: top(counter) for field, counter in phrases.items()},
        'tests': top(tests),
        'medicines': top(medicine_counts),
        'medicine_defaults': defaults,
    }


def prescription_shortcuts():
    """GET: the doctor's templates, shared templates, own quick phrases and learned suggestions."""
    actor = _actor()
    if not actor:
        return jsonify({'success': False, 'error': 'Authentication required.'}), 401
    shortcuts = _visible(actor).order_by('-use_count', 'name')
    items = [_payload(shortcut, actor) for shortcut in shortcuts]
    return jsonify({
        'success': True,
        'templates': [item for item in items if item['kind'] == 'template'],
        'phrases': [item for item in items if item['kind'] == 'phrase'],
        'suggestions': _suggestions(),
    })


def save_prescription_shortcut():
    """POST JSON {id?, kind, name, is_shared, data|field}: create or update a template / quick phrase."""
    actor = _actor()
    if not actor:
        return jsonify({'success': False, 'error': 'Authentication required.'}), 401
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return jsonify({'success': False, 'error': 'Invalid data.'}), 400
    kind = payload.get('kind') if payload.get('kind') in ('template', 'phrase') else 'template'
    name = _clean(payload.get('name'), PHRASE_LIMIT if kind == 'phrase' else NAME_LIMIT)
    if not name:
        return jsonify({'success': False, 'error': 'Enter a name.' if kind == 'template' else 'Enter the phrase text.'}), 400

    if kind == 'phrase':
        field = payload.get('field')
        if field not in PHRASE_FIELDS:
            return jsonify({'success': False, 'error': 'Choose where this phrase belongs.'}), 400
        data = {'field': field}
    else:
        data = _clean_template_data(payload.get('data'))
        if not data['fields'] and not data['medicines']:
            return jsonify({'success': False, 'error': 'The template is empty. Fill in notes, tests or medicines first.'}), 400

    shortcut_id = str(payload.get('id') or '').strip()
    if shortcut_id:
        if not shortcut_id.isdigit():
            return jsonify({'success': False, 'error': 'Invalid template.'}), 400
        shortcut = PrescriptionShortcut.objects.filter(pk=int(shortcut_id), kind=kind).first()
        if not shortcut:
            return jsonify({'success': False, 'error': 'Template not found.'}), 404
        if not (_is_owner(shortcut, actor) or actor['admin']):
            return jsonify({'success': False, 'error': 'Only the doctor who made this template can change it.'}), 403
    else:
        owned = PrescriptionShortcut.objects.filter(owner_role=actor['role'], owner_id=actor['id'], kind=kind)
        if kind == 'phrase':
            duplicate = next((item for item in owned if item.name.lower() == name.lower()
                              and _loads(item.data_json, {}).get('field') == data['field']), None)
            if duplicate:
                return jsonify({'success': True, 'item': _payload(duplicate, actor)})
        limit = MAX_PHRASES_PER_ACCOUNT if kind == 'phrase' else MAX_TEMPLATES_PER_ACCOUNT
        if owned.count() >= limit:
            return jsonify({'success': False, 'error': f'You can keep up to {limit} items. Delete some first.'}), 400
        shortcut = PrescriptionShortcut(kind=kind, owner_role=actor['role'], owner_id=actor['id'],
                                        owner_name=actor['name'], created_at=_now())
    shortcut.name = name
    shortcut.data_json = json.dumps(data, ensure_ascii=False)
    shortcut.is_shared = kind == 'template' and bool(payload.get('is_shared'))
    shortcut.updated_at = _now()
    shortcut.save()
    return jsonify({'success': True, 'item': _payload(shortcut, actor)})


def delete_prescription_shortcut(shortcut_id):
    """POST: delete one of the doctor's own templates or phrases (administrators may delete any)."""
    actor = _actor()
    if not actor:
        return jsonify({'success': False, 'error': 'Authentication required.'}), 401
    shortcut = PrescriptionShortcut.objects.filter(pk=shortcut_id).first()
    if not shortcut:
        return jsonify({'success': False, 'error': 'Template not found.'}), 404
    if not (_is_owner(shortcut, actor) or actor['admin']):
        return jsonify({'success': False, 'error': 'Only the doctor who made this template can delete it.'}), 403
    shortcut.delete()
    return jsonify({'success': True})


def use_prescription_shortcut(shortcut_id):
    """POST: count a template use so the most used templates appear first."""
    actor = _actor()
    if not actor:
        return jsonify({'success': False, 'error': 'Authentication required.'}), 401
    updated = _visible(actor).filter(pk=shortcut_id, kind='template').update(use_count=F('use_count') + 1)
    return jsonify({'success': bool(updated)})
