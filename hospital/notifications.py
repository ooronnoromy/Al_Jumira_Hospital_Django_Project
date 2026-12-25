"""Workspace notifications (the bell). Worked out live from existing records, nothing is stored:
a notification disappears by itself once the work is done. Which pop-ups were closed and which
notifications were read is kept per account in the browser (static/workspace-notifications.js).

When each kind warns, and whether it opens a pop-up, is set by administrators
(notification_settings.py).

The feed is polled every minute, so it never counts as activity for the idle sign-out
(pulse_hms/session_idle.py) and each part is limited to pages the account may open.
"""
from datetime import datetime, timedelta

from django.core.cache import cache
from django.db.models import TextField, Value
from django.db.models.functions import Coalesce, Trim
from django.utils import timezone

from .compat import jsonify, url_for
from .notification_settings import get_notification_settings

MAX_LATE_BILLS = 100
STOCK_CACHE_KEY = 'hms:notifications:low-stock'
STOCK_CACHE_SECONDS = 600
# Finished with: nobody has to enter a result for these bills any more.
CLOSED_SAMPLE_STATUSES = ('returned', 'delivered')
STAMP = '%Y-%m-%d %H:%M:%S'


def age_text(delta):
    minutes = max(0, int(delta.total_seconds() // 60))
    days, hours, minutes = minutes // 1440, minutes % 1440 // 60, minutes % 60
    if days:
        return f'{days} day{"s" if days > 1 else ""} {hours} hr' if hours else f'{days} day{"s" if days > 1 else ""}'
    if hours:
        return f'{hours} hr {minutes} min' if minutes else f'{hours} hr'
    return f'{minutes} min'


def late_results(now, settings):
    """One notification per bill whose results are still missing some time after billing."""
    from .legacy_views import format_uhid
    from .models import TestBillItem
    wait = timedelta(hours=settings['late_hours'], minutes=settings['late_minutes'])
    rows = (TestBillItem.objects
            .annotate(entered=Trim(Coalesce('result_value', Value(''), output_field=TextField())))
            .filter(entered='', test_bill__testbillreturn__isnull=True,
                    test_bill__created_at__lte=(now - wait).strftime(STAMP),
                    test_bill__created_at__gte=(now - timedelta(days=settings['late_days'])).strftime(STAMP))
            .exclude(service_id__in=settings['tests_off'])
            .order_by('-test_bill__created_at', '-test_bill_id', 'pk')
            .values_list('pk', 'test_name', 'test_bill_id', 'test_bill__invoice_no', 'test_bill__created_at',
                         'test_bill__sample_status', 'test_bill__patient__name', 'test_bill__patient_id',
                         'test_bill__patient__source_patient_id'))
    bills = {}
    for item_id, test, bill_id, invoice, created, status, patient, patient_id, source_id in rows:
        status = (status or 'Pending').strip().lower()
        if status in CLOSED_SAMPLE_STATUSES:
            continue
        bill = bills.setdefault(bill_id, {
            'item_id': item_id, 'tests': [], 'invoice': invoice, 'created': created, 'status': status,
            'patient': patient or 'Patient', 'uhid': format_uhid(source_id or patient_id)})
        bill['tests'].append(test)
    found = []
    for bill_id, bill in list(bills.items())[:MAX_LATE_BILLS]:
        try:
            waited = now - datetime.strptime(bill['created'][:19], STAMP)
        except ValueError:
            continue
        count = len(bill['tests'])
        names = ', '.join(bill['tests'][:3]) + (f' +{count - 3} more' if count > 3 else '')
        found.append({
            'id': f'late-result-{bill_id}', 'kind': 'late', 'popup': settings['late_popup'],
            'title': 'Test result not entered' if count == 1 else f'{count} test results not entered',
            'text': names,
            'invoice': bill['invoice'],
            'detail': f"{bill['patient']} · {bill['uhid']} · {bill['invoice']}",
            'when': f'Billed {age_text(waited)} ago'
                    + (' · Sample not collected' if bill['status'] == 'pending' else ''),
            'action': 'Enter result',
            'url': url_for('pathology_dashboard', date=bill['created'][:10], selected_item=bill['item_id']),
        })
    return found


def held_bills(settings):
    from .models import HeldTestBill
    cutoff = timezone.now() - timedelta(minutes=settings['held_minutes'])
    waiting = list(HeldTestBill.objects.filter(status='held', held_at__lte=cutoff)
                   .order_by('held_at').values_list('pk', 'held_at'))
    if not waiting:
        return []
    count = len(waiting)
    return [{
        'id': f'held-bills-{max(pk for pk, _ in waiting)}', 'kind': 'held', 'popup': settings['held_popup'],
        'title': f'{count} test bill{"s" if count > 1 else ""} on hold',
        'text': 'Resume or discard from Held bills.', 'detail': '',
        'when': f'Oldest held {age_text(timezone.now() - waiting[0][1])} ago',
        'action': 'Open Test Billing', 'url': url_for('test_billing'),
    }]


def low_stock(now, settings):
    """Balances come from the shared stock calculation, cached because the feed is polled."""
    names = cache.get(STOCK_CACHE_KEY)
    if names is None:
        from .legacy_views import get_medicine_balance_rows
        from .medicine_workspace import is_low_stock
        rows = sorted(filter(is_low_stock, get_medicine_balance_rows()), key=lambda row: row['balance'])
        names = [row['medicine_name'] for row in rows]
        cache.set(STOCK_CACHE_KEY, names, STOCK_CACHE_SECONDS)
    if not names:
        return []
    count = len(names)
    return [{
        'id': f'low-stock-{now:%Y-%m-%d}', 'kind': 'stock', 'popup': settings['stock_popup'],
        'title': f'{count} medicine{"s are" if count > 1 else " is"} running low',
        'text': ', '.join(names[:3]) + (f' +{count - 3} more' if count > 3 else ''), 'detail': '', 'when': 'Today',
        'action': 'Open Stock', 'url': url_for('medicine_stock_dashboard', status='low'),
    }]


def notification_feed():
    """GET JSON: everything the signed-in account should know about now."""
    from .legacy_views import can_access_page, current_app_datetime, isadmin, isuser
    if not (isadmin() or isuser()):
        return jsonify({'success': False, 'error': 'Please sign in again.'}), 401
    now = current_app_datetime()
    settings = get_notification_settings()
    found = []
    if settings['late_on'] and can_access_page('pathology_dashboard'):
        found += late_results(now, settings)
    if settings['held_on'] and can_access_page('test_billing'):
        found += held_bills(settings)
    if settings['stock_on'] and can_access_page('medicine_stock_dashboard'):
        found += low_stock(now, settings)
    from .refund_approvals import refund_notifications
    from .hr_devices import device_notifications
    found = refund_notifications() + found + device_notifications()
    return jsonify({'success': True, 'notifications': found, 'max_popups': settings['max_popups']})
