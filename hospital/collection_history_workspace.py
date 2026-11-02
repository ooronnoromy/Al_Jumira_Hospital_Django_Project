"""Read-only payment history, with structured receipts and legacy audit fallback."""
import re
from datetime import date, timedelta
from decimal import Decimal
from collections import defaultdict
from django.core.paginator import Paginator
from .compat import request, render_template, url_for
from .models import (Patient, TestBill, TestBillReturn, DischargeBill, Admission, Doctor,
                     DoctorFeeDueCollection, DueSettlement, Log)
from .transaction_workspace import money


def collection_history_workspace():
    from .legacy_views import current_calendar_date_text, format_uhid, parse_stored_datetime
    today = date.fromisoformat(current_calendar_date_text())
    patients = Patient.objects.in_bulk()
    doctors = dict(Doctor.objects.values_list('name', 'department'))
    returned = {r.test_bill_id:r for r in TestBillReturn.objects.all()}
    settlements = defaultdict(list)
    for event in DoctorFeeDueCollection.objects.all():
        settlements[('doctor',event.patient_id)].append(event)
    for event in DueSettlement.objects.all():
        settlements[(event.source,event.source_id)].append(event)
    rows = []

    def add(kind, source_id, patient, ref, stamp, amount, method, actor, link, doctor='', department='', note='', discount=0, settlement=False):
        parsed = parse_stored_datetime(stamp)
        rows.append(dict(kind=kind, source_id=source_id, patient_id=patient.pk if patient else None,
            timestamp=stamp or '', date_label=parsed.strftime('%d %b %Y') if parsed else '-',
            time_label=parsed.strftime('%I:%M %p').lstrip('0') if parsed else '',
            uhid=format_uhid(patient.source_patient_id or patient.pk) if patient else '-',
            ticket=patient.daily_patient_id or patient.pk if patient else '-', name=patient.name if patient else '-',
            phone=patient.phone if patient else '-', doctor=doctor or '-', department=department or '-',
            ref=ref, amount=money(amount) if amount is not None else None, method=method or 'Unknown',
            actor=actor or '-', link=link, note=note or '', discount=money(discount), settlement=settlement))

    def bill(kind, obj, patient, ref, paid, method, actor, link, doctor, department):
        history = settlements[(kind,obj.pk)]
        initial = money(paid) - sum((money(e.collection_amount) for e in history), Decimal(0))
        if initial > 0:
            original_method = 'Unknown' if any((e.note or '').startswith('Recovered from legacy audit log') for e in history) else method
            add(kind,obj.pk,patient,ref,obj.created_at,initial,original_method,actor,link,doctor,department,note='Payment at billing')
        for e in history:
            add(kind,obj.pk,patient,ref,e.created_at,e.collection_amount,e.payment_method,e.collected_by,link,
                doctor,department,e.note,e.discount_amount,True)

    for p in patients.values():
        if p.doctor_paid_amount or settlements[('doctor',p.pk)]:
            bill('doctor',p,p,f'Ticket {p.daily_patient_id or p.pk}',min(money(p.doctor_paid_amount),money(p.doctor_fee)),
                p.doctor_payment_method,p.served_by,url_for('ticket_print',patient_id=p.pk),p.doctor_name,doctors.get(p.doctor_name,''))
    for b in TestBill.objects.all():
        p=patients.get(b.patient_id)
        r=returned.get(b.pk)
        paid=min(money(r.original_received_amount),money(r.original_total_amount)) if r else min(money(b.received_amount),money(b.total_amount))
        bill('pathology',b,p,b.invoice_no,paid,b.payment_method,b.created_by,
            url_for('test_bill_print',test_bill_id=b.pk),b.doctor_name,'Pathology')
    for b in DischargeBill.objects.select_related('admission__doctor'):
        p=patients.get(b.patient_id)
        doc=b.admission.doctor
        bill('discharge',b,p,b.bill_no,min(money(b.paid_amount),money(b.gross_amount)),b.payment_method,b.prepared_by,
            url_for('saved_discharge_bill_print',bill_id=b.pk),doc.name if doc else '',doc.department if doc else '')
    for a in Admission.objects.select_related('doctor').filter(admission_fee__gt=0):
        add('admission',a.pk,patients.get(a.patient_id),f'Admission #{a.pk}',a.created_at,a.admission_fee,'Cash',a.admitted_by,
            url_for('admission_form_print',admission_id=a.pk),a.doctor.name if a.doctor else '',a.doctor.department if a.doctor else '')

    # Preserve older audit-only entries, without counting structured receipts twice.
    prefixes={'Doctor fee due collected:':'doctor','Test due settled:':'pathology','Discharge due settled:':'discharge'}
    from django.db.models import Q
    logs=Log.objects.filter(Q(action__startswith='Doctor fee due collected:')|Q(action__startswith='Test due settled:')|Q(action__startswith='Discharge due settled:'))
    settlement_index=defaultdict(list)
    for row in rows:
        if row['settlement']:
            settlement_index[(row['kind'],row['patient_id'],row['ref'])].append(row)
    for log in logs:
        kind=next(kind for prefix,kind in prefixes.items() if log.action.startswith(prefix))
        parsed=parse_stored_datetime(log.timestamp)
        number=re.search(r'collected\s+([0-9]+(?:\.[0-9]+)?)',log.action,re.I)
        amount=money(number.group(1)) if number else None
        reference=log.action.split(':',1)[1].strip().split(' (')[0].split(', collected')[0]
        match=None
        for row in settlement_index[(kind,log.patient_id,reference)]:
            stamp=parse_stored_datetime(row['timestamp'])
            if parsed and stamp and abs((parsed-stamp).total_seconds())<=5 and (amount is None or row['amount']==amount):
                match=row
                break
        if match:
            match['audit']=log.action
            continue
        p=patients.get(log.patient_id)
        add(kind,None,p,reference,log.timestamp,amount,'Unknown',log.actor_name,'',
            p.doctor_name if p else '',doctors.get(p.doctor_name,'') if p else '',note=log.action,settlement=True)
        rows[-1]['audit']=log.action

    legacy=request.args.get('date','').strip()
    start_text=request.args.get('from_date',legacy)
    end_text=request.args.get('to_date',legacy)
    error=''
    try:
        start=date.fromisoformat(start_text) if start_text else None
        end=date.fromisoformat(end_text) if end_text else None
        if (start and end and start>end) or (start and start.replace(day=1)==date.min):
            raise ValueError
    except ValueError:
        start=end=today
        start_text=end_text=today.isoformat()
        error='Choose a valid date range with From Date before To Date.'
    method=request.args.get('payment','').strip()
    department=request.args.get('department','').strip()
    keyword=request.args.get('keyword','').strip()
    departments=sorted({r['department'] for r in rows if r['department']!='-'})
    def matches(row):
        return (not method or row['method'].casefold()==method.casefold()) and (not department or row['department']==department) and (not keyword or keyword.casefold() in ' '.join(str(row[k]) for k in ('uhid','ticket','name','phone','doctor','ref','actor','note')).casefold())
    relevant=[r for r in rows if matches(r)]
    filtered=[r for r in relevant if (not start or r['timestamp'][:10]>=start.isoformat()) and (not end or r['timestamp'][:10]<=end.isoformat())]
    filtered.sort(key=lambda r:(r['timestamp'],str(r['ref'])),reverse=True)
    previous_end=(start or today).replace(day=1)-timedelta(days=1)
    previous_start=previous_end.replace(day=1)
    prior=[r for r in relevant if previous_start.isoformat()<=r['timestamp'][:10]<=previous_end.isoformat()]
    cards=[]
    for label,methods,tone,icon in [('Total Collections',None,'total','fa-briefcase'),('Cash Collection',{'cash'},'cash','fa-cash-register'),('Card Collection',{'card'},'card','fa-credit-card'),('Online Collection',{'bkash','nagad','bank'},'online','fa-mobile-screen-button')]:
        def total(entries):
            return sum((r['amount'] for r in entries if r['amount'] is not None and (methods is None or r['method'].casefold() in methods)),Decimal(0))
        value,previous=total(filtered),total(prior)
        change=round((value-previous)/abs(previous)*100,1) if previous and start and end else None
        cards.append(dict(label=label,value=value,tone=tone,icon=icon,change=change,comparison_note='All dates' if not (start and end) else 'No prior data'))
    filters=dict(from_date=start_text,to_date=end_text,payment=method,department=department,keyword=keyword)
    history=Paginator(filtered,25).get_page(request.args.get('page'))
    return render_template('collection_history.html',history=history,filters=filters,cards=cards,departments=departments,error=error,
        selected_date=legacy,page_url=lambda page:url_for('collection_history',**filters,page=page))
