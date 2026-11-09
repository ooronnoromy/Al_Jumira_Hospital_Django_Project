"""Read-only profile sections built from existing patient records."""
from django.urls import reverse

from .models import DoctorPrescription, TestBillItem


def enrich_patient_profiles(records):
    by_visit = {visit['id']: record for record in records for visit in record['visits']}
    for record in records:
        record.update(prescriptions=[], test_reports=[], documents=[], transactions=[], timeline=[])
        for visit in record['visits']:
            url = reverse('ticket_print', args=[visit['id']])
            record['timeline'].append({'date': visit['created_at'], 'title': 'Patient visit', 'detail': visit['doctor_name'] or 'Registration', 'url': url})
            if visit['doctor_fee'] > 0:
                record['transactions'].append({
                    'date': visit['created_at'], 'number': str(visit['daily_patient_id'] or visit['id']),
                    'type': 'Consultation', 'total': visit['doctor_fee'],
                    'paid': visit['paid_amount'], 'due': visit['due_amount'],
                    'status': 'Due' if visit['due_amount'] > 0 else 'Paid', 'url': url,
                })
        for bill in record['test_bills']:
            url = reverse('test_bill_print', args=[bill['id']])
            record['transactions'].append({'date': bill['created_at'], 'number': bill['invoice_no'], 'type': 'Pathology', 'total': bill['total'], 'paid': bill['received'], 'due': bill['due'], 'status': 'Due' if bill['due'] > 0 else 'Paid', 'url': url})
            record['timeline'].append({'date': bill['created_at'], 'title': 'Pathology bill', 'detail': bill['invoice_no'], 'url': url})
        for bill in record.get('discharge_bills', []):
            url = reverse('saved_discharge_bill_print', args=[bill['id']]) + '?return_to=profile'
            bill['url'] = url
            record['transactions'].append({
                'date': bill['created_at'], 'number': bill['bill_no'], 'type': 'Discharge',
                'total': bill['net'], 'paid': bill['paid'], 'due': bill['due'],
                'status': 'Due' if bill['due'] > 0 else 'Paid', 'url': url,
            })
            record['timeline'].append({
                'date': bill['created_at'], 'title': 'Discharge bill',
                'detail': f"{bill['bill_no']} | Admission #{bill['admission_id']} | Tk {bill['net']:.2f}",
                'url': url,
            })
        for bill in record['service_bills']:
            record['transactions'].append({'date': bill['created_at'], 'number': str(bill['id']), 'type': 'Service', 'total': bill['total'], 'paid': None, 'due': None, 'status': 'Billed', 'url': reverse('patient_details_bill', args=[record['patient']['id']])})

    if not by_visit:
        return
    prescriptions = DoctorPrescription.objects.filter(patient_id__in=by_visit).select_related('doctor').order_by('-created_at', '-id')
    for prescription in prescriptions:
        record = by_visit[prescription.patient_id]
        url = reverse('saved_doctor_prescription', args=[prescription.pk])
        record['prescriptions'].append({'date': prescription.prescription_date, 'number': prescription.prescription_no, 'doctor': prescription.doctor.name, 'url': url})
        record['documents'].append({'date': prescription.prescription_date, 'name': prescription.prescription_no, 'type': 'Prescription', 'url': url})
        record['timeline'].append({'date': prescription.created_at, 'title': 'Prescription', 'detail': prescription.prescription_no, 'url': url})

    tests = TestBillItem.objects.filter(test_bill__patient_id__in=by_visit).select_related('test_bill', 'service').order_by('-test_bill__created_at', '-id')
    for test in tests:
        record = by_visit[test.test_bill.patient_id]
        completed = bool((test.result_value or '').strip())
        url = reverse('pathology_result_print', args=[test.pk])
        report = {'date': test.result_updated_at or test.test_bill.created_at, 'name': test.test_name, 'department': 'Pathology', 'status': 'Completed' if completed else test.test_bill.sample_status or 'Pending', 'url': url}
        record['test_reports'].append(report)
        if completed:
            record['documents'].append({'date': report['date'], 'name': test.test_name, 'type': 'Lab Report', 'url': url})

    for record in records:
        record['transactions'].sort(key=lambda row: str(row['date'] or ''), reverse=True)
        record['timeline'].sort(key=lambda row: str(row['date'] or ''), reverse=True)
        record['documents'].sort(key=lambda row: str(row['date'] or ''), reverse=True)
