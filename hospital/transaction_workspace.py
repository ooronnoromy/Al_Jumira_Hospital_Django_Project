"""Hospital financial events: billing and cash movements use their own dates."""
import csv
from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation
from io import StringIO
from django.core.paginator import Paginator
from django.db import transaction
from django.http import HttpResponse
from .compat import request, redirect, render_template, url_for
from .models import (Patient, TestBill, DischargeBill, Admission, DailyExpense,
                     DoctorFeeDueCollection, DueSettlement, PatientVisitReturn, TestBillReturn, Doctor)

CENT = Decimal('0.01')

def money(value):
    try:
        result = Decimal(str(value or 0))
        if not result.is_finite():
            raise ValueError
        return result.quantize(CENT)
    except (InvalidOperation, ValueError):
        raise ValueError('Enter a valid finite amount.')


def collect_due(kind, source_id):
    from .legacy_views import isadmin, isuser, current_timestamp_text, get_current_actor, add_system_log
    if not (isadmin() or isuser()):
        return redirect(url_for('login'))
    if request.method != 'POST':
        return HttpResponse('Use POST to collect a due.', status=405, headers={'Allow': 'POST'})
    model, total_field, paid_field, due_field, endpoint = {
        'doctor': (Patient, 'doctor_fee', 'doctor_paid_amount', 'doctor_due_amount', 'doctor_fee_due_collection'),
        'pathology': (TestBill, 'total_amount', 'received_amount', 'due_amount', 'test_due_collection'),
        'discharge': (DischargeBill, 'gross_amount', 'paid_amount', 'due_amount', 'discharge_due_collection'),
    }[kind]
    try:
        collected, discount = money(request.form.get('collection_amount')), money(request.form.get('due_discount'))
        if collected < 0 or discount < 0 or collected + discount <= 0:
            raise ValueError('Enter a positive collection amount or due discount.')
        method = request.form.get('payment_method', 'Cash')
        if method not in ('Cash', 'Bkash', 'Nagad', 'Card', 'Bank'):
            raise ValueError('Choose a valid payment method.')
        with transaction.atomic():
            bill = model.objects.select_for_update().get(pk=source_id)
            if (kind == 'doctor' and PatientVisitReturn.objects.filter(patient_id=source_id).exists()) or (kind == 'pathology' and TestBillReturn.objects.filter(test_bill_id=source_id).exists()):
                raise ValueError('This bill has been returned and cannot accept payments.')
            previous = money(getattr(bill, due_field))
            if collected + discount > previous:
                raise ValueError('Collection and discount cannot exceed the outstanding due. Refresh the balance and try again.')
            if previous <= 0:
                raise ValueError('No due amount is pending for this bill.')
            remaining = previous - collected - discount
            setattr(bill, total_field, money(getattr(bill, total_field)) - discount)
            setattr(bill, paid_field, money(getattr(bill, paid_field)) + collected)
            setattr(bill, due_field, remaining)
            if kind != 'doctor':
                field = 'discount_amount' if kind == 'pathology' else 'discount'
                setattr(bill, field, money(getattr(bill, field)) + discount)
                bill.change_amount = 0
            if kind == 'discharge':
                bill.updated_at = current_timestamp_text()
            bill.save()
            values = dict(previous_due=previous, collection_amount=collected, discount_amount=discount,
                          remaining_due=remaining, payment_method=method, note=request.form.get('discount_note', '').strip(),
                          collected_by=get_current_actor()[2], created_at=current_timestamp_text())
            if kind == 'doctor':
                DoctorFeeDueCollection.objects.create(patient_id=source_id, **values)
            else:
                settlement = DueSettlement.objects.create(source=kind, source_id=source_id, **values)
            reference = f'Ticket {bill.daily_patient_id or bill.pk}' if kind == 'doctor' else (bill.invoice_no if kind == 'pathology' else bill.bill_no)
            prefix = {'doctor': 'Doctor fee due collected', 'pathology': 'Test due settled', 'discharge': 'Discharge due settled'}[kind]
            add_system_log(f'{prefix}: {reference} (collected {collected:.2f}, discount {discount:.2f})',
                           patient_id=bill.pk if kind == 'doctor' else bill.patient_id)
    except model.DoesNotExist:
        return redirect(url_for(endpoint, message='Bill not found.'))
    except ValueError as error:
        return redirect(url_for(endpoint, message=str(error)))
    if kind == 'doctor':
        return redirect(url_for('ticket_print', patient_id=source_id, return_to='doctor_due'))
    if kind == 'pathology':
        return redirect(url_for('test_bill_print', test_bill_id=source_id, return_to='due', settlement_id=settlement.pk))
    return redirect(url_for('saved_discharge_bill_print', bill_id=source_id))


def build_report(selected_date='', args=None):
    from .legacy_views import current_calendar_date_text
    args = args or {}
    today = current_calendar_date_text()
    try:
        end = date.fromisoformat(args.get('to_date') or selected_date or today)
        start = date.fromisoformat(args.get('from_date') or selected_date or today)
        if start > end or start.replace(day=1) == date.min or end == date.max:
            raise ValueError
    except ValueError:
        start = end = date.fromisoformat(today)
    events = []
    departments = dict(Doctor.objects.values_list('name', 'department'))
    settlements = defaultdict(list)
    for event in DoctorFeeDueCollection.objects.all():
        settlements[('doctor', event.patient_id)].append(event)
    for event in DueSettlement.objects.all():
        settlements[(event.source, event.source_id)].append(event)
    visit_returns = {r.patient_id: r for r in PatientVisitReturn.objects.select_related('patient')}
    test_returns = {r.test_bill_id: r for r in TestBillReturn.objects.all()}

    def add(type_, category, ref, person, time, amount, payment='', detail='', billing=0, cash=0, due=0, status='Completed', link='', department=''):
        events.append(dict(type=type_, category=category, ref=ref, person=person or '-', time=time or '', amount=money(amount),
                           payment=payment or 'Cash', detail=detail, billing=money(billing), cash=money(cash), due=money(due),
                           status=status, department=department, direction='outflow' if money(amount) < 0 else 'inflow', link=link))

    def bill_events(kind, bill, category, ref, total, paid, due, timestamp, person, method, link, department='', doctor=''):
        first_event = len(events)
        history = settlements[(kind, bill.pk)]
        discounts = sum((money(e.discount_amount) for e in history), Decimal(0))
        payments = sum((money(e.collection_amount) for e in history), Decimal(0))
        initial_total, initial_paid = money(total) + discounts, min(money(paid), money(total)) - payments
        initial_due = initial_total - initial_paid
        if any((event.note or '').startswith('Recovered from legacy audit log') for event in history):
            method = 'Unknown'
        add('Billing', category, ref, person, timestamp, initial_total, method, billing=initial_total, due=initial_due,
            status='Pending' if initial_due > 0 else 'Completed', link=link)
        if initial_paid:
            add('Collection', category, ref, person, timestamp, initial_paid, method, cash=initial_paid, link=link)
        for e in history:
            if e.collection_amount:
                add('Collection', category, ref, person, e.created_at, e.collection_amount, e.payment_method,
                    cash=e.collection_amount, due=-money(e.collection_amount), detail=e.note, link=link)
                events[-1].update(is_due_collection=True, previous_due=money(e.previous_due),
                                  remaining_due=money(e.remaining_due), discount_amount=money(e.discount_amount),
                                  collected_by=e.collected_by or '')
            if e.discount_amount:
                add('Discount', category, ref, person, e.created_at, -money(e.discount_amount), 'Adjustment',
                    billing=-money(e.discount_amount), due=-money(e.discount_amount), detail=e.note, link=link)
                events[-1].update(previous_due=money(e.previous_due), remaining_due=money(e.remaining_due),
                                  collection_amount=money(e.collection_amount), adjusted_by=e.collected_by or '')

        for event in events[first_event:]:
            event['balance_key'] = (kind, bill.pk)
            event['department'] = department
            # Attribution label for the owner dashboard; never used in totals.
            event['doctor'] = (doctor or '').strip()

    for p in Patient.objects.all():
        if not money(p.doctor_fee) and not settlements[('doctor', p.pk)]:
            continue
        bill_events('doctor', p, 'Doctor Ticket', f'Ticket {p.daily_patient_id or p.pk}', p.doctor_fee, p.doctor_paid_amount,
                    p.doctor_due_amount, p.created_at, p.name, p.doctor_payment_method,
                    url_for('ticket_print', patient_id=p.pk), departments.get(p.doctor_name, ''), p.doctor_name)
    test_bill_doctors = {}
    for b in TestBill.objects.select_related('patient'):
        r = test_returns.get(b.pk)
        test_bill_doctors[b.pk] = b.doctor_name
        bill_events('pathology', b, 'Pathology', b.invoice_no,
                    r.original_total_amount if r else b.total_amount, r.original_received_amount if r else b.received_amount,
                    r.original_due_amount if r else b.due_amount, b.created_at, b.patient.name, b.payment_method,
                    url_for('test_bill_print', test_bill_id=b.pk), 'Pathology', b.doctor_name)
    for b in DischargeBill.objects.select_related('patient', 'admission__doctor'):
        bill_events('discharge', b, 'Discharge Bill', b.bill_no, b.gross_amount, b.paid_amount, b.due_amount,
                    b.created_at, b.patient.name, b.payment_method, url_for('saved_discharge_bill_print', bill_id=b.pk), b.admission.doctor.department if b.admission.doctor else '',
                    b.admission.doctor.name if b.admission.doctor else '')
    for a in Admission.objects.select_related('patient', 'doctor').exclude(admission_fee=0):
        ref, amount = f'Admission #{a.pk}', money(a.admission_fee)
        link = url_for('admission_form_print', admission_id=a.pk)
        add('Billing', 'Admission Fee', ref, a.patient.name, a.created_at, amount, billing=amount, link=link, department=a.doctor.department if a.doctor else '')
        add('Collection', 'Admission Fee', ref, a.patient.name, a.created_at, amount, cash=amount, link=link, department=a.doctor.department if a.doctor else '')
        events[-2]['doctor'] = events[-1]['doctor'] = a.doctor.name if a.doctor else ''
    for r in visit_returns.values():
        # Visit returns retain the ticket's fee; cancel the unpaid part and refund only cash actually returned.
        p = r.patient
        cancelled_due = max(money(p.doctor_fee) - money(p.doctor_paid_amount), Decimal(0))
        adjustment = cancelled_due + money(r.refund_amount)
        add('Return', 'Visit Return', r.return_no, r.patient_name, r.return_date + ' ' + (r.created_at or '')[11:],
            -money(r.refund_amount), 'Cash', r.reason, billing=-adjustment, cash=-money(r.refund_amount), due=-cancelled_due)
        events[-1]['balance_key'] = ('doctor', p.pk)
        events[-1]['department'] = departments.get(r.doctor_name, '')
        events[-1]['doctor'] = (r.doctor_name or '').strip()
    for r in test_returns.values():
        cancelled_due = max(money(r.original_total_amount) - min(money(r.original_received_amount), money(r.original_total_amount)), Decimal(0))
        add('Return', 'Pathology Return', r.return_no, r.patient_name, r.return_date + ' ' + (r.created_at or '')[11:],
            -money(r.refund_amount), 'Cash', r.reason, billing=-(cancelled_due + money(r.refund_amount)), cash=-money(r.refund_amount), due=-cancelled_due)
        events[-1]['balance_key'] = ('pathology', r.test_bill_id)
        events[-1]['department'] = 'Pathology'
        events[-1]['doctor'] = (test_bill_doctors.get(r.test_bill_id) or '').strip()
    expenses = []
    for e in DailyExpense.objects.all():
        timestamp = e.expense_date + ' ' + (e.created_at or '')[11:]
        add('Expense', 'Daily Expenses', f'EXP-{e.pk:06}', e.vendor, timestamp, -money(e.amount), e.payment_method,
            f'{e.category}: {e.description or ""}', cash=-money(e.amount) if e.payment_method != 'Due' else 0,
            status='Pending' if e.payment_method == 'Due' else 'Completed')
        if start.isoformat() <= e.expense_date <= end.isoformat():
            expenses.append(dict(id=e.pk, date=e.expense_date, category=e.category, description=e.description, vendor=e.vendor,
                                 amount=e.amount, payment=e.payment_method, note=e.note, created_by=e.created_by, created_at=timestamp))
    bill_dates = {e['balance_key']: e['time'][:10] for e in events
                  if e['type'] == 'Billing' and 'balance_key' in e}
    for event in events:
        if event.get('is_due_collection') and bill_dates.get(event.get('balance_key'), event['time'][:10]) < event['time'][:10]:
            event['source_category'] = event['category']
            event['due_date'] = bill_dates[event['balance_key']]
            event['category'] = 'Past Due Collection'
            event['is_past_due_collection'] = True
    selected = [e for e in events if start.isoformat() <= e['time'][:10] <= end.isoformat()]
    selected.sort(key=lambda e: (e['time'], e['ref'], e['type']), reverse=True)
    total_billing = sum((e['billing'] for e in selected), Decimal(0))
    total_collected = sum((e['cash'] for e in selected if e['type'] != 'Expense'), Decimal(0))
    # Outstanding is an as-of balance, including bills raised before the selected range.
    balances = defaultdict(Decimal)
    for e in events:
        if e['time'][:10] <= end.isoformat():
            balances[e.get('balance_key', (e['category'], e['ref']))] += e['due']
    total_due = sum(balances.values(), Decimal(0))
    # Today's receivables belong to bills issued today, regardless of report filters.
    today_bill_keys = {e['balance_key'] for e in events
                       if e['type'] == 'Billing' and e['time'][:10] == today and 'balance_key' in e}
    today_balances = defaultdict(Decimal)
    for e in events:
        if e.get('balance_key') in today_bill_keys and e['time'][:10] <= today:
            today_balances[e['balance_key']] += e['due']
    todays_due = sum((max(value, Decimal(0)) for value in today_balances.values()), Decimal(0))
    expense_total = -sum((e['amount'] for e in selected if e['type'] == 'Expense'), Decimal(0))
    # Read-only comparisons with the previous calendar month.
    prior_end = start.replace(day=1) - timedelta(days=1)
    prior_start = prior_end.replace(day=1)
    prior = [e for e in events if prior_start.isoformat() <= e['time'][:10] <= prior_end.isoformat()]
    previous_values = {
        'Billing': sum((e['billing'] for e in prior), Decimal(0)),
        'Collection': sum((e['cash'] for e in prior if e['type'] != 'Expense'), Decimal(0)),
        'Expense': -sum((e['amount'] for e in prior if e['type'] == 'Expense'), Decimal(0)),
        None: sum((e['due'] for e in events if e['time'][:10] <= prior_end.isoformat()), Decimal(0)),
    }
    cards = []
    for label, value, type_, tone, icon in [('Total Billing', total_billing, 'Billing', 'billing', 'file-invoice-dollar'),
        ('Total Collection', total_collected, 'Collection', 'collection', 'money-bill-wave'),
        ('Total Due', total_due, None, 'due', 'bell'), ('Total Expenses', expense_total, 'Expense', 'expense', 'wallet')]:
        previous = previous_values[type_]
        trend = round((value - previous) / abs(previous) * 100, 1) if previous else None
        cards.append(dict(label=label, value=value, trend=trend, trend_good=(trend <= 0 if type_ in (None, 'Expense') else trend >= 0) if trend is not None else None, count=sum(e['type'] == type_ for e in selected) if type_ else sum(value > 0 for value in balances.values()),
                          note='Outstanding as of end date' if not type_ else ('Cash received less refunds' if type_ == 'Collection' else 'Selected period'), tone=tone, icon='fas fa-'+icon))
    sections = []
    for category, icon in [('Daily Expenses','wallet'),('Doctor Ticket','ticket'),('Pathology','flask'),('Visit Return','rotate-left'),('Pathology Return','vials'),('Admission Fee','bed'),('Discharge Bill','file-medical')]:
        rows = [e for e in selected if e['category'] == category and e['type'] != 'Collection']
        sections.append(dict(label=category, value=sum((e['billing'] if e['type'] not in ('Expense','Return') else e['amount'] for e in rows), Decimal(0)), count=len(rows), icon='fas fa-'+icon, tone={'Daily Expenses':'expense','Pathology Return':'purple'}.get(category, 'billing'), meta='Selected period'))
    bill_categories = {e['balance_key']: e['category'] for e in events
                       if e['type'] == 'Billing' and 'balance_key' in e}
    past_due_collections = [e for e in selected if e.get('is_past_due_collection')]
    report_bill_keys = {e['balance_key'] for e in selected
                        if e['type'] == 'Billing' and 'balance_key' in e}
    service_breakdown = []
    for category in ('Doctor Ticket', 'Pathology', 'Visit Return', 'Pathology Return', 'Admission Fee', 'Discharge Bill', 'Past Due Collection', 'Daily Expenses'):
        rows = [e for e in selected if e['category'] == category]
        bills = [e for e in rows if e['type'] in ('Billing', 'Return', 'Expense') or category == 'Past Due Collection']
        rates = {e['billing'] for e in bills if e['type'] == 'Billing'}
        service_breakdown.append(dict(label=category, count=len(bills),
            rate=next(iter(rates)) if category == 'Doctor Ticket' and len(rates) == 1 else None,
            billing=sum((e['billing'] for e in rows), Decimal(0)),
            due=sum((balance for key, balance in balances.items()
                     if key in report_bill_keys and bill_categories.get(key) == category), Decimal(0)),
            collected=sum((e['cash'] for e in rows), Decimal(0))))
    filtered = [e for e in selected if (not args.get('type') or e['type'] == args['type']
                or (args['type'] == 'Past Due Collection' and e.get('is_past_due_collection'))) and
                (not args.get('category') or e['category'] == args['category']) and
                (not args.get('payment') or e['payment'] == args['payment']) and
                (not args.get('keyword') or args['keyword'].casefold() in ' '.join(str(e.get(k) or '') for k in ('ref','person','detail','category','source_category')).casefold())]
    filters = {k: args.get(k, '') for k in ('type','category','payment','keyword')}
    filters.update(from_date=start.isoformat(), to_date=end.isoformat())
    return dict(selected_date=end.isoformat(), selected_month=end.isoformat()[:7], previous_date=(end-timedelta(days=1)).isoformat(),
                next_date=(end+timedelta(days=1)).isoformat(), filters=filters, summary_cards=cards, section_cards=sections,
                transaction_rows=filtered, expense_records=expenses, return_records=[], total_billing=total_billing,
                total_collected=total_collected, total_due=total_due, net_cash=sum((e['cash'] for e in selected), Decimal(0)),
                today=today, todays_due=todays_due, todays_due_count=sum(value > 0 for value in today_balances.values()),
                service_breakdown=service_breakdown, expense_total=expense_total,
                report_bill_due=sum(row['due'] for row in service_breakdown),
                past_due_collection=sum((e['amount'] for e in past_due_collections), Decimal(0)),
                past_due_collection_count=len(past_due_collections),
                adjustment_rows=[e for e in selected if e['type'] == 'Discount'],
                adjustment_total=-sum((e['amount'] for e in selected if e['type'] == 'Discount'), Decimal(0)),
                paid_expenses=-sum((e['cash'] for e in selected if e['type'] == 'Expense'), Decimal(0)),
                categories=[c['label'] for c in sections] + ['Past Due Collection'], month_summary={})


def today_due_collections():
    from .legacy_views import isadmin, isuser, current_calendar_date_text
    if not (isadmin() or isuser()):
        return redirect(url_for('login'))
    today = current_calendar_date_text()
    report = build_report(today)
    rows = [row for row in report['transaction_rows'] if row.get('is_due_collection')]
    return render_template('today_due_collections.html', admin=isadmin(), today=today, rows=rows,
        total=sum((row['amount'] for row in rows), Decimal(0)),
        services=[dict(label=label, total=sum((row['amount'] for row in rows if row.get('source_category', row['category']) == label), Decimal(0)))
                  for label in ('Doctor Ticket', 'Pathology', 'Discharge Bill')])


def transaction_workspace():
    from .legacy_views import isadmin
    report = build_report(request.args.get('date', ''), request.args)
    if request.args.get('export') == 'csv':
        stream = StringIO()
        writer = csv.writer(stream)
        writer.writerow(['Date & Time','Type','Category','Reference','Patient / Party','Amount (Tk)','Payment Method','Status'])
        for e in report['transaction_rows']:
            # Spreadsheet formula protection for user-entered text.
            writer.writerow([("'"+str(v)) if isinstance(v, str) and v.startswith(('=','+','-','@')) else v for v in
                             (e['time'],e['type'],e['category'],e['ref'],e['person'],e['amount'],e['payment'],e['status'])])
        response = HttpResponse(stream.getvalue(), content_type='text/csv; charset=utf-8')
        response['Content-Disposition'] = 'attachment; filename="hospital-transactions.csv"'
        return response
    size = request.args.get('per_page', '10')
    size = int(size) if size in ('10','25','50','100') else 10
    page = Paginator(report['transaction_rows'], size).get_page(request.args.get('page'))
    report.update(page=page, per_page=size, transaction_rows=page.object_list)
    def link(**changes):
        return url_for('all_transation', **{**report['filters'], 'per_page':size, **changes})
    from .legacy_views import parse_stored_datetime
    def tx_time(value):
        parsed = parse_stored_datetime(value)
        return parsed.strftime('%I:%M %p').lstrip('0') if parsed else ''
    def tx_date(value):
        parsed = parse_stored_datetime(value)
        return parsed.strftime('%d %b %Y') if parsed else value[:10]
    report.update(tx_time=tx_time, tx_date=tx_date, filter_url=link, print_url=url_for('all_transation_print', **report['filters']), export_url=link(export='csv'))
    return render_template('all_transation.html', admin=isadmin(), **report)
