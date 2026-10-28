"""Billing-period reports based on saved hospital invoices and their current balances."""
import csv
import math
from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal
from io import StringIO

from django.db.models import OuterRef, Subquery
from django.http import HttpResponse

from .compat import request, redirect, render_template, url_for
from .models import Doctor, Patient, TestBill, DischargeBill

COLORS = ['#2461ff', '#ed1234', '#b38af5', '#ff9b48', '#8293ac', '#41b2dc', '#7173db']


def money(value):
    return Decimal(str(value or 0)).quantize(Decimal('0.01'))


def build_report(params, today=None):
    today = today or date.today()
    error = ''
    try:
        start = date.fromisoformat(params.get('from_date') or today.replace(day=1).isoformat())
        end = date.fromisoformat(params.get('to_date') or today.isoformat())
        if end == date.max or start > end or (end - start).days > 365:
            raise ValueError
    except (ValueError, TypeError):
        start, end = today.replace(day=1), today
        error = 'Choose a valid date range of up to 366 days, with the start date before the end date.'
    doctor = params.get('doctor', '').strip()
    department = params.get('department', '').strip()
    report_type = params.get('report_type', 'collection')
    if report_type not in ('collection', 'billing', 'due'):
        report_type = 'collection'
    doctors = list(Doctor.objects.order_by('name', 'id').values('name', 'department'))
    departments = sorted({d['department'] for d in doctors if d['department']} | {'Pathology', 'Outpatient', 'Inpatient'})
    department_query = Doctor.objects.filter(name=OuterRef('doctor_name')).order_by('id').values('department')[:1]
    date_from, date_until = start.isoformat(), (end + timedelta(days=1)).isoformat()
    outpatient = Patient.objects.filter(created_at__gte=date_from, created_at__lt=date_until).exclude(
        patientvisitreturn__isnull=False).annotate(report_department=Subquery(department_query))
    tests = TestBill.objects.filter(created_at__gte=date_from, created_at__lt=date_until).exclude(testbillreturn__isnull=False)
    # Discharge totals belong to the saved discharge date, falling back to creation date.
    from django.db.models import TextField, Value
    from django.db.models.functions import Coalesce, NullIf
    inpatients = DischargeBill.objects.annotate(report_date=Coalesce(
        NullIf('discharge_date', Value(''), output_field=TextField()), 'created_at', output_field=TextField()
    )).filter(report_date__gte=date_from, report_date__lt=date_until).select_related('admission__doctor', 'patient')
    rows = []
    def append(day, dept, name, billed, collected, due, method):
        if (doctor and name != doctor) or (department and dept != department):
            return
        billed, collected, due = money(billed), money(collected), money(due)
        if billed == 0 and collected == 0 and due == 0:
            return
        rows.append({'date': day[:10], 'department': dept, 'doctor': name or 'Unassigned',
                     'billed': billed, 'collected': collected, 'due': due, 'method': method or 'Unspecified'})
    for row in outpatient.values('created_at', 'report_department', 'doctor_name', 'doctor_fee', 'doctor_paid_amount', 'doctor_due_amount'):
        append(row['created_at'], row['report_department'] or 'Outpatient', row['doctor_name'], row['doctor_fee'], row['doctor_paid_amount'], row['doctor_due_amount'], 'Unspecified')
    for row in tests.values('created_at', 'doctor_name', 'total_amount', 'received_amount', 'due_amount', 'payment_method'):
        append(row['created_at'], 'Pathology', row['doctor_name'], row['total_amount'], row['received_amount'], row['due_amount'], row['payment_method'])
    department_by_doctor = {}
    for d in doctors:
        department_by_doctor.setdefault(d['name'], d['department'])
    for row in inpatients:
        name = row.admission.doctor.name if row.admission.doctor_id else row.patient.doctor_name
        append(row.report_date, department_by_doctor.get(name) or 'Inpatient', name, row.gross_amount, row.paid_amount, row.due_amount, row.payment_method)
    totals = {key: sum((r[key] for r in rows), Decimal('0')) for key in ('billed', 'collected', 'due')}
    rate = float(totals['collected'] / totals['billed'] * 100) if totals['billed'] else 0
    metric = {'collection': 'collected', 'billing': 'billed', 'due': 'due'}[report_type]
    by_date, by_department, by_method = defaultdict(Decimal), defaultdict(Decimal), defaultdict(Decimal)
    for row in rows:
        by_date[row['date']] += row[metric]
        by_department[row['department']] += row['collected']
        by_method[row['method']] += row['collected']
    days = (end - start).days + 1
    bucket_size = max(1, math.ceil(days / 8))
    trend = []
    for offset in range(0, days, bucket_size):
        day = start + timedelta(days=offset)
        value = sum((by_date[(day + timedelta(days=i)).isoformat()] for i in range(min(bucket_size, days - offset))), Decimal('0'))
        trend.append({'label': day.strftime('%d %b'), 'value': float(value)})
    ceiling = max(1, max((r['value'] for r in trend), default=0))
    ceiling = math.ceil(ceiling / (10 ** max(0, len(str(int(ceiling))) - 1))) * (10 ** max(0, len(str(int(ceiling))) - 1))
    for index, row in enumerate(trend):
        row.update(x=55 + index * 500 / max(1, len(trend) - 1), y=170 - row['value'] / ceiling * 135)
    points = ' '.join(f"{r['x']:.2f},{r['y']:.2f}" for r in trend)
    departments_chart, stops, position = [], [], 0
    for index, (name, value) in enumerate(sorted(by_department.items(), key=lambda item: item[1], reverse=True)):
        if value <= 0:
            continue
        share = float(value / totals['collected'] * 100) if totals['collected'] else 0
        color = COLORS[index % len(COLORS)]
        departments_chart.append({'name': name, 'value': value, 'share': share, 'color': color})
        stops.append(f'{color} {position:.3f}% {position + share:.3f}%')
        position += share
    methods = ['Cash', 'Card', 'Bkash', 'Nagad', 'Bank']
    methods += sorted(set(by_method) - set(methods))
    max_method = max([float(v) for v in by_method.values()] or [1]) or 1
    method_chart = [{'name': name, 'value': by_method[name], 'height': float(by_method[name]) / max_method * 100,
                     'color': COLORS[index % len(COLORS)]} for index, name in enumerate(methods)]
    return dict(from_date=start.isoformat(), to_date=end.isoformat(), selected_doctor=doctor,
                selected_department=department, report_type=report_type, error=error,
                doctors=sorted({d['name'] for d in doctors if d['name']}), departments=departments,
                totals=totals, rate=rate, rows=rows, trend=trend, points=points,
                area=f'55,170 {points} {trend[-1]["x"]:.2f},170',
                axes=[{'y': 170 - i * 135 / 4, 'value': ceiling * i / 4} for i in range(5)],
                department_chart=departments_chart, donut=', '.join(stops) or '#eaf0fa 0% 100%',
                method_chart=method_chart, trend_title={'collection': 'Monthly Collection Trend', 'billing': 'Billing Trend', 'due': 'Outstanding Dues Trend'}[report_type])


def hr_reports():
    from .legacy_views import isadmin, isuser, current_calendar_date_text
    if not isadmin() and not isuser():
        return redirect(url_for('login'))
    data = build_report(request.args, date.fromisoformat(current_calendar_date_text()))
    if request.args.get('export') == 'csv':
        if data['error']:
            return HttpResponse(data['error'], status=400, content_type='text/plain')
        output = StringIO()
        writer = csv.writer(output)
        writer.writerow(['Date', 'Department', 'Doctor', 'Billed (Tk)', 'Collected (Tk)', 'Due (Tk)', 'Payment method'])
        def safe(value):
            text = str(value)
            return "'" + text if text.lstrip().startswith(('=', '+', '-', '@')) else text
        for row in sorted(data['rows'], key=lambda row: (row['date'], row['department'])):
            writer.writerow([safe(row[key]) for key in ('date', 'department', 'doctor', 'billed', 'collected', 'due', 'method')])
        response = HttpResponse('Ã¯Â»Â¿' + output.getvalue(), content_type='text/csv; charset=utf-8')
        response['Content-Disposition'] = f'attachment; filename="hr-reports-{data["from_date"]}-{data["to_date"]}.csv"'
        return response
    return render_template('hr_reports.html', **data)
