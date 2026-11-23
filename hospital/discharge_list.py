"""Discharged Patients List: every discharged stay with its saved discharge bill.

Searched, filtered (bill status) and paginated in SQL, so the page stays fast as the
hospital's history grows. Amounts are the bill's current values: due collections update
paid_amount / due_amount on the bill itself (transaction_workspace.collect_due).
"""
from datetime import date

from .compat import redirect, render_template, request, url_for

PAGE_SIZE = 25
STATUSES = (('all', 'All'), ('due', 'Due'), ('paid', 'Paid'), ('nobill', 'No bill'))
STATUS_SQL = {
    'due': 'dbill.id IS NOT NULL AND COALESCE(dbill.due_amount, 0) > 0',
    'paid': 'dbill.id IS NOT NULL AND COALESCE(dbill.due_amount, 0) <= 0',
    'nobill': 'dbill.id IS NULL',
}
FROM_SQL = '''
    FROM admissions a
    JOIN patients p ON a.patient_id = p.id
    LEFT JOIN doctors d ON a.doctor_id = d.id
    LEFT JOIN discharge_bills dbill ON dbill.admission_id = a.id
    WHERE a.status = 'Discharged'
'''
SEARCH_SQL = '''
    AND (
        CAST(a.id AS TEXT) LIKE ?
        OR CAST(COALESCE((SELECT master.uhid_number FROM patients master WHERE master.id = COALESCE(p.source_patient_id, p.id)), COALESCE(p.source_patient_id, p.id)) AS TEXT) LIKE ?
        OR p.name LIKE ?
        OR p.phone LIKE ?
        OR a.room_number LIKE ?
        OR dbill.bill_no LIKE ?
        OR d.name LIKE ?
    )
'''
COLUMNS = '''
    a.id, p.id, COALESCE(p.source_patient_id, p.id), p.name, p.phone, p.age,
    COALESCE(NULLIF(p.age_unit, ''), 'Y'), p.gender, p.address, a.admission_date, a.discharged_at,
    a.room_number, a.guardian_name, a.guardian_relation, COALESCE(d.name, 'Not assigned'), a.reason, a.notes,
    dbill.bill_no, dbill.discharge_date, dbill.stay_days, dbill.bed_charge, dbill.doctor_fee,
    dbill.medicine_charge, dbill.pathology_charge, dbill.service_charge, dbill.other_charge,
    dbill.total_amount, dbill.discount, dbill.gross_amount, dbill.paid_amount, dbill.due_amount,
    dbill.remarks, dbill.prepared_by, dbill.updated_at, dbill.id, dbill.payment_method
'''


def page_number(value, last_page):
    try:
        number = int(value)
    except (TypeError, ValueError):
        return 1
    return min(max(number, 1), last_page)


def days_between(start_text, end_text):
    """Inclusive stay length from stored date texts; None when either date is unreadable."""
    try:
        start, end = date.fromisoformat((start_text or '')[:10]), date.fromisoformat((end_text or '')[:10])
    except ValueError:
        return None
    return max(1, (end - start).days + 1)


def to_record(row, format_uhid):
    bill_id = row[34]
    stay_days = row[19] or days_between(row[9], row[10]) or 0
    bed_rate = float(row[20] or 0)
    due = float(row[30] or 0)
    return {
        'admission_id': row[0], 'patient_id': row[1], 'patient_uhid': row[2], 'uhid_display': format_uhid(row[2]),
        'name': row[3] or '', 'phone': row[4] or '', 'age': row[5], 'age_unit': row[6], 'gender': row[7] or '',
        'address': row[8] or '', 'admission_date': row[9], 'discharged_at': row[10], 'bed_no': row[11] or '',
        'guardian_name': row[12] or '', 'guardian_relation': row[13] or '', 'doctor_name': row[14],
        'reason': row[15] or '', 'notes': row[16] or '',
        'bill_id': bill_id, 'bill_no': row[17], 'bill_discharge_date': row[18], 'stay_days': stay_days,
        'bed_charge': bed_rate, 'bed_total': bed_rate * (row[19] or 0),
        'charges': [(label, float(value or 0)) for label, value in (
            ('Doctor fee', row[21]), ('Medicine', row[22]), ('Pathology', row[23]),
            ('Service charge', row[24]), ('Other charge', row[25]))],
        'total_amount': float(row[26] or 0), 'discount': float(row[27] or 0), 'gross_amount': float(row[28] or 0),
        'paid_amount': float(row[29] or 0), 'due_amount': due,
        'remarks': row[31] or '', 'prepared_by': row[32] or '', 'bill_updated_at': row[33],
        'payment_method': row[35] or '',
        'status': 'nobill' if not bill_id else ('due' if due > 0 else 'paid'),
        'print_url': url_for('saved_discharge_bill_print', bill_id=bill_id, return_to='list') if bill_id else None,
        'edit_url': url_for('discharge_bill', bill_id=bill_id) if bill_id else None,
    }


def discharge_patients_page():
    from .legacy_views import db, format_uhid, isadmin, isuser, normalize_uhid_search
    if not isadmin() and not isuser():
        return redirect(url_for('login'))

    query = request.args.get('q', '').strip()[:80]
    status = request.args.get('status', 'all')
    if status not in dict(STATUSES):
        status = 'all'

    search_sql, search_params = '', []
    if query:
        term = f'%{normalize_uhid_search(query)}%'
        search_sql, search_params = SEARCH_SQL, [term] * 7

    # Counts for the status filter (within the current search) and hospital-wide totals.
    counts_row = db.execute(f'''
        SELECT COUNT(*),
               SUM(CASE WHEN {STATUS_SQL['due']} THEN 1 ELSE 0 END),
               SUM(CASE WHEN {STATUS_SQL['paid']} THEN 1 ELSE 0 END),
               SUM(CASE WHEN {STATUS_SQL['nobill']} THEN 1 ELSE 0 END)
        {FROM_SQL} {search_sql}
    ''', search_params).fetchone()
    counts = dict(zip(('all', 'due', 'paid', 'nobill'), (int(value or 0) for value in counts_row)))

    totals_row = db.execute(f'''
        SELECT COUNT(*), COUNT(dbill.id), COALESCE(SUM(dbill.gross_amount), 0), COALESCE(SUM(dbill.paid_amount), 0),
               COALESCE(SUM(CASE WHEN dbill.due_amount > 0 THEN dbill.due_amount ELSE 0 END), 0),
               SUM(CASE WHEN {STATUS_SQL['due']} THEN 1 ELSE 0 END)
        {FROM_SQL}
    ''').fetchone()
    summary = {
        'patient_count': int(totals_row[0] or 0), 'bill_count': int(totals_row[1] or 0),
        'gross_total': float(totals_row[2] or 0), 'paid_total': float(totals_row[3] or 0),
        'due_total': float(totals_row[4] or 0), 'due_bills': int(totals_row[5] or 0),
    }
    summary['missing_bills'] = summary['patient_count'] - summary['bill_count']
    summary['collected_pct'] = round(summary['paid_total'] / summary['gross_total'] * 100) if summary['gross_total'] else 0

    total = counts[status]
    last_page = max(1, -(-total // PAGE_SIZE))
    page = page_number(request.args.get('page'), last_page)
    status_sql = f'AND {STATUS_SQL[status]}' if status in STATUS_SQL else ''
    rows = db.execute(f'''
        SELECT {COLUMNS}
        {FROM_SQL} {search_sql} {status_sql}
        ORDER BY datetime(COALESCE(a.discharged_at, a.created_at)) DESC, a.id DESC
        LIMIT ? OFFSET ?
    ''', search_params + [PAGE_SIZE, (page - 1) * PAGE_SIZE]).fetchall()

    def page_url(number, new_status=status):
        return url_for('discharge_patients_list', q=query or None, status=None if new_status == 'all' else new_status,
                       page=number if number > 1 else None)

    return render_template(
        'discharge_patients_list.html',
        records=[to_record(row, format_uhid) for row in rows],
        summary=summary, counts=counts, statuses=STATUSES, status=status, query=query,
        page=page, last_page=last_page, total=total, page_size=PAGE_SIZE,
        first_index=(page - 1) * PAGE_SIZE + 1 if total else 0, last_index=min(page * PAGE_SIZE, total),
        page_url=page_url,
    )
