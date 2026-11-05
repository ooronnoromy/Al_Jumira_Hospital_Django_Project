"""Supplier purchase and payment ledger. Stock is recorded in individual strips."""
from datetime import date
from decimal import Decimal, InvalidOperation

from django.db import connection, transaction
from django.db.models import Sum

from .compat import redirect, render_template, request, url_for
from .models import MedicinePurchase, MedicineSupplier, MedicineSupplierPayment, MedicineTransaction

ZERO = Decimal('0.00')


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
    accounts = []
    purchases = list(MedicinePurchase.objects.select_related('supplier', 'stock_entry').order_by('-stock_entry__transaction_date', '-pk'))
    payments = list(MedicineSupplierPayment.objects.select_related('supplier').order_by('-payment_date', '-pk'))
    for supplier in MedicineSupplier.objects.order_by('name'):
        buys = [p for p in purchases if p.supplier_id == supplier.pk]
        paid = [p for p in payments if p.supplier_id == supplier.pk]
        purchase_amount = sum((p.purchase_amount for p in buys), ZERO)
        paid_amount = sum((p.amount for p in paid), ZERO)
        discount_amount = sum((p.discount_amount for p in paid), ZERO)
        accounts.append(dict(supplier=supplier.name, payment_count=len(paid), purchase_count=len(buys),
            medicine_names=', '.join(sorted({p.stock_entry.medicine_name for p in buys})),
            purchase_amount=purchase_amount, paid_amount=paid_amount,
            discount_amount=discount_amount, due_amount=purchase_amount-paid_amount-discount_amount,
            last_purchase_date=buys[0].stock_entry.transaction_date if buys else ''))
    history = [dict(id=p.stock_entry_id, supplier=p.supplier.name, medicine_name=p.stock_entry.medicine_name,
        batch_no=p.stock_entry.batch_no, box_quantity=p.box_quantity, strip_quantity=p.strip_quantity,
        strips_per_box=p.strips_per_box, strip_price=p.stock_entry.price, box_price=p.box_price,
        purchase_amount=p.purchase_amount, transaction_date=p.stock_entry.transaction_date) for p in purchases]
    payment_history = [dict(id=p.pk, supplier=p.supplier.name, amount=p.amount, discount_amount=p.discount_amount,
        payment_date=p.payment_date.isoformat(), note=p.note, created_by=p.created_by) for p in payments]
    return render_template('medicine_payments.html', supplier_accounts=accounts,
        supplier_account_dues=[dict(supplier=a['supplier'], due_amount=str(a['due_amount'])) for a in accounts],
        supplier_names=[a['supplier'] for a in accounts], purchase_history=history, payment_history=payment_history,
        today=current_calendar_date_text(), message=request.args.get('message'), success=request.args.get('success'),
        **{'total_'+field: sum((a[column] for a in accounts), ZERO) for field, column in
           [('purchase', 'purchase_amount'), ('paid', 'paid_amount'), ('discount', 'discount_amount'), ('due', 'due_amount')]})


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
