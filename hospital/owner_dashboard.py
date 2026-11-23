"""Administration > Owner Dashboard and Daily Closing (read-only).

Money figures come from transaction_workspace.build_report, the ledger behind All Transactions
and Collection History (docs/transaction-accounting.md). This module only groups that ledger's
events by day, doctor, hour and payment method; it adds no money formulas of its own, so every
total here equals the All Transactions total for the same dates. It never writes to the database.
"""
import calendar
from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal

from django.db.models import Count, Sum
from django.http import HttpResponseForbidden, HttpResponseNotAllowed

from .compat import get_current_request, render_template, url_for
from .models import (Admission, DischargeBill, MedicineReturn, MedicineSale, Patient,
                     PatientVisitReturn, TestBill, TestBillItem, TestBillReturn)
from .transaction_workspace import build_report

ZERO = Decimal(0)
MAX_DAYS = 366
WEEKDAYS = ('Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun')
PRESETS = (('today', 'Today'), ('7d', 'Last 7 days'), ('month', 'This month'),
           ('last_month', 'Last month'), ('30d', 'Last 30 days'), ('year', 'This year'))
# Ledger categories that belong to a doctor, and the dashboard column each one feeds.
DOCTOR_COLUMNS = {'Doctor Ticket': 'consultation', 'Visit Return': 'consultation',
                  'Pathology': 'pathology', 'Pathology Return': 'pathology',
                  'Admission Fee': 'inpatient', 'Discharge Bill': 'inpatient'}


def decimal(value):
    return Decimal(str(value or 0))


def parse_day(text):
    try:
        return date.fromisoformat((text or '').strip())
    except ValueError:
        return None


def choose_period(args, today):
    """Return (preset, start, end) from the query string; defaults to this month."""
    preset = args.get('period', '')
    start, end = parse_day(args.get('from')), parse_day(args.get('to'))
    if preset == 'custom' and start and end:
        start, end = min(start, end), max(start, end)
        if (end - start).days >= MAX_DAYS:
            start = end - timedelta(days=MAX_DAYS - 1)
        return preset, start, end
    if preset == 'today':
        return preset, today, today
    if preset == '7d':
        return preset, today - timedelta(days=6), today
    if preset == '30d':
        return preset, today - timedelta(days=29), today
    if preset == 'last_month':
        end = today.replace(day=1) - timedelta(days=1)
        return preset, end.replace(day=1), end
    if preset == 'year':
        return preset, today.replace(month=1, day=1), today
    return 'month', today.replace(day=1), today


def previous_period(start, end):
    """The same number of days immediately before the selected period."""
    days = (end - start).days + 1
    prior_end = start - timedelta(days=1)
    return prior_end - timedelta(days=days - 1), prior_end


def period_label(start, end):
    if start == end:
        return start.strftime('%d %b %Y')
    if start.year == end.year:
        return f"{start.strftime('%d %b')} – {end.strftime('%d %b %Y')}"
    return f"{start.strftime('%d %b %Y')} – {end.strftime('%d %b %Y')}"


def ledger(start, end):
    """All ledger events in the period, exactly as All Transactions selects them."""
    return build_report('', {'from_date': start.isoformat(), 'to_date': end.isoformat()})


def collections_by_method(rows):
    methods, refunds = defaultdict(Decimal), ZERO
    for event in rows:
        if event['type'] == 'Collection':
            methods[event['payment'] or 'Cash'] += event['cash']
        elif event['type'] == 'Return':
            refunds -= event['cash']
    ordered = sorted(methods.items(), key=lambda item: -item[1])
    largest = max([value for _, value in ordered] + [ZERO])
    return [dict(method=method, amount=amount, pct=float(amount / largest * 100) if largest > 0 else 0)
            for method, amount in ordered], refunds


def trend(rows, start, end):
    """Billing, collection and expenses per day (or per month for periods over 62 days)."""
    monthly = (end - start).days + 1 > 62
    buckets, cursor = {}, start
    while cursor <= end:
        key = cursor.isoformat()[:7] if monthly else cursor.isoformat()
        if key not in buckets:
            label = f'{calendar.month_abbr[cursor.month]} {cursor.year}' if monthly else cursor.strftime('%d %b')
            buckets[key] = dict(key=key, label=label, billing=ZERO, collection=ZERO, expense=ZERO,
                                weekend=not monthly and cursor.weekday() == 4)
        cursor += timedelta(days=1)
    for event in rows:
        bucket = buckets.get(event['time'][:7] if monthly else event['time'][:10])
        if not bucket:
            continue
        bucket['billing'] += event['billing']
        if event['type'] == 'Expense':
            bucket['expense'] -= event['amount']
        else:
            bucket['collection'] += event['cash']
    values = list(buckets.values())
    top = max([max(b['billing'], b['collection'], b['expense']) for b in values] + [ZERO])
    for bucket in values:
        for name in ('billing', 'collection', 'expense'):
            bucket[name + '_pct'] = round(float(max(bucket[name], ZERO) / top * 100), 1) if top > 0 else 0
    step = max(1, -(-len(values) // 12))  # About twelve axis labels at most.
    for index, bucket in enumerate(values):
        bucket['show_label'] = index % step == 0 or index == len(values) - 1
    return dict(buckets=values, monthly=monthly, top=top)


def doctor_income(rows):
    """Billing and cash per doctor: consultations, pathology they ordered, and inpatient bills."""
    table = {}
    for event in rows:
        column = DOCTOR_COLUMNS.get(event.get('source_category', event['category']))
        if not column:
            continue
        name = event.get('doctor') or 'Not assigned'
        row = table.setdefault(name, dict(name=name, tickets=0, consultation=ZERO, pathology=ZERO,
                                          inpatient=ZERO, collected=ZERO))
        row[column] += event['billing']
        row['collected'] += event['cash']
        if event['type'] == 'Billing' and event['category'] == 'Doctor Ticket':
            row['tickets'] += 1
    for row in table.values():
        row['total'] = row['consultation'] + row['pathology'] + row['inpatient']
    ordered = sorted(table.values(), key=lambda row: (row['name'] == 'Not assigned', -row['total'], row['name'].lower()))
    totals = {key: sum((row[key] for row in ordered), ZERO if key != 'tickets' else 0)
              for key in ('tickets', 'consultation', 'pathology', 'inpatient', 'total', 'collected')}
    return ordered, totals


def busiest_hours(rows):
    """Bills raised (tickets, pathology, admissions, discharges) by weekday and hour."""
    grid = [[0] * 24 for _ in WEEKDAYS]
    for event in rows:
        stamp = event['time']
        if event['type'] != 'Billing' or len(stamp) < 13 or not stamp[11:13].isdigit():
            continue
        day = parse_day(stamp[:10])
        if day:
            grid[day.weekday()][int(stamp[11:13])] += 1
    used = [hour for hour in range(24) if any(grid[day][hour] for day in range(7))]
    first, last = (min(used), max(used)) if used else (8, 20)
    hours = list(range(first, last + 1))
    peak = max([max(line) for line in grid] + [0])

    def level(count):
        return 0 if not count else min(4, 1 + int((count - 1) * 4 / peak)) if peak else 0
    rows_out = [dict(day=WEEKDAYS[day], cells=[dict(name=hour_label(hour), count=grid[day][hour], level=level(grid[day][hour]))
                                               for hour in hours]) for day in range(7)]
    by_hour = [sum(grid[day][hour] for day in range(7)) for hour in range(24)]
    by_day = [sum(line) for line in grid]
    busiest_hour = max(range(24), key=lambda hour: by_hour[hour]) if peak else None
    busiest_day = max(range(7), key=lambda day: by_day[day]) if peak else None
    return dict(hours=[dict(hour=hour, label=clock(hour).replace(' AM', 'a').replace(' PM', 'p'), name=hour_label(hour))
                       for hour in hours], rows=rows_out, total=sum(by_day),
                busiest_hour=hour_label(busiest_hour) if busiest_hour is not None else '-',
                busiest_hour_count=by_hour[busiest_hour] if busiest_hour is not None else 0,
                busiest_day=calendar.day_name[busiest_day] if busiest_day is not None else '-',
                busiest_day_count=by_day[busiest_day] if busiest_day is not None else 0)


def clock(hour):
    return f"{hour % 12 or 12} {'AM' if hour < 12 else 'PM'}"


def hour_label(hour):
    return f'{clock(hour)} – {clock((hour + 1) % 24)}'


def top_tests(start, end, limit=10):
    """Most billed services; returned bills excluded, as in Service Usage."""
    items = TestBillItem.objects.filter(test_bill__created_at__gte=start.isoformat(),
                                        test_bill__created_at__lte=end.isoformat() + ' 23:59:59',
                                        test_bill__testbillreturn__isnull=True)
    rows = {}
    for entry in items.values('service_id', 'service__name', 'test_name').annotate(uses=Count('id'), amount=Sum('price')):
        name = entry['service__name'] or entry['test_name'] or 'Unnamed service'
        key = ('service', entry['service_id']) if entry['service_id'] else ('name', name.strip().lower())
        row = rows.setdefault(key, dict(name=name, uses=0, amount=ZERO))
        row['uses'] += entry['uses']
        row['amount'] += decimal(entry['amount'])
    ordered = sorted(rows.values(), key=lambda row: (-row['uses'], -row['amount'], row['name'].lower()))[:limit]
    most = ordered[0]['uses'] if ordered else 0
    for row in ordered:
        row['pct'] = round(row['uses'] / most * 100, 1) if most else 0
    return ordered


def pharmacy(start, end):
    low, high = start.isoformat(), end.isoformat() + ' 23:59:59'
    sales = MedicineSale.objects.filter(sale_date__gte=low, sale_date__lte=high).aggregate(count=Count('id'), total=Sum('grand_total'))
    refunds = MedicineReturn.objects.filter(return_date__gte=low, return_date__lte=high).aggregate(total=Sum('refund_amount'))
    total, refund = decimal(sales['total']), decimal(refunds['total'])
    return dict(count=sales['count'], sales=total, refunds=refund, net=total - refund)


def activity(start, end):
    low, high = start.isoformat(), end.isoformat() + ' 23:59:59'
    visits = Patient.objects.filter(created_at__gte=low, created_at__lte=high)
    total = visits.count()
    returning = visits.filter(source_patient_id__isnull=False).count()
    return dict(visits=total, returning=returning, new=total - returning,
                test_bills=TestBill.objects.filter(created_at__gte=low, created_at__lte=high).count(),
                admissions=Admission.objects.filter(created_at__gte=low, created_at__lte=high).count(),
                discharges=Admission.objects.filter(discharged_at__gte=low, discharged_at__lte=high).count(),
                admitted_now=Admission.objects.filter(status='Admitted').count())


def largest_unpaid(limit=8):
    """Biggest unpaid bills right now (returned bills have no due)."""
    rows = []
    tickets = (Patient.objects.filter(doctor_due_amount__gt=0)
               .exclude(pk__in=PatientVisitReturn.objects.values('patient_id')).order_by('-doctor_due_amount')[:limit])
    for p in tickets:
        rows.append(dict(kind='Doctor ticket', ref=f'Ticket {p.daily_patient_id or p.pk}', person=p.name,
                         date=(p.created_at or '')[:10], due=decimal(p.doctor_due_amount),
                         link=url_for('ticket_print', patient_id=p.pk)))
    bills = (TestBill.objects.filter(due_amount__gt=0).select_related('patient')
             .exclude(pk__in=TestBillReturn.objects.values('test_bill_id')).order_by('-due_amount')[:limit])
    for b in bills:
        rows.append(dict(kind='Pathology bill', ref=b.invoice_no, person=b.patient.name, date=(b.created_at or '')[:10],
                         due=decimal(b.due_amount), link=url_for('test_bill_print', test_bill_id=b.pk)))
    for b in DischargeBill.objects.filter(due_amount__gt=0).select_related('patient').order_by('-due_amount')[:limit]:
        rows.append(dict(kind='Discharge bill', ref=b.bill_no, person=b.patient.name, date=(b.created_at or '')[:10],
                         due=decimal(b.due_amount), link=url_for('saved_discharge_bill_print', bill_id=b.pk)))
    return sorted(rows, key=lambda row: -row['due'])[:limit]


def change(current, previous):
    current, previous = Decimal(str(current)), Decimal(str(previous))
    return round(float((current - previous) / abs(previous) * 100), 1) if previous else None


def card(label, value, previous, icon, tone, higher_is_good=True, money=True, note=''):
    pct = change(value, previous)
    return dict(label=label, value=value, previous=previous, pct=pct, money=money, icon=icon, tone=tone, note=note,
                good=None if pct is None or pct == 0 else (pct > 0) == higher_is_good)


def admin_only(message):
    from .compat import redirect
    from .legacy_views import isadmin, isuser
    request = get_current_request()
    if not isadmin() and not isuser():
        return request, redirect(url_for('login'))
    if not isadmin():
        return request, HttpResponseForbidden(message)
    if request.method != 'GET':
        return request, HttpResponseNotAllowed(['GET'])
    return request, None


def owner_dashboard():
    from .legacy_views import current_calendar_date_text
    request, denied = admin_only('The owner dashboard is available to administrators only.')
    if denied:
        return denied
    today = date.fromisoformat(current_calendar_date_text())
    preset, start, end = choose_period(request.GET, today)
    prior_start, prior_end = previous_period(start, end)
    report, prior = ledger(start, end), ledger(prior_start, prior_end)
    rows = report['transaction_rows']
    stock, prior_stock = pharmacy(start, end), pharmacy(prior_start, prior_end)
    people, prior_people = activity(start, end), activity(prior_start, prior_end)
    methods, refunds = collections_by_method(rows)
    doctors, doctor_totals = doctor_income(rows)
    from .bed_board import occupancy_summary
    cards = [
        card('Total billing', report['total_billing'], prior['total_billing'], 'fa-file-invoice-dollar', 'blue',
             note='Bills issued, less discounts and returns'),
        card('Total collection', report['total_collected'], prior['total_collected'], 'fa-money-bill-wave', 'green',
             note='Cash received, less refunds'),
        card('Net cash', report['net_cash'], prior['net_cash'], 'fa-vault', 'navy', note='Collection less paid expenses'),
        card('Expenses', report['expense_total'], prior['expense_total'], 'fa-wallet', 'amber', higher_is_good=False,
             note='Recorded daily expenses'),
        card('Outstanding due', report['total_due'], prior['total_due'], 'fa-bell', 'red', higher_is_good=False,
             note='Unpaid balance on ' + end.strftime('%d %b %Y')),
        card('Pharmacy net sales', stock['net'], prior_stock['net'], 'fa-pills', 'teal',
             note=f"{stock['count']} sale{'' if stock['count'] == 1 else 's'}, less returns"),
        card('Patient visits', people['visits'], prior_people['visits'], 'fa-user-group', 'purple', money=False,
             note=f"{people['new']} new · {people['returning']} returning"),
        card('Admissions', people['admissions'], prior_people['admissions'], 'fa-bed-pulse', 'rose', money=False,
             note=f"{people['discharges']} discharged in period"),
    ]
    return render_template(
        'owner_dashboard.html', presets=PRESETS, preset=preset, start=start.isoformat(), end=end.isoformat(),
        today=today.isoformat(), period_label=period_label(start, end),
        prior_label=period_label(prior_start, prior_end), cards=cards, trend=trend(rows, start, end),
        methods=methods, refunds=refunds, doctors=doctors, doctor_totals=doctor_totals,
        heat=busiest_hours(rows), tests=top_tests(start, end), stock=stock, people=people,
        beds=occupancy_summary(), unpaid=largest_unpaid(),
        closing_url=url_for('daily_closing', date=end.isoformat()),
        transactions_url=url_for('all_transation', from_date=start.isoformat(), to_date=end.isoformat()),
    )


def daily_closing():
    from .legacy_views import current_calendar_date_text, current_timestamp_text, get_current_actor
    request, denied = admin_only('The daily closing report is available to administrators only.')
    if denied:
        return denied
    today = date.fromisoformat(current_calendar_date_text())
    day = parse_day(request.GET.get('date')) or today
    report = ledger(day, day)
    rows = report['transaction_rows']
    methods, refunds = collections_by_method(rows)
    doctors, doctor_totals = doctor_income(rows)
    past_due = report['past_due_collection']
    return render_template(
        'daily_closing.html', day=day.isoformat(), day_label=day.strftime('%A, %d %B %Y'), today=today.isoformat(),
        previous_day=(day - timedelta(days=1)).isoformat(), next_day=(day + timedelta(days=1)).isoformat(),
        report=report, methods=methods, refunds=refunds, new_collection=report['total_collected'] + refunds - past_due,
        past_due=past_due, gross_collection=report['total_collected'] + refunds,
        doctors=doctors[:8], doctor_totals=doctor_totals, tests=top_tests(day, day, limit=5),
        stock=pharmacy(day, day), people=activity(day, day), expenses=report['expense_records'],
        prepared_by=get_current_actor()[2], generated_at=current_timestamp_text(),
        dashboard_url=url_for('owner_dashboard', period='custom', **{'from': day.isoformat(), 'to': day.isoformat()}),
    )
