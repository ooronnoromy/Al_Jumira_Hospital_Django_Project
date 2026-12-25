"""HR & Payroll stage 4: the final settlement of someone who leaves.

It is that person's payslip in the month of the last day (or the next month still open), with the choices kept in
Payslip.attendance['settlement']. hr_pay.work_out() turns them into lines, so a settlement is approved, paid,
printed, locked and reversed like any other salary. Approval marks the employee as resigned.
"""
from datetime import date
from decimal import Decimal

from django import forms
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from .compat import get_current_request, redirect, url_for
from .hr_attendance import _day, _lock, _number, balances
from .hr_pay import ZERO, _loan_balances, fund_balance, get_rules, loan_rows, month_end, next_month, plain, refresh, taka, with_paid
from .hr_payroll import PAGE_SIZE, WORKING, _actor, _guest, _log, _render, employees, salaries_on


class SettlementForm(forms.Form):
    leave_days = forms.DecimalField(required=False, min_value=0, max_value=366, max_digits=4, decimal_places=1)
    leave_rate = forms.DecimalField(min_value=0, max_digits=12, decimal_places=2)
    gratuity = forms.DecimalField(required=False, min_value=0, max_digits=14, decimal_places=2)
    fund_staff = forms.BooleanField(required=False)
    fund_hospital = forms.BooleanField(required=False)
    reason = forms.CharField(required=False, max_length=200)

    def clean(self):
        for name in ('leave_days', 'gratuity'):
            if name in self.cleaned_data:
                self.cleaned_data[name] = self.cleaned_data[name] or ZERO


def full_years(first, last):
    return last.year - first.year - ((last.month, last.day) < (first.month, first.day))


def _open_month(last_day, today):
    """The first payroll from the last day on that is not approved, or None when that is a future month."""
    from .models import PayrollMonth
    month = last_day.replace(day=1)
    closed = set(PayrollMonth.objects.filter(status='approved', month__gte=month).values_list('month', flat=True))
    while month in closed:
        month = next_month(month)
    return month if month <= today else None


def _draft(employee_id):
    from .models import Payslip
    return Payslip.objects.filter(employee_id=employee_id, payroll__status='draft', attendance__has_key='settlement').select_related('payroll').first()


def _undo(slip):
    """Make a draft settlement an ordinary payslip again (it goes away when the person does not work here)."""
    settle = slip.attendance.pop('settlement')
    slip.save(update_fields=['attendance'])
    employees().filter(pk=slip.employee_id).update(status=settle['old_status'], updated_at=timezone.now())


def _refresh_drafts():
    """A settlement also decides who is on the later drafts, so all of them are worked out again."""
    from .models import PayrollMonth
    for payroll in PayrollMonth.objects.filter(status='draft').order_by('month'):
        refresh(payroll)


def _lock_all(person, month=None):
    """Staff first, then the payrolls, as everywhere (hr_pay): this month and every draft."""
    from .models import PayrollMonth
    ids = set(employees().filter(status__in=WORKING).values_list('pk', flat=True)) | {person.pk}
    chosen = PayrollMonth.objects.filter(Q(month=month) | Q(status='draft')) if month else PayrollMonth.objects.filter(status='draft')
    ids |= set(chosen.values_list('payslips__employee', flat=True)) - {None}
    _lock(ids)
    list(chosen.select_for_update().order_by('month'))


@transaction.atomic
def hr_settlements():
    from .models import LeaveType, PayrollMonth, Payslip
    if (guest := _guest()):
        return guest
    request, today = get_current_request(), timezone.localdate()
    source = request.POST if request.method == 'POST' else request.GET
    person = employees().filter(pk=_number(source.get('employee')) or 0).first()
    last_day = _day(source.get('last_day'), today)

    def back(**query):
        chosen = {'employee': person.pk, 'last_day': last_day.isoformat()} if person and 'problem' in query else {}
        return redirect(url_for('hr_settlements', **chosen, **query))

    code, form, chosen = 200, None, {}
    if person:
        salary, waiting = salaries_on(last_day, [person.pk]).get(person.pk), _draft(person.pk)
        month = _open_month(last_day, today)
        problem = ('Set a salary for this person first.' if salary is None else
                   f'The last day is before the joining date, {person.joining_date:%d %b %Y}.' if last_day < person.joining_date else
                   'Choose a last day up to the end of this month.' if last_day > month_end(today) else
                   'The payroll of this month is already approved. Settle this next month, or reopen the payroll.' if month is None else '')
        if request.method == 'POST' and request.POST.get('action') == 'undo':
            if waiting is None:
                return back(problem='There is no settlement waiting for this person.')
            _lock_all(person)
            waiting = _draft(person.pk)
            if waiting is None:
                return back(problem='This settlement was just approved or removed by someone.')
            _undo(waiting)
            _refresh_drafts()
            _log(f'Final settlement removed for {person.employee_code}')
            return redirect(url_for('hr_settlements', saved=f'Settlement removed. {person.full_name} is as before.'))
        if request.method == 'POST' and problem:
            return back(problem=problem)
        if not problem:
            rules = get_rules()
            years = full_years(person.joining_date, last_day)
            gratuity = taka(salary.basic / 30 * rules['gratuity_days'] * years) if years >= rules['gratuity_years'] else ZERO
            settle = waiting.attendance['settlement'] if waiting else None
            start = settle or {'leave_days': 0, 'leave_rate': taka(salary.gross / rules['absent_divisor']), 'gratuity': gratuity, 'fund_staff': True, 'fund_hospital': True}
            form = SettlementForm(request.POST if request.method == 'POST' else None, initial=start)
            if request.method == 'POST' and form.is_valid():
                _lock_all(person, month)
                payroll, _ = PayrollMonth.objects.get_or_create(month=month, defaults={'prepared_by': _actor()})
                waiting = _draft(person.pk)
                if payroll.status != 'draft':
                    return back(problem='This payroll was just approved by someone. Try again.')
                old_status = waiting.attendance['settlement']['old_status'] if waiting else employees().get(pk=person.pk).status
                if waiting and waiting.payroll_id != payroll.pk:
                    _undo(waiting)
                values = {name: value if isinstance(value, (bool, str)) else str(value) for name, value in form.cleaned_data.items()}
                slip = Payslip.objects.filter(payroll=payroll, employee=person).first() or Payslip(payroll=payroll, employee=person)
                slip.attendance = {'settlement': {**values, 'last_day': last_day.isoformat(), 'old_status': old_status, 'by': _actor()}}
                slip.save()
                _refresh_drafts()
                _log(f'Final settlement prepared for {person.employee_code}, last day {last_day}')
                return redirect(url_for('hr_payslip', payslip_id=slip.pk, saved=f'Settlement saved on the {month:%B %Y} payroll. It is paid after that payroll is approved.'))
            code = 400 if request.method == 'POST' else 200
            left = balances([person.pk], last_day.year)[person.pk]
            staff, hospital = fund_balance(person.pk)
            passed = Payslip.objects.filter(employee=person, payroll__status='approved', payroll__month__gte=last_day.replace(day=1), payroll__month__lt=month).select_related('payroll').first()
            chosen = {'salary': salary, 'years': years, 'month': month, 'waiting': waiting, 'suggested': gratuity, 'fund': (staff, hospital), 'rules': rules,
                      'leave': [(kind.name, max(left[kind.pk][2], Decimal(0))) for kind in LeaveType.objects.filter(is_paid=True, is_active=True)], 'passed': passed,
                      'loans': sum((row.amount - row.taken for row in loan_rows(employee=person, cancelled_at__isnull=True)), ZERO)}
        chosen['blocked'] = problem
    rows = with_paid(Payslip.objects.filter(attendance__has_key='settlement').select_related('payroll', 'employee').defer('employee__photo_data')).order_by('-payroll__month', '-pk')
    page = Paginator(rows, PAGE_SIZE).get_page(request.GET.get('page'))
    done = Payslip.objects.filter(attendance__has_key='settlement').values('employee')
    people = [*employees().filter(status__in=WORKING), *employees().exclude(status__in=WORKING).exclude(pk__in=done)]
    return _render('hr_settlements.html', code, page=page, people=people, person=person, last_day=last_day, form=form, today=today, latest=month_end(today),
                   plain=plain, day_of=date.fromisoformat, owed={slip.pk: sum((rest for _, rest in _loan_balances(slip)), ZERO) for slip in page}, **chosen)
