"""Email alerts for the hospital owner (Administration > Notification Settings > Email).

`manage.py send_notification_emails` calls run_check() every few minutes. One check sends at most
two emails: one summary of everything new, and the daily cash statement once a day at its time.

* Money figures come from owner_dashboard (the All Transactions ledger); nothing is recalculated here.
* Emails carry invoice numbers, amounts and test names, never patient names or phone numbers.
* What was already sent is kept as one JSON value in the existing key/value table (care_settings).
  The row stays locked during a check, so two senders cannot send the same email. Something is
  marked as sent only after the email server accepted it; a failed email is tried again later.
* The mail account itself is set with EMAIL_* environment variables (pulse_hms/settings.py).
"""
import json
import os
import re
import smtplib
from datetime import date, datetime, timedelta

from django.conf import settings as django_settings
from django.core.mail import EmailMultiAlternatives
from django.db import transaction
from django.template.loader import render_to_string
from django.urls import reverse

STATE_KEY = 'hospital_email_state'
STAMP = '%Y-%m-%d %H:%M:%S'
EVENT_WINDOW = timedelta(days=7)       # how long a missed event can still be sent
KEEP_LATE_DAYS, KEEP_EVENT_DAYS = 40, 10
RETRY_AFTER = timedelta(minutes=30)
SENDER_SILENT_AFTER = timedelta(minutes=20)
MAX_ROWS = 50
# Activity Log entries worth telling an owner about: (text to find, sentence or None to use the entry).
ACCESS_LOGS = (
    ('account created:', None), ('account updated:', None), ('account deleted:', None),
    ('Employee permissions updated:', None), ('Daily expense deleted:', None), ('Doctor deleted:', None),
    ('Patient deleted:', 'A patient record was deleted'),
)


def email_ready():
    return bool(django_settings.EMAIL_HOST and django_settings.EMAIL_HOST_USER and django_settings.EMAIL_HOST_PASSWORD)


def taka(value):
    return f'Tk {float(value or 0):,.2f}'


def clean_state(text):
    try:
        state = json.loads(text) if text else {}
    except ValueError:
        state = {}
    state = state if isinstance(state, dict) else {}
    if not isinstance(state.get('sent'), dict):
        state['sent'] = {}
    return state


def read_state():
    from care.models import ClinicSetting
    return clean_state(ClinicSetting.objects.filter(pk=STATE_KEY).values_list('value', flat=True).first())


def change_state(**values):
    """Update single values (used by the settings page) without losing the sent list."""
    from care.models import ClinicSetting
    with transaction.atomic():
        ClinicSetting.objects.get_or_create(pk=STATE_KEY, defaults={'value': '{}'})
        row = ClinicSetting.objects.select_for_update().get(pk=STATE_KEY)
        row.value = json.dumps({**clean_state(row.value), **values})
        row.save(update_fields=['value'])


def stamp(moment):
    return moment.strftime(STAMP)


def parse_stamp(text):
    try:
        return datetime.strptime((text or '')[:19], STAMP)
    except (TypeError, ValueError):
        return None


# --- What happened --------------------------------------------------------------------------

def refund_request_events(since):
    from django.utils import timezone
    from .models import RefundRequest
    for row in RefundRequest.objects.filter(status='pending', requested_at__gte=timezone.make_aware(parse_stamp(since))).order_by('pk'):
        yield (f'refund-ask-{row.pk}', f'{row.get_kind_display()} {row.reference}, asked by {row.requested_by}', row.amount,
               row.reason, stamp(timezone.localtime(row.requested_at)))


def refund_events(since):
    from .models import MedicineReturn, PatientVisitReturn, TestBillReturn
    for row in TestBillReturn.objects.filter(created_at__gte=since).order_by('pk'):
        yield f'test-return-{row.pk}', f'Test bill {row.invoice_no} returned', row.refund_amount, row.reason, row.created_at
    for row in PatientVisitReturn.objects.filter(created_at__gte=since).order_by('pk'):
        yield f'visit-return-{row.pk}', f'Doctor visit returned ({row.return_no})', row.refund_amount, row.reason, row.created_at
    for row in MedicineReturn.objects.filter(created_at__gte=since).order_by('pk'):
        yield f'medicine-return-{row.pk}', f'Medicine returned, invoice {row.invoice_no}', row.refund_amount, row.reason, row.created_at


def discount_events(since):
    """Every discount once. A discount given while collecting a due is its own event."""
    from django.db.models import Sum
    from .models import DischargeBill, DoctorFeeDueCollection, DueSettlement, MedicineSale, TestBill
    bills = list(TestBill.objects.filter(created_at__gte=since, discount_amount__gt=0).order_by('pk'))
    later = dict(DueSettlement.objects.filter(source='pathology', source_id__in=[bill.pk for bill in bills])
                 .values_list('source_id').annotate(total=Sum('discount_amount')))
    for bill in bills:
        amount = bill.discount_amount - float(later.get(bill.pk) or 0)
        if amount > 0.005:
            yield f'test-discount-{bill.pk}', f'Test bill {bill.invoice_no}', amount, '', bill.created_at
    for row in DueSettlement.objects.filter(source='pathology', created_at__gte=since, discount_amount__gt=0).order_by('pk'):
        yield f'due-discount-{row.pk}', 'Discount while collecting a test due', row.discount_amount, row.note, row.created_at
    for row in DoctorFeeDueCollection.objects.filter(created_at__gte=since, discount_amount__gt=0).order_by('pk'):
        yield f'fee-discount-{row.pk}', 'Discount while collecting a doctor fee due', row.discount_amount, row.note, row.created_at
    # A discharge bill can be edited, so a changed discount counts as new.
    for bill in DischargeBill.objects.filter(updated_at__gte=since, discount__gt=0).order_by('pk'):
        yield f'discharge-discount-{bill.pk}-{bill.discount:.2f}', f'Discharge bill {bill.bill_no}', bill.discount, '', bill.updated_at
    for sale in MedicineSale.objects.filter(created_at__gte=since, discount_amount__gt=0).order_by('pk'):
        yield f'medicine-discount-{sale.pk}', f'Medicine sale {sale.invoice_no}', sale.discount_amount, '', sale.created_at


def expense_events(since):
    from .models import DailyExpense
    for row in DailyExpense.objects.filter(created_at__gte=since).order_by('pk'):
        yield f'expense-{row.pk}', f'Expense: {row.category}', row.amount, row.description, row.created_at


def access_events(since):
    from .models import Log
    for row in Log.objects.filter(timestamp__gte=since).order_by('pk'):
        action = row.action or ''
        for marker, sentence in ACCESS_LOGS:
            if marker in action:
                # "(name@example.com)" and similar details stay in Activity Logs.
                text = sentence or re.sub(r'\s*\([^)]*\)', '', action)
                yield f'log-{row.pk}', text, None, f'By {row.actor_name}' if row.actor_name else '', row.timestamp
                break


def new_sections(settings, state, now):
    """Return (sections to email, ids to mark as sent). Switched-off kinds are only marked, so
    turning one on later does not send old events."""
    since = max(parse_stamp(state.get('since')) or now, now - EVENT_WINDOW)
    sent, sections, mark = state['sent'], [], {}
    today = now.strftime('%Y-%m-%d')

    def add(title, unit, on, events, minimum=0):
        rows = []
        for key, text, amount, note, when in events:
            if key in sent:
                continue
            mark[key] = today
            if on and float(amount or 0) >= minimum:
                rows.append({'text': text, 'amount': None if amount is None else taka(amount),
                             'note': ' '.join((note or '').split())[:200], 'when': (when or '')[:16]})
        if rows:
            sections.append({'title': title, 'unit': unit, 'rows': rows[:MAX_ROWS], 'more': max(0, len(rows) - MAX_ROWS), 'count': len(rows)})

    start = stamp(since)
    add('Refunds waiting for your approval', 'refund request', True, refund_request_events(start))
    add('Refunds and returned bills', 'refund', settings['email_refund'], refund_events(start))
    add('Large discounts', 'large discount', settings['email_discount'], discount_events(start), settings['discount_limit'])
    add('Large expenses', 'large expense', settings['email_expense'], expense_events(start), settings['expense_limit'])
    add('Accounts and deleted records', 'account or deletion alert', settings['email_access'], access_events(start))
    if settings['email_late']:
        from .notifications import late_results
        add('Test results not entered', 'late test result', True, (
            (item['id'], f"{item['invoice']}: {item['text']}", None, item['when'], '') for item in late_results(now, settings)))
    return sections, mark


# --- Daily cash statement -------------------------------------------------------------------

def statement_due(settings, state, now):
    """The date whose statement should go out now, or None. A morning time reports the full day before."""
    hour, minute = (int(part) for part in settings['daily_time'].split(':'))
    slot = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
    if slot > now:
        slot -= timedelta(days=1)  # the sender was off at the last sending time
    since = parse_stamp(state.get('since'))
    if since is None or slot < since or (state.get('daily') or '') >= slot.strftime('%Y-%m-%d'):
        return None
    return slot.date()


def daily_statement(day, now):
    from .medicine_workspace import today_sales_summary
    from .owner_dashboard import activity, collections_by_method, ledger, pharmacy
    report = ledger(day, day)
    methods, refunds = collections_by_method(report['transaction_rows'])
    stock, people = pharmacy(day, day), activity(day, day)
    medicine = today_sales_summary(day.isoformat())
    until = now.strftime('%I:%M %p').lstrip('0') if day == now.date() else ''
    return {
        'day': day.strftime('%A, %d %B %Y'), 'until': until,
        'net_cash': taka(report['net_cash']),
        'groups': [
            ('Hospital cash', [(f"Received by {row['method']}", taka(row['amount'])) for row in methods] + [
                ('Refunds paid', taka(refunds)), ('Total collection after refunds', taka(report['total_collected'])),
                ('Included: old dues collected', taka(report['past_due_collection'])),
                ('Expenses', taka(report['expense_total'])), ('Net cash', taka(report['net_cash']))]),
            ('Billing', [('Total billing', taka(report['total_billing'])),
                         ('All unpaid dues to date', taka(report['total_due']))]),
            ('Pharmacy (separate from hospital cash)', [
                (f"Net sales ({stock['count']} sale{'' if stock['count'] == 1 else 's'})", taka(stock['net'])),
                ('Money received after refunds', taka(medicine['received'])), ('Refunds', taka(stock['refunds']))]),
            ('Activity', [('Patient visits', people['visits']), ('Test bills', people['test_bills']),
                          ('Admissions', people['admissions']), ('Discharges', people['discharges'])]),
        ],
    }


# --- Sending --------------------------------------------------------------------------------

def system_link(endpoint, **query):
    base = django_settings.CARE_PUBLIC_BASE_URL
    if not base and os.getenv('RAILWAY_PUBLIC_DOMAIN'):
        base = 'https://' + os.environ['RAILWAY_PUBLIC_DOMAIN']
    return base + reverse(endpoint) + ('?' + '&'.join(f'{k}={v}' for k, v in query.items()) if query else '') if base else ''


def send(recipients, subject, **context):
    context = {'heading': subject, 'sections': [], 'statement': None, 'intro': '', 'link': '', 'link_text': '', **context}
    message = EmailMultiAlternatives('Al-Jumira Hospital: ' + subject, render_to_string('email_notification.txt', context).strip(),
                                     django_settings.DEFAULT_FROM_EMAIL, to=[recipients[0]], bcc=recipients[1:])
    message.attach_alternative(render_to_string('email_notification.html', context), 'text/html')
    message.send()


def problem_text(error):
    """A sentence an administrator can act on; never the server's raw reply."""
    if isinstance(error, smtplib.SMTPAuthenticationError):
        return 'The email account refused the sign-in. Check EMAIL_HOST_USER and the App password in EMAIL_HOST_PASSWORD.'
    if isinstance(error, (smtplib.SMTPRecipientsRefused, smtplib.SMTPSenderRefused)):
        return 'The email server refused one of the addresses. Check the receiving addresses.'
    if isinstance(error, (OSError, smtplib.SMTPServerDisconnected, smtplib.SMTPConnectError)) and not isinstance(error, smtplib.SMTPResponseException):
        return 'The email server could not be reached. Check EMAIL_HOST and EMAIL_PORT, and that your hosting allows sending email.'
    return 'The email server did not accept the email. Try again later.'


def send_test(recipients):
    """Send a test email now. Returns '' or the problem."""
    if not email_ready():
        return 'The email account is not set up on the server yet.'
    try:
        send(recipients, 'Test email', intro='Email notifications are working. Your alerts will arrive at this address.')
    except (OSError, smtplib.SMTPException) as error:
        problem = problem_text(error)
        change_state(problem=problem)
        return problem
    change_state(problem='', retry_after='')
    return ''


def summary_subject(sections):
    return ', '.join(f"{s['count']} {s['unit']}{'' if s['count'] == 1 else 's'}" for s in sections)


def run_check(now=None):
    """One check. Returns a short text for the server log."""
    from care.models import ClinicSetting
    from .legacy_views import current_app_datetime
    from .notification_settings import get_notification_settings
    now = now or current_app_datetime()
    settings = get_notification_settings()
    ClinicSetting.objects.get_or_create(pk=STATE_KEY, defaults={'value': '{}'})
    with transaction.atomic():
        row = ClinicSetting.objects.select_for_update(skip_locked=True).filter(pk=STATE_KEY).first()
        if row is None:
            return 'another sender is working'
        state = clean_state(row.value)
        state['checked'] = stamp(now)
        result = check(settings, state, now)
        for key, day in list(state['sent'].items()):
            keep = KEEP_LATE_DAYS if key.startswith('late-') else KEEP_EVENT_DAYS
            if day < (now - timedelta(days=keep)).strftime('%Y-%m-%d'):
                del state['sent'][key]
        row.value = json.dumps(state)
        row.save(update_fields=['value'])
    return result


def check(settings, state, now):
    recipients = settings['email_to']
    if not settings['email_on'] or not recipients:
        return 'email is off'
    if not email_ready():
        return 'the email account is not set up'
    state.setdefault('since', stamp(now))
    retry = parse_stamp(state.get('retry_after'))
    if retry and now < retry:
        return 'waiting before trying again'
    done = []
    try:
        sections, mark = new_sections(settings, state, now)
        if sections:
            asked = any(section['unit'] == 'refund request' for section in sections)
            send(recipients, summary_subject(sections), sections=sections,
                 link=system_link('refund_approvals' if asked else 'dashboard'),
                 link_text='Sign in to approve or reject' if asked else 'Open the hospital system')
            state['last_sent'] = stamp(now)
            done.append(summary_subject(sections))
        state['sent'].update(mark)
        slot = statement_due(settings, state, now) if settings['email_daily'] else None
        if slot:
            day = slot if settings['daily_time'] >= '12:00' else slot - timedelta(days=1)
            statement = daily_statement(day, now)
            send(recipients, f'Daily cash statement, {day:%d %b %Y}', statement=statement,
                 link=system_link('daily_closing', date=day.isoformat()), link_text='Open the full Daily Closing report')
            state['last_sent'] = stamp(now)
            state['daily'] = slot.isoformat()
            done.append('daily cash statement')
        state['problem'] = state['retry_after'] = ''
    except (OSError, smtplib.SMTPException) as error:
        state['problem'], state['retry_after'] = problem_text(error), stamp(now + RETRY_AFTER)
        return f'not sent: {type(error).__name__}'
    return 'sent: ' + '; '.join(done) if done else 'nothing new'


def delivery_status(settings, now):
    """What the settings page shows: (tone, title, text)."""
    state = read_state()
    checked, last = parse_stamp(state.get('checked')), parse_stamp(state.get('last_sent'))
    if not email_ready():
        return 'warning', 'Email account not set up', 'Add EMAIL_HOST_USER and EMAIL_HOST_PASSWORD on the server, then restart it.'
    if state.get('problem'):
        return 'danger', 'Last email was not sent', state['problem']
    if not settings['email_on']:
        return 'info', 'Ready, but turned off', 'The email account is set up. Turn email on to start.'
    if not checked or now - checked > SENDER_SILENT_AFTER:
        return 'warning', 'Automatic sending is not running', 'Start "python manage.py send_notification_emails --loop" on the server.'
    return 'success', 'Email is working', f'Last email sent {last:%d %b, %I:%M %p}.' if last else 'Nothing has needed an email yet.'
