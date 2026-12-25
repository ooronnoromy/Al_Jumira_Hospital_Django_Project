"""Administrator settings for the workspace notifications (hospital/notifications.py).

Saved as one JSON value in the existing key/value table (care_settings), like procedure_counts.
Anything missing or damaged falls back to DEFAULTS, so the bell always works.

tests_off lists the tests (services.id) whose late results are not announced. Only the ones
switched off are stored, so a test added to the catalogue later is announced from the start.
"""
import json
import re

from django import forms
from django.core.validators import validate_email

SETTING_KEY = 'hospital_notification_settings'
DEFAULTS = {
    'late_on': True, 'late_popup': True, 'late_hours': 1, 'late_minutes': 0, 'late_days': 7, 'tests_off': [],
    'held_on': True, 'held_popup': False, 'held_minutes': 30,
    'stock_on': True, 'stock_popup': False,
    'max_popups': 3,
    # Refund approval (refund_approvals.py)
    'refund_approval': False, 'refund_limit': 0,
    # Email to the owner (email_notifications.py)
    'email_on': False, 'email_to': [], 'email_refund': True, 'email_daily': True, 'daily_time': '21:00',
    'email_late': True, 'email_discount': True, 'discount_limit': 1000,
    'email_expense': True, 'expense_limit': 5000, 'email_access': True,
}
MAX_RECIPIENTS = 5
SHORTEST_WAIT = 5  # minutes


class TestIdsField(forms.Field):
    """Test ids as "3,8" from the page or [3, 8] from the saved value."""

    def to_python(self, value):
        parts = value if isinstance(value, list) else str(value or '').split(',')
        try:
            return sorted({int(part) for part in parts if str(part).strip()})
        except (TypeError, ValueError):
            raise forms.ValidationError('The selected tests are not valid.')


class EmailListField(forms.Field):
    """Addresses separated by commas, spaces or new lines, or the saved list."""

    def to_python(self, value):
        parts = value if isinstance(value, list) else re.split(r'[\s,;]+', str(value or ''))
        found = list(dict.fromkeys(str(part).strip() for part in parts if str(part).strip()))
        if len(found) > MAX_RECIPIENTS:
            raise forms.ValidationError(f'Use at most {MAX_RECIPIENTS} email addresses.')
        for address in found:
            try:
                validate_email(address)
            except forms.ValidationError:
                raise forms.ValidationError(f'"{address[:80]}" is not a valid email address.')
        return found


class NotificationSettingsForm(forms.Form):
    late_on = forms.BooleanField(required=False)
    late_popup = forms.BooleanField(required=False)
    late_hours = forms.IntegerField(min_value=0, max_value=23)
    late_minutes = forms.IntegerField(min_value=0, max_value=59)
    late_days = forms.IntegerField(min_value=1, max_value=30)
    tests_off = TestIdsField(required=False)
    held_on = forms.BooleanField(required=False)
    held_popup = forms.BooleanField(required=False)
    held_minutes = forms.IntegerField(min_value=SHORTEST_WAIT, max_value=1440)
    stock_on = forms.BooleanField(required=False)
    stock_popup = forms.BooleanField(required=False)
    max_popups = forms.IntegerField(min_value=1, max_value=5)
    refund_approval = forms.BooleanField(required=False)
    refund_limit = forms.IntegerField(min_value=0, max_value=10000000)
    email_on = forms.BooleanField(required=False)
    email_to = EmailListField(required=False)
    email_refund = forms.BooleanField(required=False)
    email_daily = forms.BooleanField(required=False)
    daily_time = forms.RegexField(r'^([01]\d|2[0-3]):[0-5]\d$', error_messages={'invalid': 'Enter a time such as 21:00.'})
    email_late = forms.BooleanField(required=False)
    email_discount = forms.BooleanField(required=False)
    discount_limit = forms.IntegerField(min_value=1, max_value=10000000)
    email_expense = forms.BooleanField(required=False)
    expense_limit = forms.IntegerField(min_value=1, max_value=10000000)
    email_access = forms.BooleanField(required=False)

    def clean(self):
        cleaned = super().clean()
        hours, minutes = cleaned.get('late_hours'), cleaned.get('late_minutes')
        if hours is not None and minutes is not None and hours * 60 + minutes < SHORTEST_WAIT:
            self.add_error('late_minutes', f'The waiting time must be at least {SHORTEST_WAIT} minutes.')
        if cleaned.get('email_on') and not cleaned.get('email_to') and 'email_to' not in self.errors:
            self.add_error('email_to', 'Enter at least one email address, or turn email off.')
        return cleaned


def get_notification_settings():
    from care.models import ClinicSetting
    saved = ClinicSetting.objects.filter(pk=SETTING_KEY).values_list('value', flat=True).first()
    try:
        saved = json.loads(saved) if saved else {}
        form = NotificationSettingsForm({**DEFAULTS, **saved})
    except (TypeError, ValueError):
        return dict(DEFAULTS)
    return form.cleaned_data if form.is_valid() else dict(DEFAULTS)


def test_groups(off):
    """Active tests by category for the "Choose tests" window."""
    from .service_test_catalog import available_test_rows
    groups = {}
    for row in available_test_rows():
        category = ' '.join((row[4] or '').split())
        category = 'Other' if category.upper() in ('', 'N/A', 'NA', '-') else category.title() if category.isupper() else category
        groups.setdefault(category, []).append({'id': row[0], 'name': row[1], 'on': row[0] not in off})
    return sorted(groups.items(), key=lambda group: (group[0] == 'Other', group[0].casefold()))


def change_text(key, old, new):
    if key != 'tests_off':
        return f'{key} {old} -> {new}'
    from .models import Service
    names = dict(Service.objects.filter(pk__in=set(old) ^ set(new)).values_list('pk', 'name'))
    parts = []
    for label, ids in (('off', set(new) - set(old)), ('on', set(old) - set(new))):
        found = sorted(names.get(pk, f'test {pk}') for pk in ids)
        if found:
            parts.append(f'tests turned {label}: ' + ', '.join(found[:10]) + (f' +{len(found) - 10} more' if len(found) > 10 else ''))
    return '; '.join(parts)


def notification_settings():
    from care.models import ClinicSetting
    from .compat import redirect, render_template, request, url_for
    from .email_notifications import change_state, delivery_status, send_test
    from .legacy_views import add_system_log, current_app_datetime, isadmin
    from .medicine_workspace import LOW_STOCK_LIMIT

    if not isadmin():
        return redirect(url_for('login'))
    current = get_notification_settings()
    form, status = NotificationSettingsForm(current), 200
    if request.method == 'POST':
        reset = request.form.get('action') == 'reset'
        posted = {name: request.form.get(name) for name in DEFAULTS if name in request.form}
        # The test list is filled in by the page script; without it the saved choice stays.
        # Restoring defaults never switches refund approval off: that is a money control, not a preference.
        defaults = {**DEFAULTS, **{key: current[key] for key in ('refund_approval', 'refund_limit')}}
        form = NotificationSettingsForm(defaults if reset else {'tests_off': current['tests_off'], **posted})
        testing = request.form.get('action') == 'test'
        if form.is_valid() and testing and not form.cleaned_data['email_to']:
            form.add_error('email_to', 'Enter the address that should receive the test email.')
        if form.is_valid():
            changed = [key for key in DEFAULTS if form.cleaned_data[key] != current[key]]
            ClinicSetting.objects.update_or_create(pk=SETTING_KEY, defaults={'value': json.dumps(form.cleaned_data)})
            if changed:
                add_system_log('Notification settings changed: ' + ', '.join(
                    change_text(key, current[key], form.cleaned_data[key]) for key in changed))
            if form.cleaned_data['email_on'] and not current['email_on']:
                # Start from now: older refunds and expenses are not emailed.
                change_state(since=current_app_datetime().strftime('%Y-%m-%d %H:%M:%S'), problem='', retry_after='')
            result = 'reset' if reset else '1'
            if testing:
                result = 'test-failed' if send_test(form.cleaned_data['email_to']) else 'test-sent'
            return redirect(url_for('notification_settings', workspace='administration', saved=result))
        status = 400
    saved = {'1': 'Notification settings saved.', 'reset': 'Default notification settings restored.',
             'test-sent': 'Settings saved. The test email was sent; check your inbox and spam folder.',
             'test-failed': 'Settings saved, but the test email was not sent.'}
    form.is_valid()
    addresses = form['email_to'].value() or ''
    tests_off = form.cleaned_data.get('tests_off', current['tests_off'])
    return render_template('notification_settings.html', form=form, tests_off=tests_off, test_groups=test_groups(tests_off), stock_limit=LOW_STOCK_LIMIT,
                           email_to=', '.join(addresses) if isinstance(addresses, list) else addresses,
                           delivery=delivery_status(current, current_app_datetime()),
                           saved_message=saved.get(request.args.get('saved', '')) if status == 200 else None), status
