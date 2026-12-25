"""HR & Payroll stage 4: salary sheet, payment list, yearly report (screen, print, Excel) and the salary certificate.

Every report is built once as {title, columns, rows}; the page, the print view and the Excel file only show it.
"""
import re
from decimal import Decimal
from io import BytesIO
from xml.sax.saxutils import escape
from zipfile import ZIP_DEFLATED, ZipFile

from django.core.paginator import Paginator
from django.http import Http404, HttpResponse
from django.utils import timezone
from django.utils.cache import add_never_cache_headers

from .compat import get_current_request, render_template
from .hr_attendance import ONE_DAY, _month, _number, hours
from .hr_pay import LABELS, ZERO, next_month, with_paid
from .hr_payroll import _actor, _guest, _render, employees, salaries_on

ROWS = 50
PLUS = [(name, LABELS[name], (name,)) for name in ('basic', 'house_rent', 'medical', 'transport', 'other_allowance')] + [
    ('overtime', 'Overtime', ('overtime',)), ('bonus', 'Bonus', ('bonus',)),
    ('settlement', 'Settlement', ('leave_pay', 'gratuity', 'fund_out', 'fund_out_hospital')), ('plus', 'Other additions', ('typed',))]
MINUS = [('absence', 'Absence', ('absent', 'unpaid_leave')), ('fund', 'Provident fund', ('fund',)), ('tax', 'Income tax', ('tax',)),
         ('loan', 'Loan', ('loan',)), ('minus', 'Other deductions', ('other_deduction', 'typed'))]


def _sums(slips):
    """Amounts of these payslips by column."""
    found = {}
    for slip in slips:
        for line in slip.lines.all():
            for key, _, kinds in (MINUS if line.is_deduction else PLUS):
                if line.kind in kinds:
                    found[key] = found.get(key, ZERO) + line.amount
    for name in ('earnings', 'deductions', 'net', 'paid', 'hospital_fund'):
        found[name] = sum((getattr(slip, name) for slip in slips), ZERO)
    found['left'] = found['net'] - found['paid']
    return found


def _table(title, text, groups, amounts):
    """groups are [(text cells, payslips)]. Money columns that are zero for everyone are left out."""
    sums = [(cells, _sums(slips)) for cells, slips in groups]
    shown = [(key, label) for key, label in amounts if key in ('earnings', 'deductions', 'net') or any(s.get(key) for _, s in sums)]
    return {'title': title, 'columns': [(label, kind) for label, kind in text] + [(label, 'money') for _, label in shown],
            'rows': [[*cells, *(s.get(key, ZERO) for key, _ in shown)] for cells, s in sums]}


AMOUNTS = [*((k, label) for k, label, _ in PLUS), ('earnings', 'Total earnings'), *((k, label) for k, label, _ in MINUS),
           ('deductions', 'Total deductions'), ('net', 'Net pay'), ('paid', 'Paid'), ('left', 'Left to pay')]


def build(request):
    from .models import EmployeeSalary, PayrollMonth, Payslip
    today, query = timezone.localdate(), request.GET
    view = query.get('view') if query.get('view') in ('payment', 'year') else 'sheet'
    slips = with_paid(Payslip.objects.select_related('payroll', 'employee').defer('employee__photo_data')).prefetch_related('lines').order_by('employee__full_name', 'pk')
    newest = PayrollMonth.objects.values_list('month', flat=True).first() or (today.replace(day=1) - ONE_DAY).replace(day=1)
    month = _month(query['month'], today) if query.get('month') else newest
    year = _number(query.get('year')) or newest.year
    year = year if 2000 <= year <= 2100 else newest.year
    method, by = query.get('method', ''), 'month' if query.get('by') == 'month' else 'person'
    method = method if method in dict(EmployeeSalary.METHODS) else ''
    draft = False
    if view == 'year':
        slips, groups = list(slips.filter(payroll__status='approved', payroll__month__year=year)), {}
        for slip in slips:
            groups.setdefault(slip.payroll.month if by == 'month' else slip.employee_id, []).append(slip)
        if by == 'month':
            text, lines = [('Month', 'text'), ('Staff', 'count')], [([f'{key:%B}', len(groups[key])], groups[key]) for key in sorted(groups)]
        else:
            text = [('ID', 'text'), ('Name', 'text'), ('Department', 'text'), ('Months', 'count')]
            lines = [([g[0].employee.employee_code, g[0].employee.full_name, g[0].department, len(g)], g) for g in groups.values()]
        report = _table(f'Yearly salary report, {year}', text, lines, [*AMOUNTS, ('hospital_fund', 'Hospital to fund')])
    elif view == 'payment':
        slips = [s for s in slips.filter(payroll__status='approved', payroll__month=month) if s.net > s.paid and method in ('', s.payment_method)]
        label = dict(EmployeeSalary.METHODS).get(method, 'All payments')
        report = {'title': f'Payment list, {month:%B %Y}, {label}',
                  'columns': [('ID', 'text'), ('Name', 'text'), ('Paid by', 'text'), ('Bank and branch', 'text'), ('Account or mobile', 'text'), ('Amount', 'money')],
                  'rows': [[s.employee.employee_code, s.employee.full_name, s.get_payment_method_display(), s.bank_name, s.account_no, s.net - s.paid] for s in slips]}
    else:
        slips = list(slips.filter(payroll__month=month))
        draft = bool(slips) and slips[0].payroll.status == 'draft'
        report = _table(f'Salary sheet, {month:%B %Y}' + (' (not approved)' if draft else ''),
                        [('ID', 'text'), ('Name', 'text'), ('Designation', 'text'), ('Overtime hours', 'text')],
                        [([s.employee.employee_code, s.employee.full_name, s.designation, hours(s.attendance['overtime']) if s.attendance.get('overtime') else ''], [s])
                         for s in slips], AMOUNTS)
    totals = [sum((row[n] for row in report['rows']), ZERO) if kind == 'money' else '' for n, (_, kind) in enumerate(report['columns'])]
    totals[0] = 'Total'
    link = {'view': view, **({'year': year, 'by': by} if view == 'year' else {'month': month.strftime('%Y-%m')}), **({'method': method} if view == 'payment' and method else {})}
    return {**report, 'totals': totals, 'view': view, 'month': month, 'year': year, 'method': method, 'by': by, 'draft': draft, 'link': link}


# --- Excel ----------------------------------------------------------------------------------

def workbook(report):
    """A small .xlsx file. Text cells stay text, so account and mobile numbers keep their zeros and nothing runs as a formula."""
    def cell(value, style=0):
        if isinstance(value, (int, Decimal)):
            return f'<c s="{style or (2 if isinstance(value, Decimal) else 0)}"><v>{value}</v></c>'
        text = escape(re.sub(r'[\x00-\x08\x0b\x0c\x0e-\x1f]', '', str(value)))
        return f'<c t="inlineStr" s="{style}"><is><t xml:space="preserve">{text}</t></is></c>'

    def row(values, bold=False):
        return '<row>' + ''.join(cell(v, (3 if isinstance(v, Decimal) else 1) if bold else 0) for v in values) + '</row>'

    main = 'http://schemas.openxmlformats.org/spreadsheetml/2006/main'
    rel = 'http://schemas.openxmlformats.org/officeDocument/2006/relationships'
    package = 'http://schemas.openxmlformats.org/package/2006'
    widths = ''.join(f'<col min="{n}" max="{n}" width="{24 if label in ("Name", "Bank and branch", "Designation", "Account or mobile") else 16}" customWidth="1"/>'
                     for n, (label, _) in enumerate(report['columns'], 1))
    rows = [row(['AL-JUMIRA HOSPITAL'], True), row([report['title']], True), row([]), row([label for label, _ in report['columns']], True),
            *(row(values) for values in report['rows']), row(report['totals'], True)]
    head = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
    files = {
        '[Content_Types].xml': f'<Types xmlns="{package}/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
                               '<Default Extension="xml" ContentType="application/xml"/>'
                               '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
                               '<Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
                               '<Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/></Types>',
        '_rels/.rels': f'<Relationships xmlns="{package}/relationships"><Relationship Id="rId1" Type="{rel}/officeDocument" Target="xl/workbook.xml"/></Relationships>',
        'xl/workbook.xml': f'<workbook xmlns="{main}" xmlns:r="{rel}"><sheets><sheet name="Report" sheetId="1" r:id="rId1"/></sheets></workbook>',
        'xl/_rels/workbook.xml.rels': f'<Relationships xmlns="{package}/relationships"><Relationship Id="rId1" Type="{rel}/worksheet" Target="worksheets/sheet1.xml"/>'
                                      f'<Relationship Id="rId2" Type="{rel}/styles" Target="styles.xml"/></Relationships>',
        # Styles: 0 plain, 1 bold, 2 money, 3 bold money (4 is the built-in #,##0.00 format).
        'xl/styles.xml': f'<styleSheet xmlns="{main}"><fonts count="2"><font><sz val="11"/><name val="Calibri"/></font><font><b/><sz val="11"/><name val="Calibri"/></font></fonts>'
                         '<fills count="2"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill></fills><borders count="1"><border/></borders>'
                         '<cellStyleXfs count="1"><xf/></cellStyleXfs><cellXfs count="4"><xf/><xf fontId="1" applyFont="1"/><xf numFmtId="4" applyNumberFormat="1"/>'
                         '<xf numFmtId="4" fontId="1" applyNumberFormat="1" applyFont="1"/></cellXfs></styleSheet>',
        'xl/worksheets/sheet1.xml': f'<worksheet xmlns="{main}"><cols>{widths}</cols><sheetData>{"".join(rows)}</sheetData></worksheet>',
    }
    output = BytesIO()
    with ZipFile(output, 'w', ZIP_DEFLATED) as archive:
        for name, text in files.items():
            archive.writestr(name, head + text)
    return output.getvalue()


# --- Pages ----------------------------------------------------------------------------------

def hr_pay_reports():
    from .models import EmployeeSalary
    if (guest := _guest()):
        return guest
    request = get_current_request()
    report = build(request)
    if request.GET.get('export') == 'xlsx':
        response = HttpResponse(workbook(report), content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
        name = re.sub('[^a-z0-9]+', '-', report['title'].lower()).strip('-')
        response['Content-Disposition'] = f'attachment; filename="{name}.xlsx"'
        add_never_cache_headers(response)
        return response
    this = timezone.localdate().replace(day=1)
    return _render('hr_pay_reports.html', page=Paginator(report['rows'], ROWS).get_page(request.GET.get('page')), report=report, methods=EmployeeSalary.METHODS,
                   before=(report['month'] - ONE_DAY).replace(day=1), after=next_month(report['month']) if report['month'] < this else None, this=this)


def hr_pay_report_print():
    if (guest := _guest()):
        return guest
    request = get_current_request()
    report = build(request)
    if not report['rows']:
        raise Http404
    return render_template('hr_report_print.html', report=report, printed_by=_actor(), today=timezone.localdate(), auto_print=request.GET.get('auto_print') == '1')


def hr_salary_certificate(employee_id):
    from .legacy_views import amount_to_words
    from .models import EmployeeSalary
    if (guest := _guest()):
        return guest
    request, today = get_current_request(), timezone.localdate()
    person = employees().filter(pk=employee_id).first()
    salary = salaries_on(today, [employee_id]).get(employee_id)
    # It says the person works here now, so it is not made for someone who left.
    if person is None or salary is None or person.status not in ('active', 'leave'):
        raise Http404
    lines = [(LABELS[name], getattr(salary, name)) for name in EmployeeSalary.EARNINGS if getattr(salary, name)]
    return render_template('hr_salary_certificate.html', person=person, salary=salary, lines=lines, words=amount_to_words(float(salary.gross)).title(),
                           purpose=request.GET.get('purpose', '').strip()[:150], today=today, auto_print=request.GET.get('auto_print') == '1')
