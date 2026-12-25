"""Daily expense entry, filtering, category management and export."""
import csv
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation
from io import StringIO
from django.core.paginator import Paginator
from django.db import IntegrityError
from django.db.models import Sum
from django.http import HttpResponse, JsonResponse
from .compat import request, render_template, redirect, url_for, session
from .hr_pay import locked_expenses
from .models import DailyExpense, ExpenseCategory

DEFAULT_CATEGORIES = ['Medicine Purchase', 'Pathology Supplies', 'Doctor / Staff Payment', 'Utility Bill',
                      'Maintenance', 'Food / Kitchen', 'Transport', 'Office Supplies', 'Cleaning', 'Other']
PAYROLL_LOCKED = 'This entry was made by HR & Payroll. Reverse the payment there instead.'
PAYMENTS = ['Cash', 'Bkash', 'Nagad', 'Bank', 'Card', 'Due']


def split_note(note):
    note = note or ''
    if note.startswith('Reference: '):
        reference, _, text = note.partition('\n')
        return reference[11:], text
    return '', note


def daily_expenses_workspace():
    from .legacy_views import isadmin, isuser, current_calendar_date_text, current_timestamp_text, add_system_log
    if not (isadmin() or isuser()):
        return redirect(url_for('login'))
    today = date.fromisoformat(current_calendar_date_text())
    warning = ''
    try:
        legacy_date = request.args.get('date', '').strip()
        start = date.fromisoformat(request.args.get('from_date') or legacy_date or today.replace(day=1).isoformat())
        end = date.fromisoformat(request.args.get('to_date') or legacy_date or today.isoformat())
        if start > end or end == date.max or end.replace(day=1) == date.min:
            raise ValueError
    except ValueError:
        start, end = today.replace(day=1), today
        warning = 'Please choose a valid date range, with From Date before To Date.'
    category_filter = request.args.get('category', '').strip()
    keyword = request.args.get('keyword', '').strip()
    filters = dict(from_date=start.isoformat(), to_date=end.isoformat(), category=category_filter, keyword=keyword)
    categories = sorted(set(DEFAULT_CATEGORIES) | set(ExpenseCategory.objects.values_list('name', flat=True)) |
                        set(DailyExpense.objects.exclude(category='').values_list('category', flat=True)), key=str.casefold)
    form = {'expense_date': end.isoformat(), 'category': '', 'amount': '', 'payment_method': 'Cash',
            'description': '', 'vendor': '', 'reference': '', 'note': ''}
    error = warning
    category_error, category_value, editing_id = '', '', ''
    def back(**messages):
        return redirect(url_for('daily_expenses', **filters, **messages))
    if request.method == 'POST':
        action = request.form.get('form_action', 'save')
        if action == 'add_category':
            category_value = request.form.get('new_category', '').strip()
            if not category_value:
                category_error = 'Please enter a category name.'
            elif len(category_value) > 100:
                category_error = 'Use a category name of 100 characters or fewer.'
            elif any(category_value.casefold() == item.casefold() for item in categories):
                category_error = 'This category already exists. Please use a different name.'
            else:
                try:
                    ExpenseCategory.objects.create(name=category_value, created_at=current_timestamp_text())
                    add_system_log(f'Expense category added: {category_value}')
                    if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
                        return JsonResponse({'success': True, 'category': category_value}, status=201)
                    return back(success=f'Category "{category_value}" added.')
                except IntegrityError:
                    category_error = 'This category already exists. Please use a different name.'
            if category_error and request.headers.get('X-Requested-With') == 'XMLHttpRequest':
                return JsonResponse({'success': False, 'error': category_error}, status=400)
        elif action == 'delete':
            if not isadmin():
                return HttpResponse('Only administrators can delete expenses.', status=403)
            expense = DailyExpense.objects.filter(pk=request.form.get('expense_id') if request.form.get('expense_id', '').isdigit() else 0).first()
            if not expense:
                return back(message='Expense entry not found.')
            if locked_expenses([expense.pk]):
                return back(message=PAYROLL_LOCKED)
            add_system_log(f'Daily expense deleted: {expense.category} Tk {expense.amount:.2f}')
            expense.delete()
            return back(success='Expense deleted successfully.')
        elif action == 'save':
            form = {key: request.form.get(key, '').strip() for key in form}
            editing_id = request.form.get('expense_id', '').strip()
            if editing_id and not isadmin():
                return HttpResponse('Only administrators can edit expenses.', status=403)
            try:
                date.fromisoformat(form['expense_date'])
                amount = Decimal(form['amount']).quantize(Decimal('0.01'))
                if not amount.is_finite() or amount <= 0 or amount > Decimal('999999999999.99'):
                    raise ValueError
                if not form['category'] or form['payment_method'] not in PAYMENTS:
                    raise ValueError
            except (ValueError, InvalidOperation):
                error = 'Enter a valid date, category, positive amount, and payment method.'
            else:
                values = {key: form[key] or None for key in ('description', 'vendor')}
                note = ('Reference: ' + form['reference'] + '\n' if form['reference'] else '') + form['note']
                values.update(expense_date=form['expense_date'], category=form['category'], amount=float(amount),
                              payment_method=form['payment_method'], note=note)
                if editing_id:
                    expense = DailyExpense.objects.filter(pk=int(editing_id) if editing_id.isdigit() else 0).first()
                    if not expense:
                        return back(message='Expense entry not found.')
                    if locked_expenses([expense.pk]):
                        return back(message=PAYROLL_LOCKED)
                    for key, value in values.items():
                        setattr(expense, key, value)
                    expense.save(update_fields=list(values))
                else:
                    DailyExpense.objects.create(**values, created_by=str(session.get('user_id')), created_at=current_timestamp_text())
                add_system_log(f'Daily expense {"updated" if editing_id else "added"}: {form["category"]} Tk {amount:.2f}')
                return back(success='Expense updated successfully.' if editing_id else 'Expense saved successfully.')
    records = DailyExpense.objects.filter(expense_date__gte=start.isoformat(), expense_date__lte=end.isoformat())
    if category_filter:
        records = records.filter(category=category_filter)
    if keyword:
        from django.db.models import Q
        records = records.filter(Q(description__icontains=keyword) | Q(vendor__icontains=keyword) | Q(note__icontains=keyword) | Q(payment_method__icontains=keyword))
    records = records.order_by('-expense_date', '-created_at', '-id')
    if request.args.get('export') == 'csv':
        if warning:
            return HttpResponse(warning, status=400, content_type='text/plain')
        output = StringIO()
        writer = csv.writer(output)
        writer.writerow(['Date', 'Category', 'Description', 'Vendor / Paid To', 'Amount (Tk)', 'Payment', 'Reference', 'Note'])
        def safe(value):
            text = str(value or '')
            return "'" + text if text.lstrip().startswith(('=', '+', '-', '@')) else text
        for expense in records.iterator():
            reference, note = split_note(expense.note)
            writer.writerow([safe(value) for value in (expense.expense_date, expense.category, expense.description,
                expense.vendor, f'{expense.amount:.2f}', expense.payment_method, reference, note)])
        response = HttpResponse('\ufeff' + output.getvalue(), content_type='text/csv; charset=utf-8')
        response['Content-Disposition'] = f'attachment; filename="expenses-{start}-{end}.csv"'
        return response
    if request.args.get('edit', '').isdigit() and isadmin() and request.method == 'GET':
        expense = DailyExpense.objects.filter(pk=int(request.args['edit'])).first()
        if expense:
            editing_id = str(expense.pk)
            form = {key: str(getattr(expense, key) or '') for key in form if key != 'reference'}
            form['reference'], form['note'] = split_note(expense.note)
    page = Paginator(records, 8).get_page(request.args.get('page'))
    today_records = DailyExpense.objects.filter(expense_date=end.isoformat())
    month_records = DailyExpense.objects.filter(expense_date__startswith=end.strftime('%Y-%m'))
    highest = records.order_by('-amount', '-id').first()
    daily_total = today_records.aggregate(total=Sum('amount'))['total'] or 0
    monthly_total = month_records.aggregate(total=Sum('amount'))['total'] or 0
    previous_day = DailyExpense.objects.filter(expense_date=(end - timedelta(days=1)).isoformat()).aggregate(total=Sum('amount'))['total'] or 0
    previous_month = (end.replace(day=1) - timedelta(days=1)).strftime('%Y-%m')
    previous_month_total = DailyExpense.objects.filter(expense_date__startswith=previous_month).aggregate(total=Sum('amount'))['total'] or 0
    return render_template('daily_expenses.html', page=page, payroll_entries=locked_expenses([item.pk for item in page]) if isadmin() else (), form=form, editing_id=editing_id,
        expense_categories=categories, payment_methods=PAYMENTS,
        selected_date=end.isoformat(), from_date=start.isoformat(), to_date=end.isoformat(),
        selected_category=category_filter, keyword=keyword, today_total=daily_total, today_count=today_records.count(),
        today_label="Today's Total" if end == today else end.strftime('%d %b %Y'), month_total=monthly_total,
        month_label=end.strftime('%B %Y'), highest=highest, category_count=month_records.values('category').distinct().count(),
        daily_change=round((daily_total-previous_day)/previous_day*100) if previous_day else None,
        monthly_change=round((monthly_total-previous_month_total)/previous_month_total*100) if previous_month_total else None,
        error=error or request.args.get('message', ''), success=request.args.get('success', ''),
        category_error=category_error, category_value=category_value, admin=isadmin())
