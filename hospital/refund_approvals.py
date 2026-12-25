"""Refund approval: staff ask, an administrator decides, staff pay out.

The three return views (legacy_views: test_return, visit_return, medicine_return) call gate()
after their own checks and before saving anything, and settle() right after saving the return, in
the same transaction. All refund calculations stay in those views; an approved request is paid out
by posting the same form again with its refund_request id.

* Off by default, with an amount below which staff may refund without asking (Notification Settings).
* Administrators never need approval. A return saved without a request closes any open one.
* The bill row is locked by the calling view, and the request row here, so nothing is paid twice.
"""
from datetime import timedelta
from decimal import Decimal

from django.core.paginator import Paginator
from django.db import transaction
from django.utils import timezone

from .compat import redirect, render_template, request, session, url_for

# kind: (page and grant, query parameter that opens the bill, field that holds its value)
PAGES = {
    'test': ('test_return', 'bill_id', 'object_id'),
    'visit': ('visit_return', 'patient_id', 'object_id'),
    'medicine': ('medicine_return', 'invoice', 'reference'),
}
REJECTED_DAYS = 3
PAGE_SIZE = 25
CHANGED = 'The bill changed after the request was made.'


def money(value):
    return Decimal(str(round(float(value or 0), 2))).quantize(Decimal('0.01'))


def when(moment):
    return f'{timezone.localtime(moment):%d %b %Y, %I:%M %p}'


def bill_url(row, **query):
    endpoint, name, field = PAGES[row.kind]
    return url_for(endpoint, **{name: getattr(row, field)}, **query)


def is_mine(row):
    return row.requested_by_id == session.get('user_id') and row.requested_by_role == session.get('role')


def log(row, action):
    from .legacy_views import add_system_log
    add_system_log(f'Refund request {action}: {row.reference}, Tk {row.amount:,.2f}')


def close(row, status, note='', return_no=''):
    from .legacy_views import get_current_actor
    row.status, row.closed_by, row.closed_at = status, get_current_actor()[2], timezone.now()
    if note:
        row.decision_note = f'{row.decision_note} {note}'.strip()
    row.return_no = return_no
    row.save(update_fields=['status', 'closed_by', 'closed_at', 'decision_note', 'return_no'])


def gate(kind, object_id, reference, person, amount, value, reason, bill_state, items=()):
    """Return (response, approved request). A response means: stop, nothing may be saved.

    value is what the limit is compared with: the refund plus any due that is cancelled with it.
    """
    from .legacy_views import get_current_actor, isadmin
    from .models import RefundRequest
    from .notification_settings import get_notification_settings
    amount, items = money(amount), list(items)

    def back(**query):
        endpoint, name, field = PAGES[kind]
        return redirect(url_for(endpoint, **{name: object_id if field == 'object_id' else reference}, **query))

    asked = request.form.get('refund_request', '').strip()
    if asked:
        row = RefundRequest.objects.select_for_update().filter(
            pk=int(asked) if asked.isdecimal() and len(asked) < 10 else 0, kind=kind, object_id=object_id).first()
        if row is None or row.status != 'approved':
            return back(message='This refund is not waiting to be paid.'), None
        if row.amount != amount or row.bill_state != bill_state or row.items != items:
            close(row, 'cancelled', CHANGED)
            log(row, 'cancelled, bill changed')
            return back(message='The bill changed after approval, so nothing was refunded. Please send a new request.'), None
        return None, row

    settings = get_notification_settings()
    if isadmin() or not settings['refund_approval'] or float(value) < settings['refund_limit']:
        return None, None
    if RefundRequest.objects.filter(kind=kind, object_id=object_id, status__in=RefundRequest.OPEN).exists():
        return back(message='This bill already has a refund request.'), None
    if not reason:
        return back(message='Write the reason, so the administrator can decide.'), None
    actor_id, role, name = get_current_actor()
    row = RefundRequest.objects.create(
        kind=kind, object_id=object_id, reference=reference, person_name=(person or '')[:200], amount=amount, items=items,
        bill_state=bill_state, reason=reason, requested_by_id=actor_id, requested_by_role=role, requested_by=name)
    log(row, 'sent')
    return back(success='Sent for approval. Do not give any money until it is approved.'), None


def settle(kind, object_id, approved, return_no):
    """The return was saved: finish its request, or close one that is no longer needed."""
    from .models import RefundRequest
    if approved:
        close(approved, 'paid', return_no=return_no)
        log(approved, f'paid ({return_no})')
        return
    for row in RefundRequest.objects.select_for_update().filter(kind=kind, object_id=object_id, status__in=RefundRequest.OPEN):
        close(row, 'cancelled', f'Returned without this request ({return_no}).')
        log(row, f'closed, returned without it ({return_no})')


def page_context(kind, object_id=None):
    """What a return page shows: whether approval applies, and the requests that matter now."""
    from .legacy_views import isadmin
    from .models import RefundRequest
    from .notification_settings import get_notification_settings
    settings, admin = get_notification_settings(), isadmin()
    rows = list(RefundRequest.objects.filter(kind=kind, status__in=RefundRequest.OPEN)[:50])
    rows += RefundRequest.objects.filter(
        kind=kind, status='rejected', requested_by_id=session.get('user_id'), requested_by_role=session.get('role'),
        decided_at__gte=timezone.now() - timedelta(days=REJECTED_DAYS))[:10]
    # Approved first: a customer is waiting for that money.
    rows.sort(key=lambda row: ('approved', 'pending', 'rejected').index(row.status))
    for row in rows:
        row.can_cancel = row.status in RefundRequest.OPEN and (admin or is_mine(row))
        row.bill_url = bill_url(row)
    return {
        'applies': settings['refund_approval'] and not admin, 'limit': settings['refund_limit'], 'rows': rows,
        'open': bool(object_id) and RefundRequest.objects.filter(
            kind=kind, object_id=object_id, status__in=RefundRequest.OPEN).exists(),
    }


def refund_notifications():
    """Bell items: requests to decide for administrators, answers for the person who asked."""
    from .legacy_views import isadmin
    from .models import RefundRequest
    from .notifications import age_text
    found, now = [], timezone.now()
    if isadmin():
        for row in RefundRequest.objects.filter(status='pending')[:50]:
            found.append({
                'id': f'refund-ask-{row.pk}', 'kind': 'refund', 'popup': True, 'title': f'Approve a refund of Tk {row.amount:,.2f}?',
                'text': row.reason[:120], 'detail': f'{row.get_kind_display()} · {row.reference}',
                'when': f'{row.requested_by} asked {age_text(now - row.requested_at)} ago',
                'action': 'Open Refund Approvals', 'url': url_for('refund_approvals', workspace='administration')})
    mine = RefundRequest.objects.filter(requested_by_id=session.get('user_id'), requested_by_role=session.get('role'))
    for row in mine.filter(status='approved')[:20]:
        found.append({
            'id': f'refund-ok-{row.pk}', 'kind': 'refund', 'popup': True, 'title': f'Refund approved: Tk {row.amount:,.2f}',
            'text': 'Give the money, then press Refund paid.', 'detail': f'{row.get_kind_display()} · {row.reference}',
            'when': f'Approved {age_text(now - row.decided_at)} ago', 'action': 'Finish the refund', 'url': bill_url(row)})
    for row in mine.filter(status='rejected', decided_at__gte=now - timedelta(days=REJECTED_DAYS))[:20]:
        found.append({
            'id': f'refund-no-{row.pk}', 'kind': 'refund', 'popup': True, 'title': f'Refund rejected: Tk {row.amount:,.2f}',
            'text': row.decision_note[:120], 'detail': f'{row.get_kind_display()} · {row.reference}',
            'when': f'Rejected {age_text(now - row.decided_at)} ago', 'action': 'Open the bill', 'url': bill_url(row)})
    return found


def refund_approvals():
    """Administration > Refund Approvals."""
    from .legacy_views import isadmin
    from .models import RefundRequest
    from .notification_settings import get_notification_settings
    if not isadmin():
        return redirect(url_for('login'))
    waiting = list(RefundRequest.objects.filter(status='pending').order_by('requested_at', 'pk'))
    to_pay = list(RefundRequest.objects.filter(status='approved').order_by('decided_at', 'pk'))
    status = request.args.get('status', '')
    history = RefundRequest.objects.exclude(status='pending')
    if status in ('approved', 'rejected', 'paid', 'cancelled'):
        history = history.filter(status=status)
    else:
        status = ''
    page = Paginator(history, PAGE_SIZE).get_page(request.args.get('page'))
    for row in waiting + list(page.object_list):
        row.bill_url = bill_url(row)
    settings = get_notification_settings()
    return render_template(
        'refund_approvals.html', waiting=waiting, waiting_total=sum(row.amount for row in waiting),
        to_pay=to_pay, to_pay_total=sum(row.amount for row in to_pay), page=page, status=status,
        when=when, approval_on=settings['refund_approval'], limit=settings['refund_limit'],
        success=request.args.get('success'), message=request.args.get('message'))


@transaction.atomic
def decide_refund(request_id):
    from .legacy_views import get_current_actor, isadmin
    from .models import RefundRequest
    if not isadmin():
        return redirect(url_for('login'))

    def back(**query):
        return redirect(url_for('refund_approvals', workspace='administration', **query))

    decision, note = request.form.get('decision'), request.form.get('note', '').strip()
    row = RefundRequest.objects.select_for_update().filter(pk=request_id).first()
    if row is None or row.status != 'pending':
        return back(message='This request was already decided or cancelled.')
    if decision not in ('approve', 'reject'):
        return back(message='Choose approve or reject.')
    if decision == 'reject' and not note:
        return back(message='Write a reason for rejecting, so staff can tell the customer.')
    row.status = 'approved' if decision == 'approve' else 'rejected'
    row.decided_by, row.decided_at, row.decision_note = get_current_actor()[2], timezone.now(), note
    row.save(update_fields=['status', 'decided_by', 'decided_at', 'decision_note'])
    log(row, row.status)
    return back(success=f'{row.reference}: refund {row.status}. {row.requested_by} will be told.')


@transaction.atomic
def cancel_refund_request(request_id):
    from .legacy_views import can_access_page, isadmin
    from .models import RefundRequest
    row = RefundRequest.objects.select_for_update().filter(pk=request_id).first()
    # The route accepts any of the three return grants; the request must belong to a page this account may open.
    if row is None or not can_access_page(PAGES[row.kind][0]):
        return redirect(url_for('dashboard'))
    if row.status not in RefundRequest.OPEN or not (isadmin() or is_mine(row)):
        return redirect(bill_url(row, message='This request cannot be cancelled.'))
    close(row, 'cancelled')
    log(row, 'cancelled')
    return redirect(bill_url(row, success='Refund request cancelled.'))
