"""Recover dated settlements from the legacy audit trail without guessing payment methods."""
import re
from collections import defaultdict
from decimal import Decimal
from django.db import migrations


def recover_settlements(apps, schema_editor):
    Log = apps.get_model('hospital', 'Log')
    Settlement = apps.get_model('hospital', 'DueSettlement')
    TestBill = apps.get_model('hospital', 'TestBill')
    DischargeBill = apps.get_model('hospital', 'DischargeBill')
    Return = apps.get_model('hospital', 'TestBillReturn')
    alias = schema_editor.connection.alias
    groups = defaultdict(list)
    pattern = re.compile(r'^(Test due settled|Discharge due settled): (.+) \(collected ([0-9.]+), discount ([0-9.]+)\)$')
    for log in Log.objects.using(alias).order_by('timestamp', 'pk').iterator():
        match = pattern.fullmatch(log.action or '')
        if not match or not log.timestamp:
            continue
        prefix, reference, collected, discount = match.groups()
        source = 'pathology' if prefix == 'Test due settled' else 'discharge'
        model, field = (TestBill, 'invoice_no') if source == 'pathology' else (DischargeBill, 'bill_no')
        candidates = model.objects.using(alias).filter(**{field: reference, 'patient_id': log.patient_id})
        if candidates.count() != 1:
            continue
        bill = candidates.first()
        groups[(source, bill.pk)].append((bill, log, Decimal(collected), Decimal(discount)))
    for (source, source_id), records in groups.items():
        bill = records[-1][0]
        remaining = Decimal(str(bill.due_amount or 0))
        if source == 'pathology':
            returned = Return.objects.using(alias).filter(test_bill_id=source_id).first()
            if returned:
                remaining = Decimal(str(returned.original_due_amount or 0))
        for _, log, collected, discount in reversed(records):
            Settlement.objects.using(alias).create(source=source, source_id=source_id,
                previous_due=remaining+collected+discount, collection_amount=collected,
                discount_amount=discount, remaining_due=remaining, payment_method='Unknown',
                note='Recovered from legacy audit log; payment method was not recorded.',
                collected_by=log.actor_name or '', created_at=log.timestamp)
            remaining += collected + discount


class Migration(migrations.Migration):
    dependencies = [('hospital', '0006_duesettlement')]
    operations = [migrations.RunPython(recover_settlements, migrations.RunPython.noop)]
