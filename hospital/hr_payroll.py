"""HR & Payroll (Administration > HR & Payroll).

Stage 1: dashboard, salary history and staff documents. Two grants: hr_management (documents) and
payroll (salaries); the dashboard shows salary figures only with the payroll grant. Employee
profiles stay administrator-only (employees.py).

* A salary is a dated row. The one in force on a day is the latest effective_from up to that day.
* Activity Logs name the employee code, never an amount: the logs page has its own grant.
"""
from datetime import date, timedelta
from io import BytesIO

from django import forms
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Q
from django.http import Http404, HttpResponse
from django.utils import timezone
from django.utils.cache import add_never_cache_headers
from PIL import Image, ImageOps, UnidentifiedImageError

from .compat import get_current_request, redirect, render_template, url_for

WORKING = ('active', 'leave')  # statuses that are paid
EXPIRY_DAYS = 30
PAGE_SIZE = 25
MAX_FILE = 5 * 1024 * 1024
FILE_TYPES = {'pdf': 'application/pdf', 'jpg': 'image/jpeg'}


def _guest():
    from .legacy_views import isadmin, isuser
    return None if isadmin() or isuser() else redirect(url_for('login'))


def _render(template, status=200, /, **context):
    from .legacy_views import can_access_page, isadmin
    request = get_current_request()
    response = render_template(template, is_admin=isadmin(), can_hr=can_access_page('hr_management'),
                               can_payroll=can_access_page('payroll'), saved=request.GET.get('saved', '')[:200],
                               problem=request.GET.get('problem', '')[:200], **context)
    response.status_code = status
    add_never_cache_headers(response)
    return response


def _actor():
    from .legacy_views import get_current_actor
    return get_current_actor()[2]


def _log(text):
    from .legacy_views import add_system_log
    add_system_log(text)


def employees():
    from .models import Employee
    return Employee.objects.defer('photo_data')


def search_filter(query):
    match = Q(full_name__icontains=query) | Q(designation__icontains=query) | Q(phone__icontains=query)
    code = query.upper().removeprefix('EMP-')
    if code.isdecimal() and len(code) < 10:
        match |= Q(pk=int(code))
    return match


# --- Salaries -------------------------------------------------------------------------------

def salaries_on(day, employee_ids=None):
    """{employee id: the salary in force on that day}."""
    from .models import EmployeeSalary
    rows = EmployeeSalary.objects.filter(cancelled_at__isnull=True, effective_from__lte=day)
    if employee_ids is not None:
        rows = rows.filter(employee_id__in=employee_ids)
    return {row.employee_id: row for row in rows.order_by('effective_from', 'pk')}


def locked_months(ids, first, last):
    """{(employee, first day of the month)} already on an approved payroll (hr_pay.py) between these days."""
    from .models import Payslip
    return set(Payslip.objects.filter(employee_id__in=ids, payroll__status='approved', payroll__month__range=(first.replace(day=1), last))
               .values_list('employee_id', 'payroll__month'))


class SalaryForm(forms.ModelForm):
    class Meta:
        from .models import EmployeeSalary as model
        fields = ['effective_from', 'reason', *model.EARNINGS, *model.DEDUCTIONS, 'overtime_rate', 'provident_fund',
                  'payment_method', 'bank_name', 'account_no', 'note']

    def __init__(self, *args, employee, **kwargs):
        super().__init__(*args, **kwargs)
        self.employee = employee
        for name in (*self._meta.model.EARNINGS, *self._meta.model.DEDUCTIONS, 'overtime_rate'):
            self.fields[name].min_value = 0
            if name != 'basic':
                self.fields[name].required = False

    def clean(self):
        data = super().clean()
        model = self._meta.model
        for name in (*model.EARNINGS, *model.DEDUCTIONS, 'overtime_rate'):
            if name in data:
                data[name] = data[name] or 0
                if data[name] < 0:
                    self.add_error(name, 'Use zero or more.')
        if data.get('basic') == 0:
            self.add_error('basic', 'Enter the basic salary.')
        start = data.get('effective_from')
        if start and start < self.employee.joining_date:
            self.add_error('effective_from', f'This is before the joining date, {self.employee.joining_date:%d %b %Y}.')
        elif start and (locked := locked_months([self.employee.pk], start, date.max)):
            self.add_error('effective_from', f'The payroll of {max(month for _, month in locked):%B %Y} is approved. Start from the month after it.')
        elif start and model.objects.filter(employee=self.employee, effective_from=start, cancelled_at__isnull=True).exists():
            self.add_error('effective_from', 'A salary already starts on this date. Cancel it first if it is wrong.')
        if not self.errors and sum(data[n] for n in model.DEDUCTIONS) > sum(data[n] for n in model.EARNINGS):
            self.add_error('other_deduction', 'Deductions are more than the salary.')
        check_account(self, data)
        return data


def check_account(form, data):
    if data.get('payment_method') not in (None, 'cash') and not data.get('account_no'):
        form.add_error('account_no', 'Enter the account or mobile number.')


class PaymentForm(forms.ModelForm):
    class Meta:
        from .models import EmployeeSalary as model
        fields = ['payment_method', 'bank_name', 'account_no']

    def clean(self):
        data = super().clean()
        check_account(self, data)
        return data


def hr_salaries():
    from .models import Employee
    if (guest := _guest()):
        return guest
    request, today = get_current_request(), timezone.localdate()
    query = request.GET.get('q', '').strip()[:100]
    department = request.GET.get('department', '').strip()[:120]
    show = request.GET.get('show', '')
    people = employees().filter(status__in=WORKING)
    current = salaries_on(today)
    working = set(people.values_list('pk', flat=True))
    unset = working - set(current)
    if query:
        people = people.filter(search_filter(query))
    if department:
        people = people.filter(department=department)
    if show == 'unset':
        people = people.filter(pk__in=unset)
    page = Paginator(people, PAGE_SIZE).get_page(request.GET.get('page'))
    paid = [current[pk] for pk in working if pk in current]
    return _render('hr_salaries.html', page=page, rows=[(person, current.get(person.pk)) for person in page],
                   query=query, department=department, show=show, unset=len(unset), set_count=len(paid),
                   total_gross=sum(row.gross for row in paid), total_net=sum(row.net for row in paid),
                   departments=Employee.objects.filter(status__in=WORKING).order_by('department')
                   .values_list('department', flat=True).distinct())


@transaction.atomic
def hr_salary(employee_id):
    from .models import Employee, EmployeeSalary
    if (guest := _guest()):
        return guest
    request, today = get_current_request(), timezone.localdate()
    # The lock keeps two people from saving two salaries for the same person at once.
    lookup = Employee.objects.select_for_update() if request.method == 'POST' else employees()
    employee = lookup.filter(pk=employee_id).first()
    if employee is None:
        raise Http404
    live = EmployeeSalary.objects.filter(employee=employee, cancelled_at__isnull=True)
    current = live.filter(effective_from__lte=today).first()
    latest = live.first()

    def back(**query):
        return redirect(url_for('hr_salary', employee_id=employee.pk, **query))

    action = request.POST.get('action') if request.method == 'POST' else ''
    if action == 'cancel':
        chosen, reason = request.POST.get('salary', ''), request.POST.get('reason', '').strip()[:300]
        row = live.filter(pk=int(chosen)).first() if chosen.isdecimal() and len(chosen) < 10 else None
        if row is None or not reason:
            return back(problem='Write a reason to cancel a salary.' if row else 'This salary was already cancelled.')
        if locked_months([employee.pk], row.effective_from, date.max):
            return back(problem='An approved payroll already used this salary. Set a new salary from the next month instead.')
        row.cancelled_by, row.cancelled_at, row.cancel_reason = _actor(), timezone.now(), reason
        row.save(update_fields=['cancelled_by', 'cancelled_at', 'cancel_reason'])
        _log(f'Salary cancelled for {employee.employee_code}, start date {row.effective_from}: {reason}')
        return back(saved='Salary cancelled.')
    if action == 'payment':
        target = current or latest
        form = PaymentForm(request.POST, instance=target)
        if target is None or not form.is_valid():
            return back(problem='Payment details were not saved. A bank, bKash or Nagad payment needs an account number.')
        live.filter(effective_from__gte=target.effective_from).update(**{name: form.cleaned_data[name] for name in form.fields})
        _log(f'Salary payment details changed for {employee.employee_code}')
        return back(saved='Payment details saved.')

    start = {'effective_from': today.replace(day=1) if latest else employee.joining_date, 'reason': 'increment' if latest else 'joining'}
    if latest:
        start = {**{name: getattr(latest, name) for name in SalaryForm.Meta.fields if name != 'note'}, **start}
    form, status = SalaryForm(initial=start, employee=employee), 200
    if request.method == 'POST':
        form = SalaryForm(request.POST, employee=employee)
        if form.is_valid():
            row = form.save(commit=False)
            row.employee, row.created_by = employee, _actor()
            row.save()
            _log(f'Salary set for {employee.employee_code} from {row.effective_from} ({row.get_reason_display()})')
            return back(saved='Salary saved.')
        status = 400
    history = list(EmployeeSalary.objects.filter(employee=employee))
    kept = [row for row in history if not row.cancelled_at]
    for newer, older in zip(kept, kept[1:]):
        newer.change = newer.gross - older.gross
    return _render('hr_salary.html', status, employee=employee, current=current, latest=latest, form=form, history=history, today=today,
                   methods=EmployeeSalary.METHODS)


# --- Documents ------------------------------------------------------------------------------

class DocumentForm(forms.ModelForm):
    file = forms.FileField(required=False)

    class Meta:
        from .models import EmployeeDocument as model
        fields = ['employee', 'kind', 'number', 'issued_on', 'expires_on', 'note']

    def clean_file(self):
        """Keep PDFs as they are; photos are re-saved as JPEG so nothing else can hide in them."""
        upload = self.cleaned_data.get('file')
        if not upload:
            return None
        if upload.size > MAX_FILE:
            raise forms.ValidationError('Upload a file smaller than 5 MB.')
        data = upload.read()
        if data.startswith(b'%PDF-'):
            return 'pdf', data
        try:
            with Image.open(BytesIO(data)) as original:
                if original.format not in ('JPEG', 'PNG', 'WEBP') or original.width * original.height > 30_000_000:
                    raise forms.ValidationError('Use a PDF, JPG, PNG or WebP file.')
                image = ImageOps.exif_transpose(original).convert('RGB')
                image.thumbnail((2000, 2000))
                output = BytesIO()
                image.save(output, format='JPEG', quality=85)
        except (OSError, UnidentifiedImageError, Image.DecompressionBombError):
            raise forms.ValidationError('Use a PDF, JPG, PNG or WebP file.')
        return 'jpg', output.getvalue()

    def clean(self):
        data = super().clean()
        issued, expires = data.get('issued_on'), data.get('expires_on')
        if issued and expires and expires < issued:
            self.add_error('expires_on', 'The expiry date is before the issue date.')
        return data


def expiring(day):
    """Documents of working staff that have expired or expire within EXPIRY_DAYS."""
    from .models import EmployeeDocument
    return (EmployeeDocument.objects.defer('file_data', 'employee__photo_data').select_related('employee')
            .filter(archived_at__isnull=True, employee__status__in=WORKING, expires_on__lte=day + timedelta(days=EXPIRY_DAYS))
            .order_by('expires_on', 'pk'))


@transaction.atomic
def hr_documents():
    from .models import EmployeeDocument
    if (guest := _guest()):
        return guest
    request, today = get_current_request(), timezone.localdate()
    chosen = request.GET.get('employee', '')
    person = employees().filter(pk=int(chosen)).first() if chosen.isdecimal() and len(chosen) < 10 else None
    form, status = DocumentForm(initial={'employee': person.pk if person else None}), 200
    if request.method == 'POST' and request.POST.get('action') == 'archive':
        number, reason = request.POST.get('document', ''), request.POST.get('reason', '').strip()[:300]
        row = (EmployeeDocument.objects.select_for_update().defer('file_data').filter(pk=int(number), archived_at__isnull=True).first()
               if number.isdecimal() and len(number) < 10 else None)
        if row is None or not reason:
            return redirect(url_for('hr_documents', problem='Write a reason to archive a document.' if row else 'This document was already archived.'))
        row.archived_by, row.archived_at, row.archive_reason = _actor(), timezone.now(), reason
        row.save(update_fields=['archived_by', 'archived_at', 'archive_reason'])
        _log(f'Staff document archived: {row.get_kind_display()}, {row.employee.employee_code}: {reason}')
        return redirect(url_for('hr_documents', saved='Document archived.'))
    if request.method == 'POST':
        form = DocumentForm(request.POST, request.FILES)
        if form.is_valid():
            row = form.save(commit=False)
            row.created_by = _actor()
            if form.cleaned_data['file']:
                row.file_type, row.file_data = form.cleaned_data['file']
            row.save()
            _log(f'Staff document added: {row.get_kind_display()}, {row.employee.employee_code}')
            return redirect(url_for('hr_documents', employee=row.employee_id, saved='Document saved.'))
        status = 400
    query, kind, show = request.GET.get('q', '').strip()[:100], request.GET.get('kind', ''), request.GET.get('show', '')
    rows = EmployeeDocument.objects.defer('file_data', 'employee__photo_data').select_related('employee')
    rows = rows.filter(archived_at__isnull=show != 'archived')
    if show == 'expiring':
        rows = expiring(today)
    if person:
        rows = rows.filter(employee=person)
    if query:
        ids = employees().filter(search_filter(query)).values('pk')
        rows = rows.filter(Q(employee__in=ids) | Q(number__icontains=query))
    if kind in dict(EmployeeDocument.KINDS):
        rows = rows.filter(kind=kind)
    return _render('hr_documents.html', status, page=Paginator(rows, PAGE_SIZE).get_page(request.GET.get('page')), form=form,
                   person=person, query=query, kind=kind, show=show, kinds=EmployeeDocument.KINDS, today=today,
                   soon=today + timedelta(days=EXPIRY_DAYS), expiring_count=expiring(today).count(),
                   people=list(employees().filter(status__in=WORKING)))


def hr_document_file(document_id):
    from .models import EmployeeDocument
    if (guest := _guest()):
        return guest
    row = EmployeeDocument.objects.filter(pk=document_id).exclude(file_type='').first()
    if row is None:
        raise Http404
    response = HttpResponse(bytes(row.file_data), content_type=FILE_TYPES[row.file_type])
    response['Content-Disposition'] = f'attachment; filename="{row.employee.employee_code}-{row.kind}-{row.pk}.{row.file_type}"'
    response['X-Content-Type-Options'] = 'nosniff'
    add_never_cache_headers(response)
    return response


# --- Dashboard ------------------------------------------------------------------------------

def month_ends(day, count=12):
    """The last day of this month and of the months before it, oldest first."""
    found, first = [], day.replace(day=1)
    for _ in range(count):
        found.append((first + timedelta(days=32)).replace(day=1) - timedelta(days=1))
        first = (first - timedelta(days=1)).replace(day=1)
    return found[::-1]


def salary_overview(people, today):
    """Agreed gross salary of today's staff: by department now, and at each month end of the past year."""
    from .models import EmployeeSalary
    joined = {person.pk: person.joining_date for person in people}
    history = {}
    for row in EmployeeSalary.objects.filter(cancelled_at__isnull=True, employee_id__in=joined).order_by('effective_from', 'pk'):
        history.setdefault(row.employee_id, []).append(row)

    def on(pk, day):
        return next((row for row in reversed(history.get(pk, [])) if row.effective_from <= day), None)

    months = []
    for end in month_ends(today):
        day = min(end, today)
        months.append({'label': f'{end:%b}', 'title': f'{end:%B %Y}',
                       'total': sum(row.gross for pk in joined if joined[pk] <= day and (row := on(pk, day)))})
    departments, net, unset = {}, 0, 0
    for person in people:
        row = on(person.pk, today)
        if row is None:
            unset += 1
            continue
        net += row.net
        departments[person.department] = departments.get(person.department, 0) + row.gross
    top_month, top = max((m['total'] for m in months), default=0), max(departments.values(), default=0)
    for month in months:
        month['pct'] = round(float(month['total'] / top_month * 100), 1) if top_month else 0
    return {'months': months, 'gross': sum(departments.values()), 'net': net, 'unset': unset,
            'departments': [{'name': name, 'total': total, 'pct': round(float(total / top * 100), 1)}
                            for name, total in sorted(departments.items(), key=lambda item: -item[1])]}


def hr_dashboard():
    from .hr_attendance import attendance_overview
    from .hr_pay import payroll_todo
    from .legacy_views import can_access_page
    if (guest := _guest()):
        return guest
    today = timezone.localdate()
    people = list(employees().filter(status__in=WORKING))
    teams = {}
    for person in people:
        teams[person.department] = teams.get(person.department, 0) + 1
    documents = expiring(today) if can_access_page('hr_management') else None
    attendance = attendance_overview(people, today)
    return _render('hr_dashboard.html', today=today, staff=len(people), attendance=attendance,
                   joined=sorted((p for p in people if p.joining_date <= today and p.joining_date > today - timedelta(days=30)),
                                 key=lambda p: p.joining_date, reverse=True),
                   teams=[{'name': name, 'total': total, 'pct': round(total * 100 / max(teams.values()), 1)}
                          for name, total in sorted(teams.items(), key=lambda item: -item[1])],
                   documents=documents[:6] if documents is not None else [], document_count=documents.count() if documents is not None else 0,
                   salary=salary_overview(people, today) if can_access_page('payroll') else None,
                   payroll=payroll_todo(today) if can_access_page('payroll') else None)
