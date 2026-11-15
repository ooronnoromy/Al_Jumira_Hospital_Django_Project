"""Additional investigations keep their own invoice and the original visit."""
from decimal import Decimal, InvalidOperation

from django.db import transaction
from django.db.models import Q

from .models import Service, TestBill, TestBillItem, TestOrder


def family_filter(root_id):
    return Q(pk=root_id) | Q(parent_bill_id=root_id)


def active_family(root_id):
    return TestBill.objects.filter(family_filter(root_id)).exclude(
        sample_status__iexact='Returned').exclude(testbillreturn__isnull=False)


def money(value):
    try:
        amount = Decimal(str(value or '0'))
        if not amount.is_finite() or amount < 0 or amount > Decimal('99999999'):
            raise ValueError
        return amount.quantize(Decimal('0.01'))
    except (InvalidOperation, ValueError):
        raise ValueError('Enter a valid, non-negative amount.')


def additional_test_billing(bill_id):
    # Reuse the billing route's existing authentication and page permissions.
    from . import legacy_views as views
    request = views.request
    popup = request.args.get('popup') == '1' or request.form.get('popup') == '1'
    candidate = TestBill.objects.filter(pk=bill_id).first() if str(bill_id).isdigit() else None
    if not candidate:
        if popup:
            return views.jsonify({'success': False, 'error': 'Original bill was not found.'}), 404
        return views.redirect(views.url_for('test_billing', message='Original bill was not found.'))
    root_id = candidate.parent_bill_id or candidate.pk
    with transaction.atomic():
        # All additional submissions for a visit serialize on the original bill.
        root = TestBill.objects.select_for_update().get(pk=root_id)
        if not active_family(root_id).filter(pk=root.pk).exists() or not active_family(root_id).filter(pk=candidate.pk).exists():
            if popup:
                return views.jsonify({'success': False, 'error': 'Tests cannot be added to a returned bill.'}), 409
            return views.redirect(views.url_for('test_billing', message='Tests cannot be added to a returned bill.'))
        existing = list(TestBillItem.objects.filter(test_bill__in=active_family(root_id)).select_related('test_bill').order_by('id'))
        existing_ids = {item.service_id for item in existing if item.service_id}
        existing_names = {' '.join(item.test_name.split()).casefold() for item in existing}
        services = list(Service.objects.filter(type__iexact='test', is_active=1).order_by('name', 'id'))
        error = None
        selected_values = set(request.form.getlist('test_ids')) if request.method == 'POST' else set()
        if request.method == 'POST':
            try:
                submitted = request.form.getlist('test_ids')
                if not submitted or any(not str(value).isdigit() for value in submitted):
                    raise ValueError('Select at least one additional test.')
                ids = {int(value) for value in submitted}
                selected = [service for service in services if service.pk in ids]
                if len(selected) != len(ids):
                    raise ValueError('One of the selected tests is no longer available. Please review the list.')
                duplicates = [service.name for service in selected if service.pk in existing_ids or ' '.join(service.name.split()).casefold() in existing_names]
                names = [' '.join(service.name.split()).casefold() for service in selected]
                if duplicates or len(names) != len(set(names)):
                    raise ValueError('Already ordered or duplicate tests: ' + ', '.join(duplicates or [service.name for service in selected]))
                subtotal = sum((money(service.price) for service in selected), Decimal('0'))
                discount = money(request.form.get('discount_amount'))
                if discount > subtotal:
                    raise ValueError('Discount cannot exceed the additional tests total.')
                total = subtotal - discount
                received = money(request.form.get('received_amount'))
                paid = min(received, total)
                payment_method = request.form.get('payment_method', 'Cash')
                if payment_method not in ('Cash', 'Card', 'bKash', 'Nagad', 'Bank'):
                    raise ValueError('Choose a valid payment method.')
                now = views.current_timestamp_text()
                bill = TestBill.objects.create(
                    parent_bill=root, patient_id=root.patient_id,
                    invoice_no=views.generate_test_invoice_no(),
                    doctor_name=root.doctor_name, referred_by=root.referred_by,
                    sample_status='Pending', delivery_time=request.form.get('delivery_time', '').strip(),
                    subtotal=float(subtotal), discount_amount=float(discount), total_amount=float(total),
                    received_amount=float(paid), due_amount=float(total - paid), change_amount=float(received - paid),
                    payment_method=payment_method,
                    remarks=request.form.get('remarks', '').strip(),
                    created_by=views.get_current_actor()[2], created_at=now,
                )
                TestBillItem.objects.bulk_create([TestBillItem(test_bill=bill, service=service,
                    test_name=service.name, price=service.price) for service in selected])
                TestOrder.objects.bulk_create([TestOrder(patient_id=root.patient_id,
                    service=service, test_date=now) for service in selected])
                views.add_log(root.patient_id, f'Additional test bill {bill.invoice_no} linked to {root.invoice_no}')
                if popup:
                    return views.jsonify({'success': True, 'invoice_no': bill.invoice_no,
                        'print_url': views.url_for('test_bill_print', test_bill_id=bill.pk)})
                return views.redirect(views.url_for('test_bill_print', test_bill_id=bill.pk))
            except ValueError as exc:
                error = str(exc)
                if popup:
                    return views.jsonify({'success': False, 'error': error}), 400
        family = list(active_family(root_id).order_by('id'))
        return views.render_template('additional_test_billing.html', popup=popup, root=root,
            patient=root.patient, existing_tests=existing,
            tests=[{'id': service.pk, 'name': service.name, 'price': service.price,
                    'selected': str(service.pk) in selected_values,
                    'ordered': service.pk in existing_ids or ' '.join(service.name.split()).casefold() in existing_names}
                   for service in services],
            family=family, combined_due=sum(bill.due_amount for bill in family), error=error)


def group_pathology_cases(cases, orders):
    """Group only explicitly linked invoices; separate visits remain separate."""
    bills = {bill.pk: bill for bill in TestBill.objects.filter(
        pk__in=[case['bill_id'] for case in cases]).select_related('parent_bill')}
    groups = {}
    for case in cases:
        bill = bills[case['bill_id']]
        root = bill.parent_bill or bill
        key = root.pk
        if key not in groups:
            groups[key] = {**case, 'bill_id': root.pk, 'invoice_no': root.invoice_no,
                'test_count': 0, 'completed_count': 0, 'total_amount': 0, 'due_amount': 0,
                'test_names': '', 'invoices': [], 'created_at': root.created_at,
                'paid_amount': 0, 'sample_status': 'Delivered'}
        group = groups[key]
        for field in ('test_count', 'completed_count', 'total_amount', 'due_amount'):
            group[field] += case[field]
        group['test_names'] += (', ' if group['test_names'] else '') + case['test_names']
        group['invoices'].append(case['invoice_no'])
        group['paid_amount'] += case.get('paid_amount', 0)
        if case['sample_status'] == 'Pending':
            group['sample_status'] = 'Pending'
        elif case['sample_status'] != 'Delivered' and group['sample_status'] != 'Pending':
            group['sample_status'] = 'Collected'
    serials = {}
    for order in orders:
        bill = bills[order['bill_id']]
        root = bill.parent_bill or bill
        order['group_invoice'] = root.invoice_no
        order['is_additional'] = bool(bill.parent_bill_id)
        serials[root.pk] = serials.get(root.pk, 0) + 1
        order['patient_test_serial'] = serials[root.pk]
    return list(groups.values())
