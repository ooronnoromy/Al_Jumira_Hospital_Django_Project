"""Historical starting totals plus classified discharge bills saved after setup."""
import hashlib
import json

from django.db import transaction
from django.db.models import Count, Max, Q
from django.http import HttpResponseNotAllowed
from markupsafe import Markup, escape

from care.models import ClinicSetting
from .compat import redirect, request, url_for
from .models import DischargeBill

SETTING_KEY = 'hospital_procedure_counts'
LIMIT = 1000000000
CATEGORIES = (('nvd', 'Normal Delivery'), ('lucs', 'C-Section'), ('other', 'Other admissions'))


def version(setting):
    return hashlib.sha256((setting.value if setting else '').encode('utf-8')).hexdigest()


def configuration(setting):
    return json.loads(setting.value) if setting and setting.value else None


def recorded_counts(cutoff):
    filters = {}
    for key, kind in (('nvd', 'NVD'), ('lucs', 'LUCS'), ('other', 'Other')):
        match = Q()
        for label in ('Delivery type', 'Admission type'):
            text = f'{label}: {kind}'
            match |= Q(remarks=text) | Q(remarks__startswith=text + '\n')
        if kind == 'Other':
            match |= Q(remarks__startswith='Admission type: Other (')
        filters[key] = Count('pk', filter=match)
    return DischargeBill.objects.filter(pk__gt=cutoff).aggregate(**filters)


def percent_text(value):
    """76.1% / 0% / <0.1%: a tiny share never reads as zero."""
    if value is None:
        return '—'
    if 0 < value < 0.1:
        return '<0.1%'
    return f'{value:.1f}'.rstrip('0').rstrip('.') + '%'


def donut_svg(items, centre, caption):
    """Ring chart shared by the dashboard, Administration and the public homepage.

    Built here (not in a template) because the public site and the workspace use separate
    template folders. Each segment is a circle whose circumference is 100 units, so its dash
    length is its percentage; a small gap separates segments and every segment has a <title>.
    """
    total = sum(item['total'] for item in items)
    shown = [item for item in items if item['total']]
    gap = 0.7 if len(shown) > 1 else 0
    label = ', '.join(f"{item['label']} {percent_text(item['total'] * 100 / total if total else 0)}"
                      for item in items)
    parts = [f'<svg class="pc-donut" viewBox="0 0 42 42" role="img" aria-label="{escape(label)}">',
             '<circle class="pc-donut-track" cx="21" cy="21" r="15.9155"></circle>']
    start = 0.0
    for item in shown:
        share = item['total'] * 100 / total
        length = max(share - gap, 0.35)
        parts.append(
            f'<circle class="pc-donut-segment pc-tone-{escape(item["key"])}" cx="21" cy="21" r="15.9155" '
            f'stroke-dasharray="{length:.3f} {100 - length:.3f}" stroke-dashoffset="{25 - start:.3f}">'
            f'<title>{escape(item["label"])}: {item["total"]:,} ({percent_text(share)})</title></circle>')
        start += share
    size = ' is-long' if len(centre) > 5 else ''
    parts.append(f'<text class="pc-donut-value{size}" x="21" y="19.5">{escape(centre)}</text>'
                 f'<text class="pc-donut-caption" x="21" y="26">{escape(caption)}</text></svg>')
    return Markup(''.join(parts))


def procedure_summary():
    setting = ClinicSetting.objects.filter(pk=SETTING_KEY).first()
    config = configuration(setting)
    added = recorded_counts(config['cutoff'] if config else 0)
    baseline = config['baseline'] if config else added
    items = [dict(key=key, label=label, starting=baseline[key], added=added[key] if config else 0,
                  total=baseline[key] + added[key] if config else added[key]) for key, label in CATEGORIES]
    grand_total = sum(item['total'] for item in items)
    for item in items:
        item['share'] = item['total'] * 100 / grand_total if grand_total else 0
        item['share_text'] = percent_text(item['share'])
    deliveries = [item for item in items if item['key'] != 'other']
    delivery_total = sum(item['total'] for item in deliveries)
    normal_rate = items[0]['total'] * 100 / delivery_total if delivery_total else None
    normal_rate_text = f'{normal_rate:.0f}%' if normal_rate is not None else '—'
    return {
        'configured': config is not None,
        'version': version(setting),
        'started_at': config['started_at'] if config else '',
        'items': items,
        'grand_total': grand_total,
        'delivery_total': delivery_total,
        'normal_rate_text': percent_text(normal_rate),
        'donut': donut_svg(items, f'{grand_total:,}', 'TOTAL'),
        # Public homepage: deliveries only (no "Other admissions").
        'delivery_donut': donut_svg(deliveries, normal_rate_text, 'NORMAL'),
    }


def save_procedure_counts():
    from .legacy_views import add_system_log, current_timestamp_text, isadmin
    if not isadmin():
        return redirect(url_for('login'))
    if request.method != 'POST':
        return HttpResponseNotAllowed(['POST'])
    try:
        baseline = {}
        for key, label in CATEGORIES:
            value = request.form.get('start_' + key, '').strip()
            if not value.isascii() or not value.isdigit() or len(value) > 10 or int(value) > LIMIT:
                raise ValueError(f'{label}: enter a whole number between 0 and {LIMIT:,}.')
            baseline[key] = int(value)
        with transaction.atomic():
            setting, _ = ClinicSetting.objects.get_or_create(pk=SETTING_KEY, defaults={'value': ''})
            setting = ClinicSetting.objects.select_for_update().get(pk=setting.pk)
            if request.form.get('version') != version(setting):
                raise ValueError('Another administrator changed the starting counts. Refresh and try again.')
            config = configuration(setting)
            previous = config['baseline'] if config else None
            if config is None:
                config = {'cutoff': DischargeBill.objects.aggregate(last=Max('pk'))['last'] or 0,
                          'started_at': current_timestamp_text(), 'revision': 0}
            config.update(baseline=baseline, revision=config['revision'] + 1)
            setting.value = json.dumps(config, sort_keys=True)
            setting.save(update_fields=['value'])
            add_system_log(f'Delivery/admission starting counts updated: {previous} -> {baseline}')
    except ValueError as error:
        return redirect(url_for('admin_portal', counts_error=str(error)) + '#procedure-counts')
    return redirect(url_for('admin_portal', counts_success='Starting counts saved. New discharge bills update the totals automatically.')
                    + '#procedure-counts')
