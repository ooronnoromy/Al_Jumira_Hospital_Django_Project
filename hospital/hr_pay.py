"""HR & Payroll stage 3: payroll, payslips, salary payments, loans and the provident fund.

* refresh() works out a draft from the salary history, DayBook, leave, loans and the rules. Approving runs
  it once more and stops when something changed, so an administrator only approves figures they have seen.
* An approved month is fixed. Its days are locked for attendance, roster, leave and salary changes
  (hr_payroll.locked_months). It can be reopened, with a reason, only while nothing in it is paid.
* Money handed over (salary or loan) makes a Daily Expense at once. Undoing it adds a minus entry today:
  neither row is deleted, and locked_expenses() keeps Daily Expenses from changing them.
* A final settlement (hr_settlement.py) is the leaver's payslip with attendance['settlement'] filled in.
* Lock order everywhere: employees, then the payroll month, then its payslips.
* Calculated amounts are rounded to whole Taka. Activity Logs never name an amount.
"""
import json
from calendar import monthrange
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from django import forms
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Count, F, Q, Sum
from django.db.models.functions import Coalesce
from django.http import Http404
from django.utils import timezone

from .compat import get_current_request, redirect, render_template, session, url_for
from .hr_attendance import ONE_DAY, DayBook, _day, _lock, _month, _number, hours, span
from .hr_payroll import (PAGE_SIZE, WORKING, _actor, _guest, _log, _render, employees, locked_months, salaries_on,
                         search_filter)

ZERO, HALF = Decimal(0), Decimal('0.5')
SETTING_KEY = 'hospital_payroll_rules'
BIG_CHANGE = 20  # percent against last month that is marked on the payroll
EXPENSE_METHODS = {'cash': 'Cash', 'bank': 'Bank', 'bkash': 'Bkash', 'nagad': 'Nagad'}
LABELS = {'basic': 'Basic salary', 'house_rent': 'House rent', 'medical': 'Medical', 'transport': 'Transport',
          'other_allowance': 'Other allowance', 'tax': 'Income tax', 'other_deduction': 'Other deduction'}


def taka(value):
    return Decimal(value).quantize(Decimal(1), ROUND_HALF_UP)


def month_end(first):
    return first.replace(day=monthrange(first.year, first.month)[1])


def next_month(first):
    return month_end(first) + ONE_DAY


def plain(value):
    return f'{Decimal(value).normalize():f}'


def _amount(text):
    """A positive amount with at most two decimals, or None."""
    try:
        return forms.DecimalField(min_value=Decimal('0.01'), max_digits=12, decimal_places=2).clean(text)
    except forms.ValidationError:
        return None


# --- Rules ----------------------------------------------------------------------------------

class RulesForm(forms.Form):
    absent_divisor = forms.IntegerField(min_value=20, max_value=31)
    overtime_rate = forms.DecimalField(min_value=0, max_digits=8, decimal_places=2)
    fund_staff = forms.DecimalField(min_value=0, max_value=50, max_digits=5, decimal_places=2)
    fund_hospital = forms.DecimalField(min_value=0, max_value=50, max_digits=5, decimal_places=2)
    gratuity_days = forms.IntegerField(min_value=0, max_value=90)
    gratuity_years = forms.IntegerField(min_value=0, max_value=20)


RULES = {'absent_divisor': 30, 'overtime_rate': '0', 'fund_staff': '0', 'fund_hospital': '0', 'gratuity_days': 0, 'gratuity_years': 1}


def get_rules():
    from care.models import ClinicSetting
    saved = ClinicSetting.objects.filter(pk=SETTING_KEY).values_list('value', flat=True).first()
    try:
        form = RulesForm({**RULES, **(json.loads(saved) if saved else {})})
    except (TypeError, ValueError):
        form = RulesForm(RULES)
    if not form.is_valid():
        form = RulesForm(RULES)
        form.full_clean()
    return form.cleaned_data


def _save_rules(request, back):
    from care.models import ClinicSetting
    form = RulesForm({name: request.POST.get(name, '') or '0' for name in RULES})
    if not form.is_valid():
        name, errors = next(iter(form.errors.items()))
        return back(problem=f'The rules were not saved. {errors[0]}')
    old, new = get_rules(), form.cleaned_data
    ClinicSetting.objects.update_or_create(pk=SETTING_KEY, defaults={'value': json.dumps({k: str(v) for k, v in new.items()})})
    changed = [f'{k} {plain(old[k])} -> {plain(new[k])}' for k in RULES if old[k] != new[k] and k != 'overtime_rate']
    if old['overtime_rate'] != new['overtime_rate']:
        changed.append('overtime rate')
    if changed:
        _log('Payroll rules changed: ' + ', '.join(changed))
    return back(saved='Rules saved. Recalculate a draft payroll to use them.')


# --- Money ----------------------------------------------------------------------------------

def _expense(day, amount, method, description):
    """Daily Expenses is open to staff without the payroll grant, so it names employee codes only."""
    from .legacy_views import current_timestamp_text
    from .models import DailyExpense
    return DailyExpense.objects.create(
        expense_date=day.isoformat(), category='Salary', description=description, vendor='Staff', amount=float(amount),
        payment_method=EXPENSE_METHODS[method], note='Made by HR & Payroll', created_by=str(session.get('user_id')),
        created_at=current_timestamp_text())


def locked_expenses(ids):
    """Which of these Daily Expenses were made here and may only be reversed here."""
    from .models import SalaryPayment, StaffLoan
    found = set()
    for model in (SalaryPayment, StaffLoan):
        for name in ('expense_id', 'reversal_id'):
            found.update(model.objects.filter(**{f'{name}__in': ids}).values_list(name, flat=True))
    return found


# --- Working out a payslip ------------------------------------------------------------------

def loan_rows(**where):
    """Loans with what approved payslips have taken back so far."""
    from .models import StaffLoan
    return StaffLoan.objects.filter(**where).annotate(
        taken=Coalesce(Sum('lines__amount', filter=Q(lines__payslip__payroll__status='approved')), ZERO))


def unpaid_leave(ids, first, last):
    """{(employee, day): part of the day not paid}. The balance pays the first days of a leave, so the last ones are unpaid."""
    from .models import LeaveRequest
    rows = list(LeaveRequest.objects.filter(employee_id__in=ids, status='approved', unpaid_days__gt=0, starts_on__lte=last, ends_on__gte=first))
    if not rows:
        return {}
    book, found = DayBook({r.employee_id for r in rows}, min(r.starts_on for r in rows), max(r.ends_on for r in rows)), {}
    for row in rows:
        paid, seen = row.days - row.unpaid_days, ZERO
        for day in span(row.starts_on, row.ends_on):
            if book.free(row.employee_id, day):
                continue
            size = HALF if row.half_day else Decimal(1)
            part = min(max(seen + size - paid, ZERO), size)
            seen += size
            if part and first <= day <= last:
                found[row.employee_id, day] = part
    return found


def fund_balance(employee_id):
    from .models import ProvidentFundEntry
    found = ProvidentFundEntry.objects.filter(employee_id=employee_id, cancelled_at__isnull=True).aggregate(
        staff=Coalesce(Sum('staff_amount'), ZERO), hospital=Coalesce(Sum('hospital_amount'), ZERO))
    return found['staff'], found['hospital']


def work_out(payroll, people, no_bonus, typed, leaving):
    """{employee id: (values for the payslip, its calculated lines)}. People without a salary in this month are left out.
    leaving is {employee id: settlement}; those are paid up to their last day and settle everything still open."""
    from .models import EmployeeSalary
    rules, first, last = get_rules(), payroll.month, month_end(payroll.month)
    days, ids = span(first, last), [person.pk for person in people]
    history, loans, found = {}, {}, {}
    for row in EmployeeSalary.objects.filter(employee_id__in=ids, cancelled_at__isnull=True, effective_from__lte=last).order_by('effective_from', 'pk'):
        history.setdefault(row.employee_id, []).append(row)
    for row in loan_rows(employee_id__in=ids, cancelled_at__isnull=True).order_by('given_on', 'pk'):
        due = row.employee_id in leaving or (row.first_month <= first and first.strftime('%Y-%m') not in row.skipped_months)
        if due and row.taken < row.amount:
            loans.setdefault(row.employee_id, []).append(row)
    book, unpaid = DayBook(ids, first, last), unpaid_leave(ids, first, last)

    for person in people:
        settle = leaving.get(person.pk)
        stop = date.fromisoformat(settle['last_day']) if settle else last
        used, count = {}, dict.fromkeys(('present', 'half_day', 'absent', 'leave', 'off', 'holiday', 'late', 'overtime', 'unmarked'), 0)
        absent, leave_cut, absent_days, leave_days, overtime = ZERO, ZERO, ZERO, ZERO, ZERO
        for day in days:
            salary = next((row for row in reversed(history.get(person.pk, [])) if row.effective_from <= day), None)
            if day < person.joining_date or day > stop or salary is None:
                continue
            used[salary] = used.get(salary, 0) + 1
            code, row, leave = book.status(person.pk, day)[0], book.rows.get((person.pk, day)), book.leave.get((person.pk, day))
            count[code or 'unmarked'] += 1
            daily, half_leave = salary.gross / rules['absent_divisor'], bool(leave and leave.half_day)
            missed = {'absent': Decimal(1), 'half_day': HALF}.get(code, ZERO)
            if missed and half_leave:
                missed -= HALF  # the other half is the approved leave
            absent_days, absent = absent_days + missed, absent + missed * daily
            if code == 'leave' or (half_leave and code not in ('off', 'holiday')):
                part = unpaid.get((person.pk, day), ZERO)
                leave_days, leave_cut = leave_days + part, leave_cut + part * daily
            if row and code == 'present':
                count['late'] += bool(row.late_minutes)
                count['overtime'] += row.overtime_minutes
                overtime += Decimal(row.overtime_minutes) / 60 * (salary.overtime_rate or rules['overtime_rate'])
        if not used and not (settle and history.get(person.pk)):
            continue

        # Someone who left before this month (that payroll was already approved) only gets the settlement lines.
        lines, now = [], list(used)[-1] if used else history[person.pk][-1]

        def add(kind, label, amount, deduct=False, loan=None):
            if amount > 0:
                lines.append((kind, label, Decimal(amount).quantize(Decimal('0.01')), deduct, loan))

        worked = sum(used.values())
        share = '' if worked == len(days) else f' ({worked} of {len(days)} days)'
        for name in EmployeeSalary.EARNINGS:
            if len(used) == 1 and not share:
                add(name, LABELS[name], getattr(now, name))
            else:
                add(name, LABELS[name] + share, taka(sum(getattr(row, name) * n for row, n in used.items()) / len(days)))
        gross = sum(line[2] for line in lines)
        basic = sum(line[2] for line in lines if line[0] == 'basic')
        if count['overtime']:
            add('overtime', f'Overtime, {hours(count["overtime"])}', taka(overtime))
        if used and payroll.bonus_percent and person.pk not in no_bonus:
            add('bonus', payroll.bonus_name or 'Bonus', taka(now.basic * payroll.bonus_percent / 100))
        absent = min(taka(absent), gross)
        add('absent', f'Absent, {plain(absent_days)} day{"" if absent_days == 1 else "s"}', absent, True)
        add('unpaid_leave', f'Unpaid leave, {plain(leave_days)} day{"" if leave_days == 1 else "s"}', min(taka(leave_cut), gross - absent), True)
        hospital_fund = ZERO
        if now.provident_fund:
            add('fund', f'Provident fund, {plain(rules["fund_staff"])}% of basic', taka(basic * rules['fund_staff'] / 100), True)
            hospital_fund = taka(basic * rules['fund_hospital'] / 100)
        for name in EmployeeSalary.DEDUCTIONS if used else ():
            add(name, LABELS[name], getattr(now, name), True)
        if settle:
            leave = Decimal(settle['leave_days'])
            add('leave_pay', f'Unused leave, {plain(leave)} day{"" if leave == 1 else "s"}', taka(leave * Decimal(settle['leave_rate'])))
            add('gratuity', 'Gratuity', Decimal(settle['gratuity']))
            staff, hospital = fund_balance(person.pk)
            if settle['fund_staff']:
                add('fund_out', 'Provident fund, staff part', staff + sum(line[2] for line in lines if line[0] == 'fund'))
            if settle['fund_hospital']:
                add('fund_out_hospital', 'Provident fund, hospital part', hospital + hospital_fund)
        # A loan never takes more than is left of the salary.
        left = sum(-line[2] if line[3] else line[2] for line in lines) + typed.get(person.pk, ZERO)
        for loan in loans.get(person.pk, []):
            part = min(loan.amount - loan.taken, max(left, ZERO), *([] if settle else [loan.instalment]))
            left -= part
            add('loan', f'{loan.get_kind_display()} of {loan.given_on:%d %b %Y}', part, True, loan.pk)
        count.update(absent_days=plain(absent_days), unpaid_days=plain(leave_days), worked=worked, month=len(days))
        if settle:
            count['settlement'] = settle
        found[person.pk] = ({'designation': person.designation, 'department': person.department, 'payment_method': now.payment_method,
                             'bank_name': now.bank_name, 'account_no': now.account_no, 'attendance': count, 'hospital_fund': hospital_fund}, lines)
    return found


def _totals(slip):
    plus = minus = ZERO
    for amount, deduct in slip.lines.values_list('amount', 'is_deduction'):
        plus, minus = (plus, minus + amount) if deduct else (plus + amount, minus)
    slip.earnings, slip.deductions, slip.net = plus, minus, plus - minus


def _who(payroll):
    """Working staff who had joined, and anyone whose payslip here is a settlement or already has a payment or fund record.
    Someone with a settlement waiting in an earlier month is not paid again."""
    from .models import Payslip
    settled = Payslip.objects.filter(attendance__has_key='settlement', payroll__status='draft', payroll__month__lt=payroll.month)
    keep = payroll.payslips.filter(Q(payments__isnull=False) | Q(fund_entries__isnull=False) | Q(attendance__has_key='settlement'))
    return (employees().filter((Q(status__in=WORKING, joining_date__lte=month_end(payroll.month)) & ~Q(pk__in=settled.values('employee'))) |
                               Q(pk__in=keep.values('employee')))
            .distinct())


def refresh(payroll):
    """Bring a draft up to date. Returns how many payslips were added, removed or changed. The employees are locked."""
    from .models import Payslip, PayslipLine
    slips = {slip.employee_id: slip for slip in payroll.payslips.prefetch_related('lines', 'payments', 'fund_entries')}
    typed = {pk: sum((-line.amount if line.is_deduction else line.amount for line in slip.lines.all() if line.by_hand), ZERO)
             for pk, slip in slips.items()}
    found = work_out(payroll, list(_who(payroll)), {pk for pk, slip in slips.items() if slip.no_bonus}, typed,
                     {pk: slip.attendance['settlement'] for pk, slip in slips.items() if slip.attendance.get('settlement')})
    changed = 0
    for pk, slip in slips.items():
        if pk in found:
            continue
        if slip.payments.all() or slip.fund_entries.all():
            found[pk] = {}, []  # keep the record of what happened, with nothing calculated
            continue
        PayslipLine.objects.filter(payslip=slip).delete()
        slip.delete()
        changed += 1
    for pk, (values, lines) in found.items():
        slip = slips.get(pk)
        if slip:
            old = [(x.kind, x.label, x.amount, x.is_deduction, x.loan_id) for x in slip.lines.all() if not x.by_hand]
            if old == lines and all(getattr(slip, name) == value for name, value in values.items()):
                continue
            slip.lines.filter(by_hand=False).delete()
        else:
            slip = Payslip(payroll=payroll, employee_id=pk)
        for name, value in values.items():
            setattr(slip, name, value)
        slip.save()
        PayslipLine.objects.bulk_create([PayslipLine(payslip=slip, kind=kind, label=label, amount=amount, is_deduction=deduct, loan_id=loan)
                                         for kind, label, amount, deduct, loan in lines])
        slip = Payslip.objects.get(pk=slip.pk)  # without the prefetched old lines
        _totals(slip)
        slip.save(update_fields=['earnings', 'deductions', 'net'])
        changed += 1
    return changed


def _take(month):
    """Lock the staff, then the payroll of this month (None when it is not prepared)."""
    from .models import PayrollMonth
    row = PayrollMonth.objects.filter(month=month).first()
    people = _who(row) if row else employees().filter(status__in=WORKING, joining_date__lte=month_end(month))
    _lock(list(people.values_list('pk', flat=True)))
    return PayrollMonth.objects.select_for_update().filter(month=month).first()


def with_paid(slips):
    return slips.annotate(paid=Coalesce(Sum('payments__amount', filter=Q(payments__reversed_at__isnull=True)), ZERO))


def unpaid_slips():
    from .models import Payslip
    return with_paid(Payslip.objects.filter(payroll__status='approved')).filter(paid__lt=F('net'))


def payroll_todo(today):
    """What the HR Dashboard says about payroll."""
    from .models import PayrollMonth
    owed = {}
    for slip in unpaid_slips().select_related('payroll'):
        count, total = owed.get(slip.payroll.month, (0, ZERO))
        owed[slip.payroll.month] = count + 1, total + slip.net - slip.paid
    last = (today.replace(day=1) - ONE_DAY).replace(day=1)
    return {'drafts': list(PayrollMonth.objects.filter(status='draft').values_list('month', flat=True)), 'owed': sorted(owed.items()),
            'missing': last if PayrollMonth.objects.exists() and not PayrollMonth.objects.filter(month=last).exists() else None}


# --- Payroll page ---------------------------------------------------------------------------

def _prepare(request, month, back):
    from .models import PayrollMonth
    percent = request.POST.get('bonus_percent')
    if percent is not None:
        try:
            percent = forms.DecimalField(min_value=0, max_value=500, max_digits=6, decimal_places=2).clean(percent or '0')
        except forms.ValidationError as error:
            return back(problem=f'The bonus was not saved. {error.messages[0]}')
    payroll = _take(month)
    if payroll is None:
        payroll, _ = PayrollMonth.objects.get_or_create(month=month)
        payroll = PayrollMonth.objects.select_for_update().get(pk=payroll.pk)
    if payroll.status != 'draft':
        return back(problem='This payroll is already approved.')
    if percent is not None:
        payroll.bonus_percent, payroll.bonus_name = percent, request.POST.get('bonus_name', '').strip()[:80] if percent else ''
    payroll.prepared_by, payroll.prepared_at = _actor(), timezone.now()
    payroll.save()
    changed = refresh(payroll)
    _log(f'Payroll prepared for {month:%B %Y}' + (f', bonus {plain(payroll.bonus_percent)}% of basic' if payroll.bonus_percent else ''))
    if not payroll.payslips.exists():
        return back(problem='Nobody has a salary for this month yet. Set salaries in Salary Setup, then recalculate.')
    return back(saved=f'{changed} payslip{"" if changed == 1 else "s"} updated.' if changed else 'Everything was already up to date.')


def _approve(request, month, back):
    from .models import ProvidentFundEntry
    payroll = _take(month)
    if payroll is None or payroll.status != 'draft':
        return back(problem='This payroll is not waiting for approval.')
    changed = refresh(payroll)
    if changed:
        return back(problem=f'Not approved yet: attendance, salaries or loans changed after it was prepared. {changed} '
                            f'payslip{" was" if changed == 1 else "s were"} updated. Check the figures and approve again.')
    slips = list(payroll.payslips.select_related('employee').defer('employee__photo_data'))
    total = sum((slip.net for slip in slips), ZERO)
    if str(total) != request.POST.get('total'):
        return back(problem='Not approved yet: the figures changed while this page was open. Check them and approve again.')
    below = [slip.employee.full_name for slip in slips if slip.net < 0]
    if below or not slips:
        return back(problem=f'Not approved: deductions are more than the pay of {", ".join(below[:5])}.' if below else 'There are no payslips to approve.')
    entries = []
    for slip in slips:
        fund = {line.kind: line.amount for line in slip.lines.all() if line.kind.startswith('fund')}
        settled = slip.attendance.get('settlement')
        if fund or slip.hospital_fund:
            entries.append(ProvidentFundEntry(
                employee_id=slip.employee_id, day=month_end(month), payslip=slip, created_by=_actor(),
                staff_amount=fund.get('fund', ZERO) - fund.get('fund_out', ZERO),
                hospital_amount=slip.hospital_fund - fund.get('fund_out_hospital', ZERO),
                note='Paid out in the final settlement' if 'fund_out' in fund or 'fund_out_hospital' in fund else ''))
        if settled:
            employees().filter(pk=slip.employee_id, status__in=WORKING).update(status='resigned', updated_at=timezone.now())
            _log(f'{slip.employee.employee_code} left on {settled["last_day"]}: final settlement approved')
    ProvidentFundEntry.objects.bulk_create(entries)
    payroll.status, payroll.approved_by, payroll.approved_at = 'approved', _actor(), timezone.now()
    payroll.save()
    _log(f'Payroll approved for {month:%B %Y}: {len(slips)} staff')
    return back(saved='Payroll approved. The amounts are fixed and can be paid.')


def _reopen(request, month, back):
    from .models import ProvidentFundEntry, SalaryPayment
    reason, payroll = request.POST.get('reason', '').strip()[:300], _take(month)
    if payroll is None or payroll.status != 'approved' or not reason:
        return back(problem='Write a reason.' if payroll and payroll.status == 'approved' else 'This payroll is not approved.')
    if SalaryPayment.objects.filter(payslip__payroll=payroll, reversed_at__isnull=True).exists():
        return back(problem='Salaries of this month are already paid. Reverse the payments first, or correct it on next month’s payslip.')
    now = timezone.now()
    ProvidentFundEntry.objects.filter(payslip__payroll=payroll, cancelled_at__isnull=True).update(
        cancelled_by=_actor(), cancelled_at=now, cancel_reason='Payroll reopened')
    payroll.status, payroll.reopened_by, payroll.reopened_at, payroll.reopen_reason = 'draft', _actor(), now, reason
    payroll.save()
    _log(f'Payroll reopened for {month:%B %Y}: {reason}')
    return back(saved='Payroll reopened. Correct it, then approve it again.')


def _paid_on(request, payroll, today):
    day = _day(request.POST.get('paid_on'), None)
    return day if day and payroll.month <= day <= today else None


def _pay_everyone(request, month, back):
    from .models import EmployeeSalary, PayrollMonth, SalaryPayment
    payroll = PayrollMonth.objects.select_for_update().filter(month=month, status='approved').first()
    if payroll is None:
        return back(problem='Approve this payroll before paying it.')
    day, method = _paid_on(request, payroll, timezone.localdate()), request.POST.get('method', '')
    if day is None:
        return back(problem='Nothing was paid: choose a payment date from the start of this month up to today.')
    slips = list(with_paid(payroll.payslips.all()).filter(paid__lt=F('net')))
    if str(sum((slip.net - slip.paid for slip in slips), ZERO)) != request.POST.get('was'):
        return back(problem='Nothing was paid: someone paid a salary while this page was open. Check what is left and try again.')
    count = 0
    for key, label in EmployeeSalary.METHODS:
        group = [slip for slip in slips if slip.payment_method == key and method in ('', key)]
        if not group:
            continue
        expense = _expense(day, sum(slip.net - slip.paid for slip in group), key, f'Salary {month:%B %Y}, {len(group)} staff')
        SalaryPayment.objects.bulk_create([SalaryPayment(payslip=slip, amount=slip.net - slip.paid, paid_on=day, payment_method=key,
                                                         expense=expense, created_by=_actor()) for slip in group])
        count += len(group)
    if not count:
        return back(problem='Nobody is left to pay this way.')
    _log(f'Salaries paid for {month:%B %Y}: {count} staff')
    return back(saved=f'{count} staff paid. The money is in Daily Expenses.')


@transaction.atomic
def hr_payroll():
    from .legacy_views import isadmin
    from .models import EmployeeSalary, PayrollMonth, Payslip
    if (guest := _guest()):
        return guest
    request, today = get_current_request(), timezone.localdate()
    this, before_this = today.replace(day=1), (today.replace(day=1) - ONE_DAY).replace(day=1)
    if request.GET.get('month'):
        month = min(_month(request.GET['month'], today), this)
    else:
        # The oldest month that still needs work, otherwise last month.
        open_months = [*PayrollMonth.objects.filter(status='draft').values_list('month', flat=True),
                       *unpaid_slips().values_list('payroll__month', flat=True)]
        month = min(open_months, default=before_this)

    def back(**query):
        return redirect(url_for('hr_payroll', month=month.strftime('%Y-%m'), **query))

    action = request.POST.get('action', '') if request.method == 'POST' else ''
    if action in ('approve', 'reopen', 'rules') and not isadmin():
        return back(problem='Only an administrator can do this.')
    actions = {'prepare': _prepare, 'approve': _approve, 'reopen': _reopen, 'pay': _pay_everyone}
    if action == 'rules':
        return _save_rules(request, back)
    if action in actions:
        return actions[action](request, month, back)

    payroll, query = PayrollMonth.objects.filter(month=month).first(), request.GET.get('q', '').strip()[:100]
    department, show = request.GET.get('department', '').strip()[:120], request.GET.get('show', '')
    slips = list(with_paid(payroll.payslips.select_related('employee').defer('employee__photo_data')).prefetch_related('lines')) if payroll else []
    before = dict(Payslip.objects.filter(payroll__month=(month - ONE_DAY).replace(day=1)).values_list('employee_id', 'net'))
    owed = {}
    for slip in unpaid_slips().filter(payroll__month__lt=month):
        owed[slip.employee_id] = owed.get(slip.employee_id, ZERO) + slip.net - slip.paid
    rows, by_method = [], {}
    for slip in slips:
        last, left = before.get(slip.employee_id), slip.net - slip.paid
        change = slip.net - last if last is not None else None
        big = change is not None and abs(change) * 100 >= BIG_CHANGE * max(last, Decimal(1))
        row = {'slip': slip, 'left': left, 'last': last, 'change': change, 'big': big, 'owed': owed.get(slip.employee_id, ZERO),
               'state': 'paid' if left <= 0 else 'part' if slip.paid else 'unpaid', 'typed': any(line.by_hand for line in slip.lines.all())}
        rows.append(row)
        if left > 0:
            people, total = by_method.get(slip.payment_method, (0, ZERO))
            by_method[slip.payment_method] = people + 1, total + left
    totals = {'net': sum((s.net for s in slips), ZERO), 'earnings': sum((s.earnings for s in slips), ZERO),
              'deductions': sum((s.deductions for s in slips), ZERO), 'paid': sum((s.paid for s in slips), ZERO),
              'left': sum((max(r['left'], ZERO) for r in rows), ZERO), 'last': sum(before.values(), ZERO),
              'big': sum(r['big'] for r in rows), 'unmarked': sum(bool(s.attendance.get('unmarked')) for s in slips),
              'below': sum(s.net < 0 for s in slips), 'owed': sum(owed.values(), ZERO)}
    names = sorted({s.department for s in slips})
    if query:
        match = set(employees().filter(search_filter(query)).values_list('pk', flat=True))
        rows = [r for r in rows if r['slip'].employee_id in match]
    if department:
        rows = [r for r in rows if r['slip'].department == department]
    if show in ('unpaid', 'big', 'unmarked'):
        rows = [r for r in rows if (r['state'] != 'paid' if show == 'unpaid' else r['big'] if show == 'big' else r['slip'].attendance.get('unmarked'))]
    # Working staff without a payslip, and people who left but worked in this month.
    have = [slip.employee_id for slip in slips]
    missing = list(employees().filter(status__in=WORKING, joining_date__lte=month_end(month)).exclude(pk__in=have)) if payroll else []
    gone = list(employees().filter(attendance__day__range=(month, month_end(month)), attendance__status__in=('present', 'half_day'))
                .exclude(status__in=WORKING).exclude(pk__in=have).distinct()) if payroll else []
    months = []
    for row in PayrollMonth.objects.annotate(staff=Count('payslips', distinct=True))[:12]:
        paid = with_paid(row.payslips.all()).values_list('net', 'paid')
        months.append({'row': row, 'net': sum((n for n, _ in paid), ZERO), 'left': sum((n - p for n, p in paid), ZERO)})
    return _render('hr_payroll.html', month=month, payroll=payroll, page=Paginator(rows, PAGE_SIZE).get_page(request.GET.get('page')),
                   totals=totals, by_method=by_method, methods=EmployeeSalary.METHODS, query=query, department=department, departments=names, show=show,
                   missing=missing, gone=gone, months=months, staff=len(slips), rules=get_rules(), today=today, plain=plain, unfinished=month == this,
                   approved_on=timezone.localtime(payroll.approved_at) if payroll and payroll.approved_at else None,
                   before=(month - ONE_DAY).replace(day=1), after=next_month(month) if month < this else None, big_change=BIG_CHANGE)


# --- One payslip ----------------------------------------------------------------------------

def _pay_one(request, slip, back):
    from .models import EmployeeSalary, SalaryPayment
    amount, method = _amount(request.POST.get('amount')), request.POST.get('method', '')
    day, paid = _paid_on(request, slip.payroll, timezone.localdate()), slip.paid
    if slip.payroll.status != 'approved':
        return back(problem='Approve this payroll before paying it.')
    if str(paid) != request.POST.get('was'):
        return back(problem='Nothing was paid: this salary was just paid by someone, or the button was pressed twice. Check the payments below.')
    if amount is None or amount > slip.net - paid or method not in dict(EmployeeSalary.METHODS) or day is None:
        return back(problem='Nothing was paid. Enter an amount up to what is left, how it is paid, and a date from the start of that month up to today.')
    expense = _expense(day, amount, method, f'Salary {slip.payroll.month:%B %Y}, {slip.employee.employee_code}')
    SalaryPayment.objects.create(payslip=slip, amount=amount, paid_on=day, payment_method=method, expense=expense,
                                 note=request.POST.get('note', '').strip()[:200], created_by=_actor())
    _log(f'Salary paid to {slip.employee.employee_code} for {slip.payroll.month:%B %Y}{"" if amount == slip.net - paid else " (part)"}')
    return back(saved='Payment saved. The money is in Daily Expenses.')


def _reverse(request, slip, back):
    reason = request.POST.get('reason', '').strip()[:300]
    row = slip.payments.filter(pk=_number(request.POST.get('payment')), reversed_at__isnull=True).first()
    if row is None or not reason:
        return back(problem='Write a reason to reverse a payment.' if row else 'This payment was already reversed.')
    row.reversal = _expense(timezone.localdate(), -row.amount, row.payment_method,
                            f'Salary payment reversed, {slip.payroll.month:%B %Y}, {slip.employee.employee_code}')
    row.reversed_by, row.reversed_at, row.reverse_reason = _actor(), timezone.now(), reason
    row.save()
    _log(f'Salary payment reversed for {slip.employee.employee_code}, {slip.payroll.month:%B %Y}: {reason}')
    return back(saved='Payment reversed. Daily Expenses has a minus entry for today.')


def _edit(request, slip, back):
    from .models import PayslipLine
    action, person = request.POST['action'], slip.employee.employee_code
    if slip.payroll.status != 'draft':
        return back(problem='This payroll is approved, so the amounts are fixed.')
    if action == 'add':
        amount, label = _amount(request.POST.get('amount')), request.POST.get('label', '').strip()[:120]
        if amount is None or not label or request.POST.get('type') not in ('plus', 'minus'):
            return back(problem='Nothing was added. Write what it is for and an amount above zero.')
        PayslipLine.objects.create(payslip=slip, kind='typed', label=label, amount=amount, is_deduction=request.POST['type'] == 'minus',
                                   by_hand=True, created_by=_actor())
        _log(f'Payslip {slip.payroll.month:%B %Y}, {person}: {"deduction" if request.POST["type"] == "minus" else "addition"} added, {label}')
    elif action == 'remove':
        line = slip.lines.filter(pk=_number(request.POST.get('line')), by_hand=True).first()
        if line is None:
            return back(problem='This line was already removed.')
        _log(f'Payslip {slip.payroll.month:%B %Y}, {person}: line removed, {line.label}')
        line.delete()
    else:
        slip.no_bonus = not slip.no_bonus
        slip.save(update_fields=['no_bonus'])
        _log(f'Payslip {slip.payroll.month:%B %Y}, {person}: bonus turned {"off" if slip.no_bonus else "on"}')
    refresh(slip.payroll)
    slip.refresh_from_db()  # refresh() skips it when only the typed lines changed
    _totals(slip)
    slip.save(update_fields=['earnings', 'deductions', 'net'])
    return back(saved='Payslip updated.')


@transaction.atomic
def hr_payslip(payslip_id):
    from .legacy_views import isadmin
    from .models import EmployeeSalary, PayrollMonth, Payslip
    if (guest := _guest()):
        return guest
    request = get_current_request()
    slips = Payslip.objects.select_related('payroll', 'employee').defer('employee__photo_data')
    slip = slips.filter(pk=payslip_id).first()
    if slip is None:
        raise Http404

    def back(**query):
        return redirect(url_for('hr_payslip', payslip_id=payslip_id, **query))

    action = request.POST.get('action', '') if request.method == 'POST' else ''
    if action in ('add', 'remove', 'bonus'):
        _take(slip.payroll.month)
        return _edit(request, slips.get(pk=payslip_id), back)
    if action == 'reverse' and not isadmin():
        return back(problem='Only an administrator can reverse a payment.')
    if action in ('pay', 'reverse'):
        PayrollMonth.objects.select_for_update().get(pk=slip.payroll_id)
        slip = with_paid(slips).get(pk=payslip_id)
        return (_pay_one if action == 'pay' else _reverse)(request, slip, back)
    slip = with_paid(slips).get(pk=payslip_id)
    lines = list(slip.lines.all())
    earlier = [(row, row.net - row.paid) for row in unpaid_slips().filter(employee=slip.employee_id, payroll__month__lt=slip.payroll.month)
               .select_related('payroll').order_by('payroll__month')]
    return _render('hr_payslip.html', slip=slip, person=slip.employee, payroll=slip.payroll, lines=lines, left=slip.net - slip.paid, hours=hours,
                   payments=list(slip.payments.all()), methods=EmployeeSalary.METHODS, today=timezone.localdate(), day_of=date.fromisoformat, earlier=earlier, loans=_loan_balances(slip))


def _loan_balances(slip):
    """What is still owed after this payslip's month, for the payslip."""
    from .models import PayslipLine, StaffLoan
    found = []
    for loan in StaffLoan.objects.filter(lines__payslip=slip).order_by('pk'):
        taken = (PayslipLine.objects.filter(loan=loan, payslip__payroll__month__lte=slip.payroll.month)
                 .filter(Q(payslip=slip) | Q(payslip__payroll__status='approved')).aggregate(total=Sum('amount'))['total'] or ZERO)
        found.append((loan, loan.amount - taken))
    return found


def hr_payslip_print():
    """One payslip (?slip=) or every payslip of a month (?month=), one to an A4 page."""
    from .models import Payslip
    if (guest := _guest()):
        return guest
    request = get_current_request()
    slips = with_paid(Payslip.objects.filter(payroll__status='approved').select_related('payroll', 'employee').defer('employee__photo_data')).prefetch_related('lines')
    if request.GET.get('slip'):
        slips = slips.filter(pk=_number(request.GET['slip']))
    else:
        slips = slips.filter(payroll__month=_month(request.GET.get('month'), timezone.localdate()))
    slips = list(slips)
    if not slips:
        raise Http404
    return render_template('hr_payslip_print.html', slips=[(slip, _loan_balances(slip)) for slip in slips], hours=hours, printed_by=_actor(), day_of=date.fromisoformat,
                           today=timezone.localdate(), auto_print=request.GET.get('auto_print') == '1')


# --- Loans and advances ---------------------------------------------------------------------

class LoanForm(forms.ModelForm):
    first_month = forms.RegexField(r'^20\d\d-(0[1-9]|1[0-2])$', error_messages={'invalid': 'Choose a month.'})
    before_system = forms.BooleanField(required=False)

    class Meta:
        from .models import StaffLoan as model
        fields = ['employee', 'kind', 'amount', 'instalment', 'given_on', 'payment_method', 'reason']

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['employee'].queryset = employees().filter(status__in=WORKING)
        self.fields['employee'].label_from_instance = lambda person: f'{person.full_name} ({person.employee_code})'

    def clean(self):
        data = super().clean()
        amount, part, given = data.get('amount'), data.get('instalment'), data.get('given_on')
        if amount is not None and amount <= 0:
            self.add_error('amount', 'Enter an amount above zero.')
        if part is not None and (part <= 0 or (amount and part > amount)):
            self.add_error('instalment', 'Enter an amount above zero, up to the money given.')
        if given and given > timezone.localdate():
            self.add_error('given_on', 'This date is in the future.')
        if data.get('first_month'):
            first = data['first_month'] = _month(data['first_month'], timezone.localdate())
            if given and first < given.replace(day=1) and not data.get('before_system'):
                self.add_error('first_month', 'This is before the money was given.')
            elif data.get('employee') and locked_months([data['employee'].pk], first, first):
                self.add_error('first_month', 'The payroll of this month is already approved. Choose a later month.')
        return data


def _change_loan(request, back):
    from .legacy_views import isadmin
    from .models import StaffLoan
    action, number = request.POST['action'], _number(request.POST.get('loan'))
    row = StaffLoan.objects.filter(pk=number, cancelled_at__isnull=True).first() if number else None
    if row is None:
        return back(problem='This loan was already cancelled.')
    _lock([row.employee_id])
    row = loan_rows(pk=row.pk).select_related('employee').get()
    code = row.employee.employee_code
    if row.cancelled_at:
        return back(problem='This loan was already cancelled.')
    if action == 'instalment':
        amount = _amount(request.POST.get('amount'))
        if amount is None or amount > row.amount:
            return back(problem='The instalment was not changed. Enter an amount above zero, up to the money given.')
        StaffLoan.objects.filter(pk=row.pk).update(instalment=amount)
        _log(f'Loan instalment changed for {code}')
        return back(saved='Instalment changed. Recalculate a draft payroll to use it.')
    if action in ('skip', 'unskip'):
        month = _month(request.POST.get('month'), timezone.localdate())
        text = month.strftime('%Y-%m')
        if locked_months([row.employee_id], month, month):
            return back(problem=f'The payroll of {month:%B %Y} is already approved.')
        months = sorted(set(row.skipped_months) | {text} if action == 'skip' else set(row.skipped_months) - {text})
        StaffLoan.objects.filter(pk=row.pk).update(skipped_months=months)
        _log(f'Loan of {code}: {month:%B %Y} {"skipped" if action == "skip" else "no longer skipped"}')
        return back(saved=f'{month:%B %Y} is {"skipped" if action == "skip" else "no longer skipped"}. Recalculate a draft payroll to use it.')
    reason = request.POST.get('reason', '').strip()[:300]
    if not isadmin():
        return back(problem='Only an administrator can cancel a loan.')
    if row.taken or not reason:
        return back(problem='An approved payslip already took money back for this loan, so it cannot be cancelled.' if row.taken else 'Write a reason.')
    if row.expense_id:
        row.reversal = _expense(timezone.localdate(), -row.amount, row.payment_method, f'{row.get_kind_display()} cancelled, {code}')
    StaffLoan.objects.filter(pk=row.pk).update(reversal=row.reversal, cancelled_by=_actor(), cancelled_at=timezone.now(), cancel_reason=reason)
    _log(f'{row.get_kind_display()} cancelled for {code}: {reason}')
    return back(saved='Cancelled.' + (' Daily Expenses has a minus entry for today.' if row.expense_id else ''))


@transaction.atomic
def hr_loans():
    from .models import EmployeeSalary, StaffLoan
    if (guest := _guest()):
        return guest
    request, today, code = get_current_request(), timezone.localdate(), 200
    query, show = request.GET.get('q', '').strip()[:100], request.GET.get('show', 'open')

    def back(**extra):
        return redirect(url_for('hr_loans', q=query, show=show, **extra))

    this = today.replace(day=1)
    form = LoanForm(initial={'given_on': today, 'first_month': this.strftime('%Y-%m')})
    if request.method == 'POST' and request.POST.get('action') in ('instalment', 'skip', 'unskip', 'cancel'):
        return _change_loan(request, back)
    if request.method == 'POST':
        _lock([_number(request.POST.get('employee')) or 0])
        form = LoanForm(request.POST)
        if form.is_valid():
            row, data = form.save(commit=False), form.cleaned_data
            # A second click must not hand the money over twice.
            twin = StaffLoan.objects.filter(employee=row.employee, amount=row.amount, given_on=row.given_on, cancelled_at__isnull=True).exists()
            if twin:
                return back(problem=f'Not saved: {row.employee.full_name} already has the same amount on this date. Use another date, or cancel the first one.')
            row.first_month, row.created_by = data['first_month'], _actor()
            if not data['before_system']:
                row.expense = _expense(row.given_on, row.amount, row.payment_method, f'{row.get_kind_display()}, {row.employee.employee_code}')
            row.save()
            _log(f'{row.get_kind_display()} given to {row.employee.employee_code}')
            return redirect(url_for('hr_loans', saved='Saved.' + ('' if data['before_system'] else ' The money is in Daily Expenses.')))
        code = 400
    rows = list(loan_rows().select_related('employee').defer('employee__photo_data'))
    for row in rows:
        row.left = ZERO if row.cancelled_at else row.amount - row.taken
        row.skips = [_month(text, today) for text in row.skipped_months if text >= this.strftime('%Y-%m') or not row.taken]
    totals = {'left': sum((row.left for row in rows), ZERO), 'open': sum(row.left > 0 for row in rows),
              'month': sum((min(row.instalment, row.left) for row in rows if row.first_month <= this and this.strftime('%Y-%m') not in row.skipped_months), ZERO)}
    if query:
        match = set(employees().filter(search_filter(query)).values_list('pk', flat=True))
        rows = [row for row in rows if row.employee_id in match]
    if show != 'all':
        rows = [row for row in rows if (row.left <= 0 if show == 'closed' else row.left > 0)]
    months, month = [], (this - ONE_DAY).replace(day=1)
    for _ in range(8):
        months.append(month)
        month = next_month(month)
    return _render('hr_loans.html', code, page=Paginator(rows, PAGE_SIZE).get_page(request.GET.get('page')), form=form, totals=totals, query=query,
                   show=show, months=months, methods=EmployeeSalary.METHODS, today=today)


# --- Provident fund -------------------------------------------------------------------------

@transaction.atomic
def hr_provident_fund():
    from .legacy_views import isadmin
    from .models import EmployeeSalary, ProvidentFundEntry
    if (guest := _guest()):
        return guest
    request, today = get_current_request(), timezone.localdate()
    chosen = employees().filter(pk=_number(request.GET.get('employee')) or 0).first()

    def back(pk=None, **extra):
        return redirect(url_for('hr_provident_fund', **({'employee': pk} if pk else {}), **extra))

    action = request.POST.get('action', '') if request.method == 'POST' else ''
    if action and not isadmin():
        return back(problem='Only an administrator can change the fund by hand.')
    if action == 'opening':
        person = _lock([_number(request.POST.get('employee')) or 0])
        staff, hospital = (_amount(request.POST.get(name)) or ZERO for name in ('staff', 'hospital'))
        person = next(iter(person.values()), None)
        if person is None or not (staff or hospital):
            return back(problem='Nothing was saved. Choose a person and enter an amount above zero.')
        if ProvidentFundEntry.objects.filter(employee=person, payslip__isnull=True, cancelled_at__isnull=True).exists():
            return back(person.pk, problem=f'{person.full_name} already has an opening balance. Cancel it first if it is wrong.')
        ProvidentFundEntry.objects.create(employee=person, day=today, staff_amount=staff, hospital_amount=hospital, note='Opening balance', created_by=_actor())
        _log(f'Provident fund opening balance added for {person.employee_code}')
        return back(person.pk, saved='Opening balance saved.')
    if action == 'cancel':
        row = ProvidentFundEntry.objects.select_for_update().filter(pk=_number(request.POST.get('entry')) or 0, payslip__isnull=True, cancelled_at__isnull=True).first()
        reason = request.POST.get('reason', '').strip()[:300]
        if row is None or not reason:
            return back(problem='Write a reason.' if row else 'This entry was already cancelled.')
        row.cancelled_by, row.cancelled_at, row.cancel_reason = _actor(), timezone.now(), reason
        row.save()
        _log(f'Provident fund opening balance cancelled for {row.employee.employee_code}: {reason}')
        return back(row.employee_id, saved='Opening balance cancelled.')

    query, live = request.GET.get('q', '').strip()[:100], Q(fund_entries__cancelled_at__isnull=True)
    members = {pk for pk, row in salaries_on(today).items() if row.provident_fund}
    people = employees().filter(Q(pk__in=members, status__in=WORKING) | Q(pk__in=ProvidentFundEntry.objects.values('employee')))
    people = people.annotate(staff_fund=Coalesce(Sum('fund_entries__staff_amount', filter=live), ZERO),
                             hospital_fund=Coalesce(Sum('fund_entries__hospital_amount', filter=live), ZERO)).order_by('full_name', 'pk')
    totals = ProvidentFundEntry.objects.filter(cancelled_at__isnull=True).aggregate(staff=Coalesce(Sum('staff_amount'), ZERO), hospital=Coalesce(Sum('hospital_amount'), ZERO))
    if query:
        people = people.filter(search_filter(query))
    entries = Paginator(ProvidentFundEntry.objects.filter(employee=chosen).select_related('payslip__payroll'), PAGE_SIZE).get_page(request.GET.get('page')) if chosen else None
    return _render('hr_provident_fund.html', page=Paginator(people, PAGE_SIZE).get_page(request.GET.get('page')), members=members, totals=totals,
                   query=query, chosen=chosen, entries=entries, rules=get_rules(), plain=plain, everyone=list(employees().filter(status__in=WORKING)))
