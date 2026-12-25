"""Supplier purchase and payment ledger. Stock is recorded in individual strips."""
import csv
import io
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation

from django.core.paginator import Paginator
from django.db import connection, transaction
from django.db.models import Q, Sum
from django.http import HttpResponse

from .compat import redirect, render_template, request, url_for
from .models import MedicinePurchase, MedicineSupplier, MedicineSupplierPayment, MedicineTransaction

ZERO = Decimal('0.00')
LEDGER_PAGE_SIZE = 25


def money(value, positive=False):
    try:
        result = Decimal(str(value))
        if not result.is_finite() or result < 0 or result > Decimal('999999999999.99'):
            raise ValueError
        if result != result.quantize(Decimal('.01')) or (positive and result == 0):
            raise ValueError
        return result.quantize(Decimal('.01'))
    except (InvalidOperation, TypeError, ValueError):
        raise ValueError('Enter valid amounts with up to two decimal places.')


def supplier_for_name(value):
    name = ' '.join(value.split())
    if not name or len(name) > 200:
        raise ValueError('Enter a supplier name of up to 200 characters.')
    supplier, _ = MedicineSupplier.objects.get_or_create(name_key=name.casefold(), defaults={'name': name})
    return MedicineSupplier.objects.select_for_update().get(pk=supplier.pk)


def balance(supplier, exclude_payment=None):
    purchases = MedicinePurchase.objects.filter(supplier=supplier).aggregate(total=Sum('purchase_amount'))['total'] or ZERO
    payments = MedicineSupplierPayment.objects.filter(supplier=supplier)
    if exclude_payment:
        payments = payments.exclude(pk=exclude_payment)
    totals = payments.aggregate(paid=Sum('amount'), discount=Sum('discount_amount'))
    return purchases - (totals['paid'] or ZERO) - (totals['discount'] or ZERO)


def purchase_values():
    form = request.form
    try:
        boxes = int(form.get('box_quantity') or 0)
        strips = int(form.get('strip_quantity') or 0)
        per_box = int(form.get('strips_per_box') or 1)
        quantity = boxes * per_box + strips
        if min(boxes, strips) < 0 or not 1 <= per_box <= 2147483647 or not 1 <= quantity <= 2147483647:
            raise ValueError
    except (ValueError, TypeError):
        raise ValueError('Enter valid box and strip quantities, with at least one strip in total.')
    name = form.get('medicine_name', '').strip()
    if not name:
        raise ValueError('Enter the medicine name.')
    return {
        'medicine_name': name, 'batch_no': form.get('batch_no', '').strip() or 'General',
        'box_quantity': boxes, 'strip_quantity': strips, 'strips_per_box': per_box,
        'quantity': quantity, 'strip_price': money(form.get('strip_price'), positive=True),
        'box_price': money(form.get('box_price'), positive=True),
        'purchase_amount': money(form.get('purchase_amount'), positive=True),
        'transaction_date': date.fromisoformat(form.get('transaction_date', '')).isoformat(),
    }


@transaction.atomic
def record_purchase():
    from .legacy_views import current_timestamp_text, get_current_actor
    try:
        values = purchase_values()
        supplier = supplier_for_name(request.form.get('supplier', ''))
        entry = MedicineTransaction.objects.create(
            medicine_name=values['medicine_name'], batch_no=values['batch_no'], unit_type='strip',
            transaction_type='in', quantity=values['quantity'], price=float(values['strip_price']),
            transaction_date=values['transaction_date'], note=request.form.get('note', '').strip(),
            created_by=get_current_actor()[2], created_at=current_timestamp_text(),
        )
        MedicinePurchase.objects.create(
            supplier=supplier, stock_entry=entry,
            **{key: values[key] for key in ('box_quantity', 'strip_quantity', 'strips_per_box', 'box_price', 'purchase_amount')},
        )
    except ValueError as exc:
        return redirect(url_for('medicine_stock_dashboard', message=str(exc)))
    return redirect(url_for('medicine_stock_dashboard', success='Medicine purchase and stock recorded.'))


def save_payment(payment_id=None):
    from .legacy_views import get_current_actor
    # Lock the supplier before checking the balance; all writers use this order.
    name_key = ' '.join(request.form.get('supplier', '').split()).casefold()
    supplier = MedicineSupplier.objects.select_for_update().filter(name_key=name_key).first()
    if supplier is None:
        raise ValueError('Select a supplier with a recorded purchase.')
    payment = None
    if payment_id:
        payment = MedicineSupplierPayment.objects.select_for_update().filter(pk=payment_id).first()
        if not payment:
            raise ValueError('Payment not found.')
        if payment.supplier_id != supplier.pk:
            raise ValueError('The supplier on an existing payment cannot be changed.')
    amount = money(request.form.get('amount', '0'))
    discount = money(request.form.get('discount_amount', '0'))
    if amount + discount <= 0:
        raise ValueError('Enter a payment or discount greater than zero.')
    if amount + discount > balance(supplier, payment_id):
        raise ValueError('Payment plus discount exceeds the supplier outstanding balance.')
    payment_date = date.fromisoformat(request.form.get('payment_date', ''))
    values = dict(amount=amount, discount_amount=discount, payment_date=payment_date,
                  note=request.form.get('note', '').strip())
    if payment:
        for key, value in values.items():
            setattr(payment, key, value)
        payment.save(update_fields=list(values))
    else:
        MedicineSupplierPayment.objects.create(supplier=supplier, created_by=get_current_actor()[2], **values)


@transaction.atomic
def payments_workspace():
    from .legacy_views import current_calendar_date_text
    if request.method == 'POST':
        try:
            save_payment()
        except ValueError as exc:
            return redirect(url_for('medicine_payments', message=str(exc)))
        return redirect(url_for('medicine_payments', success='Supplier payment recorded.'))
    today = current_calendar_date_text()
    accounts = supplier_accounts(today)
    filters = ledger_filters()
    purchases, payments = filtered_ledgers(filters)
    export = request.args.get('export')
    if export == 'suppliers':
        return csv_download(f'supplier-dues-{today}.csv',
            ['Supplier', 'Purchases', 'Total buy', 'Paid', 'Discount', 'Due', 'Unpaid since', 'Last buy', 'Last payment'],
            [[a['supplier'], a['purchase_count'], a['purchase_amount'], a['paid_amount'], a['discount_amount'],
              a['due_amount'], a['unpaid_since'], a['last_purchase_date'], a['last_payment_date'] or ''] for a in accounts])
    if export == 'payments':
        return csv_download(f'supplier-payments-{today}.csv',
            ['Date', 'Supplier', 'Paid', 'Discount', 'Note', 'Recorded by'],
            [[p.payment_date, p.supplier.name, p.amount, p.discount_amount, p.note, p.created_by] for p in payments])
    if export == 'purchases':
        return csv_download(f'medicine-purchases-{today}.csv',
            ['Date', 'Supplier', 'Medicine', 'Batch', 'Boxes', 'Loose strips', 'Strips per box', 'Total buy'],
            [[p.stock_entry.transaction_date, p.supplier.name, p.stock_entry.medicine_name, p.stock_entry.batch_no,
              p.box_quantity, p.strip_quantity, p.strips_per_box, p.purchase_amount] for p in purchases])
    totals = {'total_' + field: sum((a[column] for a in accounts), ZERO) for field, column in
              [('purchase', 'purchase_amount'), ('paid', 'paid_amount'), ('discount', 'discount_amount'), ('due', 'due_amount')]}
    month = today[:7]
    month_start = date.fromisoformat(month + '-01')
    next_month = (month_start.replace(day=28) + timedelta(days=4)).replace(day=1)
    pay_supplier = MedicineSupplier.objects.filter(pk=request.args.get('pay')).first() if (request.args.get('pay') or '').isdigit() else None
    return render_template('medicine_payments.html', supplier_accounts=accounts,
        supplier_account_dues=[dict(supplier=a['supplier'], due_amount=str(a['due_amount'])) for a in accounts],
        purchase_page=Paginator(purchases, LEDGER_PAGE_SIZE).get_page(request.args.get('purchase_page')),
        payment_page=Paginator(payments, LEDGER_PAGE_SIZE).get_page(request.args.get('payment_page')),
        medicine_names=sorted({name for a in accounts for name in a['medicine_list']}),
        filters=filters, filtered=any(filters.values()),
        active_tab='purchases' if request.args.get('tab') == 'purchases' else 'payments',
        due_count=sum(1 for a in accounts if a['due_amount'] > 0),
        settled_percent=percent(totals['total_purchase'] - totals['total_due'], totals['total_purchase']),
        month_paid=MedicineSupplierPayment.objects.filter(payment_date__gte=month_start, payment_date__lt=next_month)
            .aggregate(total=Sum('amount'))['total'] or ZERO,
        month_purchase=MedicinePurchase.objects.filter(stock_entry__transaction_date__startswith=month)
            .aggregate(total=Sum('purchase_amount'))['total'] or ZERO,
        pay_supplier=pay_supplier.name if pay_supplier else '',
        today=today, message=request.args.get('message'), success=request.args.get('success'), **totals)


def percent(part, whole):
    return int(min(max(part * 100 / whole, 0), 100)) if whole else 0


def supplier_accounts(today):
    """One row per supplier. Payments settle the oldest purchases first, which gives "unpaid since"."""
    buys, paid = {}, {}
    for purchase in MedicinePurchase.objects.select_related('stock_entry').order_by('stock_entry__transaction_date', 'pk'):
        buys.setdefault(purchase.supplier_id, []).append(purchase)
    for payment in MedicineSupplierPayment.objects.order_by('payment_date', 'pk'):
        paid.setdefault(payment.supplier_id, []).append(payment)
    accounts = []
    for supplier in MedicineSupplier.objects.order_by('name'):
        purchases, payments = buys.get(supplier.pk, []), paid.get(supplier.pk, [])
        purchase_amount = sum((p.purchase_amount for p in purchases), ZERO)
        paid_amount = sum((p.amount for p in payments), ZERO)
        discount_amount = sum((p.discount_amount for p in payments), ZERO)
        settled = paid_amount + discount_amount
        unpaid_since, covered = '', ZERO
        for purchase in purchases:
            covered += purchase.purchase_amount
            if covered > settled:
                unpaid_since = purchase.stock_entry.transaction_date[:10]
                break
        try:
            unpaid_days = max((date.fromisoformat(today) - date.fromisoformat(unpaid_since)).days, 0) if unpaid_since else 0
        except ValueError:
            unpaid_days = 0
        medicines = sorted({p.stock_entry.medicine_name for p in purchases})
        accounts.append(dict(id=supplier.pk, supplier=supplier.name, payment_count=len(payments), purchase_count=len(purchases),
            medicine_list=medicines, medicine_names=', '.join(medicines), purchase_amount=purchase_amount,
            paid_amount=paid_amount, discount_amount=discount_amount, due_amount=purchase_amount - settled,
            settled_percent=percent(settled, purchase_amount), unpaid_since=unpaid_since, unpaid_days=unpaid_days,
            last_purchase_date=purchases[-1].stock_entry.transaction_date if purchases else '',
            last_payment_date=payments[-1].payment_date if payments else None))
    return accounts


def ledger_filters():
    """Search text and an optional date range; an invalid date is ignored."""
    values = {'q': request.args.get('q', '').strip(), 'from': '', 'to': ''}
    for key in ('from', 'to'):
        try:
            values[key] = date.fromisoformat(request.args.get(key, '').strip()).isoformat()
        except ValueError:
            pass
    return values


def filtered_ledgers(filters):
    purchases = MedicinePurchase.objects.select_related('supplier', 'stock_entry').order_by('-stock_entry__transaction_date', '-pk')
    payments = MedicineSupplierPayment.objects.select_related('supplier').order_by('-payment_date', '-pk')
    if filters['q']:
        purchases = purchases.filter(Q(supplier__name__icontains=filters['q']) | Q(stock_entry__medicine_name__icontains=filters['q'])
                                     | Q(stock_entry__batch_no__icontains=filters['q']))
        payments = payments.filter(Q(supplier__name__icontains=filters['q']) | Q(note__icontains=filters['q']))
    if filters['from']:
        purchases = purchases.filter(stock_entry__transaction_date__gte=filters['from'])
        payments = payments.filter(payment_date__gte=filters['from'])
    if filters['to']:
        # Stock dates are stored as text, so compare with the start of the following day.
        after = (date.fromisoformat(filters['to']) + timedelta(days=1)).isoformat() if filters['to'] < '9999-12-31' else filters['to']
        purchases = purchases.filter(stock_entry__transaction_date__lt=after)
        payments = payments.filter(payment_date__lte=filters['to'])
    return purchases, payments


def csv_download(filename, header, rows):
    def safe(value):
        # A text cell starting with a formula character must not run as a formula in Excel.
        return "'" + value if isinstance(value, str) and value[:1] in ('=', '+', '-', '@', '\t', '\r') else value
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(header)
    writer.writerows([safe(value) for value in row] for row in rows)
    response = HttpResponse('\ufeff' + output.getvalue(), content_type='text/csv; charset=utf-8')
    response['Content-Disposition'] = f'attachment; filename="{filename}"'
    return response


def medicine_supplier_statement(supplier_id):
    """Every purchase and payment of one supplier with a running balance."""
    from .legacy_views import current_calendar_date_text, isadmin, isuser
    if not (isadmin() or isuser()):
        return redirect(url_for('login'))
    supplier = MedicineSupplier.objects.filter(pk=supplier_id).first()
    if not supplier:
        return redirect(url_for('medicine_payments', message='Supplier not found.'))
    entries = [dict(date=p.stock_entry.transaction_date[:10], order=0, kind='Purchase',
                    detail=f'{p.stock_entry.medicine_name}, batch {p.stock_entry.batch_no}',
                    purchase=p.purchase_amount, paid=ZERO, discount=ZERO)
               for p in MedicinePurchase.objects.filter(supplier=supplier).select_related('stock_entry').order_by('pk')]
    entries += [dict(date=p.payment_date.isoformat(), order=1, kind='Payment', detail=p.note,
                     purchase=ZERO, paid=p.amount, discount=p.discount_amount)
                for p in MedicineSupplierPayment.objects.filter(supplier=supplier).order_by('pk')]
    entries.sort(key=lambda entry: (entry['date'], entry['order']))
    filters = ledger_filters()
    opening = running = ZERO
    rows = []
    for entry in entries:
        if filters['to'] and entry['date'] > filters['to']:
            break
        running += entry['purchase'] - entry['paid'] - entry['discount']
        if filters['from'] and entry['date'] < filters['from']:
            opening = running
        else:
            rows.append(dict(entry, balance=running))
    today = current_calendar_date_text()
    if request.args.get('export') == 'csv':
        return csv_download(f'supplier-statement-{supplier.pk}-{today}.csv',
            ['Date', 'Type', 'Details', 'Purchase', 'Paid', 'Discount', 'Balance'],
            [['', 'Opening balance', '', '', '', '', opening]]
            + [[r['date'], r['kind'], r['detail'], r['purchase'], r['paid'], r['discount'], r['balance']] for r in rows])
    return render_template('medicine_supplier_statement.html', supplier=supplier, rows=rows, opening=opening, closing=running,
        filters=filters, today=today, current_due=balance(supplier),
        **{'total_' + key: sum((row[key] for row in rows), ZERO) for key in ('purchase', 'paid', 'discount')})


@transaction.atomic
def edit_supplier_payment(payment_id):
    from .legacy_views import isadmin, isuser
    if not (isadmin() or isuser()):
        return redirect(url_for('login'))
    try:
        save_payment(payment_id)
    except ValueError as exc:
        return redirect(url_for('medicine_payments', message=str(exc)))
    return redirect(url_for('medicine_payments', success='Supplier payment updated.'))


@transaction.atomic
def edit_medicine_purchase(transaction_id):
    from .legacy_views import isadmin, isuser
    if not (isadmin() or isuser()):
        return redirect(url_for('login'))
    try:
        # Supplier lock precedes purchase and stock locks, as in payment writes.
        lookup = MedicinePurchase.objects.filter(stock_entry_id=transaction_id).first()
        if not lookup:
            raise ValueError('Purchase not found.')
        supplier = MedicineSupplier.objects.select_for_update().get(pk=lookup.supplier_id)
        if ' '.join(request.form.get('supplier', '').split()).casefold() != supplier.name_key:
            raise ValueError('The supplier on an existing purchase cannot be changed.')
        purchase = MedicinePurchase.objects.select_for_update().get(pk=lookup.pk)
        if connection.vendor == 'postgresql':
            with connection.cursor() as cursor:
                cursor.execute('LOCK TABLE medicine_transactions IN SHARE ROW EXCLUSIVE MODE')
        entry = MedicineTransaction.objects.select_for_update().get(pk=transaction_id)
        values = purchase_values()
        remaining_due = balance(supplier) - purchase.purchase_amount + values['purchase_amount']
        if remaining_due < 0:
            raise ValueError('Purchase cost cannot be lower than payments and discounts already recorded.')
        related = MedicineTransaction.objects.filter(medicine_name=entry.medicine_name,
            batch_no=entry.batch_no, unit_type=entry.unit_type)
        if related.filter(transaction_type='out').exists() and (
            values['medicine_name'] != entry.medicine_name or values['batch_no'] != entry.batch_no):
            raise ValueError('A medicine or batch with sales cannot be renamed.')
        incoming = related.filter(transaction_type='in').aggregate(total=Sum('quantity'))['total'] or 0
        outgoing = related.filter(transaction_type='out').aggregate(total=Sum('quantity'))['total'] or 0
        if incoming - outgoing - entry.quantity + values['quantity'] < 0:
            raise ValueError('Purchase quantity cannot be reduced below stock already sold.')
        for key in ('medicine_name', 'batch_no', 'quantity', 'transaction_date'):
            setattr(entry, key, values[key])
        entry.price = float(values['strip_price'])
        entry.save()
        for key in ('box_quantity', 'strip_quantity', 'strips_per_box', 'box_price', 'purchase_amount'):
            setattr(purchase, key, values[key])
        purchase.save()
    except ValueError as exc:
        return redirect(url_for('medicine_payments', message=str(exc)))
    return redirect(url_for('medicine_payments', success='Medicine purchase updated.'))
