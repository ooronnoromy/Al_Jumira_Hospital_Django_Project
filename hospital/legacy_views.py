from .compat import (
    render_template, request, redirect, session, url_for, send_from_directory, jsonify, get_current_request,
    check_password_hash, generate_password_hash, secure_filename, db, sqlite3,
)
from .staff_roles import STAFF_ROLE_CHOICES, STAFF_ROLE_LABELS
from django.conf import settings
from datetime import datetime, timedelta
import time
import os
import json
import math
from django.db import connection, transaction

BED_NUMBER_OPTIONS = (
    '102',
    '103',
    '104',
    '106',
    '201-A',
    '201-B',
    '202-A',
    '202-B',
    '203-A',
    '203-B',
    '205-A',
    '205-B',
)


PAGE_OPTIONS = [
    {'key': 'certificates', 'label': 'Certificates', 'endpoint': 'certificates', 'icon': 'fas fa-file-signature', 'category': 'Patients'},
    {'key': 'certificates_print', 'label': 'Certificates Print', 'endpoint': None, 'icon': 'fas fa-print', 'nav': False, 'print_for': 'certificates', 'category': 'Patients'},
    {'key': 'dashboard', 'label': 'Dashboard', 'endpoint': 'dashboard', 'icon': 'fas fa-home', 'category': 'General'},
    {'key': 'follow_up_dashboard', 'label': 'Follow Up Dashboard', 'endpoint': 'follow_up_dashboard', 'icon': 'fas fa-clipboard-list', 'category': 'General'},

    {'key': 'patients_registration', 'label': 'Patients Registration', 'endpoint': 'patients_registration', 'icon': 'fas fa-user-plus', 'category': 'Patients'},
    {'key': 'patients_info', 'label': 'Patients Profile', 'endpoint': 'patients_info', 'icon': 'fas fa-address-card', 'category': 'Patients'},
    {'key': 'patients_info_print', 'label': 'Patients Profile Print', 'endpoint': None, 'icon': 'fas fa-print', 'nav': False, 'print_for': 'patients_info', 'category': 'Patients'},
    {'key': 'patient_reports', 'label': 'Reports', 'endpoint': 'patient_reports', 'icon': 'fas fa-chart-column', 'category': 'Patients'},
    {'key': 'patient_reports_print', 'label': 'Reports Print', 'endpoint': None, 'icon': 'fas fa-print', 'nav': False, 'print_for': 'patient_reports', 'category': 'Patients'},
    {'key': 'visit_return', 'label': 'Patient Visit Return', 'endpoint': 'visit_return', 'icon': 'fas fa-rotate-left', 'category': 'Patients'},
    {'key': 'ticket_print', 'label': 'Patient Ticket Print', 'endpoint': None, 'icon': 'fas fa-ticket', 'nav': False, 'print_for': 'patients_registration', 'category': 'Patients'},

    {'key': 'doctors', 'label': 'Doctors', 'endpoint': 'doctors', 'icon': 'fas fa-user-md', 'category': 'Doctors & Duty'},
    {'key': 'add_doctor', 'label': 'Add Doctor', 'endpoint': 'add_doctor', 'icon': 'fas fa-user-doctor', 'category': 'Doctors & Duty'},
    {'key': 'edit_doctor', 'label': 'Edit Doctor', 'endpoint': None, 'icon': 'fas fa-user-pen', 'nav': False, 'category': 'Doctors & Duty'},
    {'key': 'delete_doctor', 'label': 'Delete Doctor', 'endpoint': None, 'icon': 'fas fa-user-xmark', 'nav': False, 'category': 'Doctors & Duty'},
    {'key': 'doctor_prescription', 'label': 'Doctor Prescription', 'endpoint': 'prescription_dashboard', 'icon': 'fas fa-prescription-bottle-medical', 'category': 'Doctors & Duty'},
    {'key': 'doctor_prescription_print', 'label': 'Prescription Print', 'endpoint': None, 'icon': 'fas fa-print', 'nav': False, 'print_for': 'doctor_prescription', 'category': 'Doctors & Duty'},
    {'key': 'doctor_prescription_list', 'label': 'Prescription List', 'endpoint': 'prescription_patients', 'icon': 'fas fa-list', 'category': 'Doctors & Duty'},
    {'key': 'patients_serial', 'label': 'Patients Serial', 'endpoint': 'patients_serial', 'icon': 'fas fa-tv', 'category': 'Doctors & Duty'},
    {'key': 'hospital_advertisement', 'label': 'Hospital Advertisement', 'endpoint': 'hospital_advertisement', 'icon': 'fas fa-bullhorn', 'category': 'Doctors & Duty'},
    {'key': 'duty_management', 'label': 'Doctor and Nurse Duty', 'endpoint': 'duty_management', 'icon': 'fas fa-clipboard-check', 'category': 'Doctors & Duty'},
    {'key': 'duty_management_dashboard', 'label': 'Duty Management Dashboard', 'endpoint': 'duty_management_dashboard', 'icon': 'fas fa-chart-column', 'category': 'Doctors & Duty'},
    {'key': 'duty_management_dashboard_print', 'label': 'Duty Dashboard Print', 'endpoint': None, 'icon': 'fas fa-print', 'nav': False, 'print_for': 'duty_management_dashboard', 'category': 'Doctors & Duty'},

    {'key': 'admissions', 'label': 'Patient Admission', 'endpoint': 'admissions', 'icon': 'fas fa-file-medical', 'category': 'Admission'},
    {'key': 'inpatient_dashboard', 'label': 'Admitted Patients', 'endpoint': 'inpatient_dashboard', 'icon': 'fas fa-hospital-user', 'category': 'Admission'},
    {'key': 'inpatient_dashboard_print', 'label': 'Admitted Patients Print', 'endpoint': None, 'icon': 'fas fa-print', 'nav': False, 'print_for': 'inpatient_dashboard', 'category': 'Admission'},
    {'key': 'admission_form_print', 'label': 'Admission Form Print', 'endpoint': None, 'icon': 'fas fa-print', 'nav': False, 'print_for': 'admissions', 'category': 'Admission'},
    {'key': 'concern_paper', 'label': 'Concern Paper', 'endpoint': None, 'icon': 'fas fa-file-signature', 'nav': False, 'category': 'Admission'},
    {'key': 'discharge_bill', 'label': 'Discharge Bill', 'endpoint': 'discharge_bill', 'icon': 'fas fa-file-invoice-dollar', 'category': 'Admission'},
    {'key': 'discharge_bill_print', 'label': 'Discharge Bill Print', 'endpoint': None, 'icon': 'fas fa-print', 'nav': False, 'print_for': 'discharge_bill', 'category': 'Admission'},
    {'key': 'discharge_patients_list', 'label': 'Discharged Patients List', 'endpoint': 'discharge_patients_list', 'icon': 'fas fa-clipboard-list', 'category': 'Admission'},
    {'key': 'bed_board', 'label': 'Bed Board', 'endpoint': 'bed_board', 'icon': 'fas fa-bed', 'category': 'Admission'},

    {'key': 'pathology_dashboard', 'label': 'Pathology Dashboard', 'endpoint': 'pathology_dashboard', 'icon': 'fas fa-microscope', 'category': 'Pathology & Tests'},
    {'key': 'pathology_result_print', 'label': 'Pathology Result Print', 'endpoint': None, 'icon': 'fas fa-print', 'nav': False, 'print_for': 'pathology_dashboard', 'category': 'Pathology & Tests'},
    {'key': 'test_billing', 'label': 'Test Billing', 'endpoint': 'test_billing', 'icon': 'fas fa-file-medical-alt', 'category': 'Pathology & Tests'},
    {'key': 'sample_collect', 'label': 'Sample Collect', 'endpoint': 'sample_collect', 'icon': 'fas fa-vial', 'category': 'Pathology & Tests'},
    {'key': 'test_bill_print', 'label': 'Test Bill Print', 'endpoint': None, 'icon': 'fas fa-print', 'nav': False, 'print_for': 'test_billing', 'category': 'Pathology & Tests'},
    {'key': 'test_return', 'label': 'Test Return', 'endpoint': 'test_return', 'icon': 'fas fa-rotate-left', 'category': 'Pathology & Tests'},
    {'key': 'tests', 'label': 'View Tests', 'endpoint': 'tests', 'icon': 'fas fa-vial', 'category': 'Pathology & Tests'},
    {'key': 'test_due_collection', 'label': 'Test Due Collection', 'endpoint': 'test_due_collection', 'icon': 'fas fa-hand-holding-dollar', 'category': 'Pathology & Tests'},

    {'key': 'medicine_stock_dashboard', 'label': 'Medicine Stock', 'endpoint': 'medicine_stock_dashboard', 'icon': 'fas fa-boxes-stacked', 'category': 'Medicine'},
    {'key': 'medicine_sales', 'label': 'Medicine Sales', 'endpoint': 'medicine_sales', 'icon': 'fas fa-pills', 'category': 'Medicine'},
    {'key': 'medicine_sales_print', 'label': 'Medicine Sales Print', 'endpoint': None, 'icon': 'fas fa-print', 'nav': False, 'print_for': 'medicine_sales', 'category': 'Medicine'},
    {'key': 'medicine_sales_list', 'label': 'Medicine Sales List', 'endpoint': 'medicine_sales_list', 'icon': 'fas fa-calendar-days', 'category': 'Medicine'},
    {'key': 'medicine_sales_list_print', 'label': 'Medicine Sales List Print', 'endpoint': None, 'icon': 'fas fa-print', 'nav': False, 'print_for': 'medicine_sales_list', 'category': 'Medicine'},
    {'key': 'medicine_monthly_report', 'label': 'Medicine Monthly Report', 'endpoint': 'medicine_monthly_report', 'icon': 'fas fa-chart-column', 'category': 'Medicine'},
    {'key': 'medicine_monthly_report_print', 'label': 'Medicine Monthly Report Print', 'endpoint': None, 'icon': 'fas fa-print', 'nav': False, 'print_for': 'medicine_monthly_report', 'category': 'Medicine'},
    {'key': 'medicine_return', 'label': 'Medicine Return', 'endpoint': 'medicine_return', 'icon': 'fas fa-rotate-left', 'category': 'Medicine'},
    {'key': 'medicine_payments', 'label': 'Medicine Payments', 'endpoint': 'medicine_payments', 'icon': 'fas fa-money-check-dollar', 'category': 'Medicine'},

    {'key': 'hr_reports', 'label': 'HR Reports', 'endpoint': 'hr_reports', 'icon': 'fas fa-chart-column', 'category': 'Accounts'},
    {'key': 'daily_expenses', 'label': 'Daily Expenses', 'endpoint': 'daily_expenses', 'icon': 'fas fa-wallet', 'category': 'Accounts'},
    {'key': 'daily_expenses_print', 'label': 'Daily Expenses Print', 'endpoint': 'daily_expenses_print', 'icon': 'fas fa-print', 'nav': False, 'print_for': 'daily_expenses', 'category': 'Accounts'},
    {'key': 'due_collection', 'label': 'Due Collection', 'endpoint': 'due_collection_hub', 'icon': 'fas fa-hand-holding-dollar', 'category': 'Accounts'},
    {'key': 'all_transation', 'label': 'All Transactions', 'endpoint': 'all_transation', 'icon': 'fas fa-chart-pie', 'category': 'Accounts'},
    {'key': 'all_transation_print', 'label': 'All Transactions Print', 'endpoint': 'all_transation_print', 'icon': 'fas fa-print', 'nav': False, 'print_for': 'all_transation', 'category': 'Accounts'},

    {'key': 'services', 'label': 'Service Catalog', 'endpoint': 'services', 'icon': 'fas fa-procedures', 'category': 'Services'},
    {'key': 'add_service', 'label': 'Add Service', 'endpoint': 'add_service', 'icon': 'fas fa-plus', 'category': 'Services'},
    {'key': 'edit_service', 'label': 'Edit Service', 'endpoint': None, 'icon': 'fas fa-pen', 'nav': False, 'category': 'Services'},
]
DASHBOARD_NAV_KEYS = (
    'dashboard',
    'patients_registration',
    'patient_reports',
    'doctors',
    'doctor_prescription',
    'patients_serial',
    'duty_management',
    'admissions',
    'inpatient_dashboard',
    'pathology_dashboard',
    'test_billing',
    'tests',
    'medicine_sales',
    'daily_expenses',
    'due_collection',
    'all_transation',
    'medicine_stock_dashboard',
)
PAGE_KEYS = [page['key'] for page in PAGE_OPTIONS]
PAGE_BY_KEY = {page['key']: page for page in PAGE_OPTIONS}
PERMISSION_GROUPS = []
for permission_page in PAGE_OPTIONS:
    permission_category = permission_page.get('category', 'Other')
    permission_group = next((group for group in PERMISSION_GROUPS if group['name'] == permission_category), None)
    if permission_group is None:
        permission_group = {'name': permission_category, 'pages': []}
        PERMISSION_GROUPS.append(permission_group)
    permission_group['pages'].append(permission_page)
PRINT_PERMISSION_FOR = {page['print_for']: page for page in PAGE_OPTIONS if page.get('print_for')}
PRINT_PERMISSION_KEYS = frozenset(page['key'] for page in PRINT_PERMISSION_FOR.values())
for permission_group in PERMISSION_GROUPS:
    # One row per page: the page grant plus its separate print grant (when the page prints).
    permission_group['rows'] = [
        {'page': page, 'print': PRINT_PERMISSION_FOR.get(page['key'])}
        for page in permission_group['pages'] if page['key'] not in PRINT_PERMISSION_KEYS
    ]

PRINT_ENDPOINTS = frozenset({
    'certificate_print',
    'ticket_print', 'doctor_prescription_print', 'admission_form_print', 'pathology_result_print',
    'test_bill_print', 'medicine_sales_print', 'daily_expenses_print', 'all_transation_print',
    'patient_reports_print', 'patient_visits_print', 'patient_pathology_print',
    'discharge_bill_print', 'saved_discharge_bill_print', 'medicine_sales_list_print',
})
BED_BOARD_PAGES = ('bed_board', 'admissions', 'inpatient_dashboard')
ENDPOINT_PERMISSIONS = {
    'prescription_test_options': ('doctor_prescription',),
    'certificates': ('certificates',),
    'certificate_detail': ('certificates',),
    'certificate_demo': ('certificates',),
    'certificate_print': ('certificates_print',),
    'medicine_dashboard': ('medicine_stock_dashboard', 'medicine_sales', 'medicine_sales_list', 'medicine_monthly_report', 'medicine_return', 'medicine_payments'),
    'medicine_payments': ('medicine_payments',),
    'edit_medicine_purchase': ('medicine_payments',),
    'edit_supplier_payment': ('medicine_payments',),
    'hr_reports': ('hr_reports',),
    'accounts_dashboard': ('due_collection', 'daily_expenses', 'all_transation', 'test_due_collection', 'hr_reports'),
    'collection_history': ('due_collection',),
    'dashboard': ('dashboard',),
    'due_collection_hub': ('due_collection',),
    'doctor_fee_due_collection': ('due_collection',),
    'collect_doctor_fee_due': ('due_collection',),
    'admin_portal': ('admin_portal',),
    'pathology_print_settings': ('admin_portal',),
    'service_usage_report': ('admin_portal',),
    'follow_up_dashboard': ('follow_up_dashboard',),
    'register': ('register',),
    'registered_users': ('registered_users',),
    'update_account': ('registered_users',),
    'logs': ('logs',),
    'patients_registration': ('patients_registration',),
    'patient_reports': ('patient_reports',),
    'patient_reports_print': ('patient_reports_print',),
    'patients_info': ('patients_info',),
    'edit_patient_profile': ('patients_info',),
    'patient_details_bill': ('patient_reports',),
    'patient_visits_print': ('patient_reports_print',),
    'patient_pathology_print': ('patient_reports_print',),
    'visit_return': ('visit_return',),
    'patient': ('patients_registration',),
    'add_patient': ('patients_registration',),
    'delete_patient': ('patients_registration',),
    'search_registered_patient': ('patients_registration',),
    'search_care_appointments': ('patients_registration',),
    'ticket_print': ('ticket_print',),
    'tickets': ('patients_registration',),
    'doctors': ('doctors',),
    'prescription_dashboard': ('doctor_prescription', 'doctor_prescription_list'),
    'prescription_patients': ('doctor_prescription', 'doctor_prescription_list'),
    'patient_prescription_page': ('doctor_prescription', 'doctor_prescription_list'),
    'doctor_prescription': ('doctor_prescription',),
    'saved_doctor_prescription': ('doctor_prescription', 'doctor_prescription_list'),
    'doctor_prescription_print': ('doctor_prescription_print',),
    'doctor_prescription_list': ('doctor_prescription_list',),
    'save_doctor_prescription_draft': ('doctor_prescription',),
    'get_doctor_prescription_draft': ('doctor_prescription',),
    'today_doctor_prescriptions': ('doctor_prescription',),
    'prescription_medicines': ('doctor_prescription',),
    'prescription_doctor_sign': ('doctor_prescription',),
    'save_prescription_doctor_sign': ('doctor_prescription',),
    'remove_prescription_doctor_sign': ('doctor_prescription',),
    'save_prescription_medicine': ('doctor_prescription',),
    'import_prescription_medicines': ('doctor_prescription',),
    'toggle_prescription_medicine': ('doctor_prescription',),
    'prescription_medicine_options': ('doctor_prescription',),
    'save_doctor_prescription': ('doctor_prescription',),
    'create_prescription_patient': ('doctor_prescription',),
    'search_prescription_patients': ('doctor_prescription',),
    'prescription_patient_history': ('doctor_prescription',),
    'prescription_shortcuts': ('doctor_prescription',),
    'save_prescription_shortcut': ('doctor_prescription',),
    'delete_prescription_shortcut': ('doctor_prescription',),
    'use_prescription_shortcut': ('doctor_prescription',),
    'patients_serial': ('patients_serial',),
    'patients_serial_status': ('patients_serial', 'doctor_prescription'),
    'hospital_advertisement': ('hospital_advertisement',),
    'upload_hospital_advertisement': ('hospital_advertisement',),
    'advance_patient_serial': ('doctor_prescription',),
    'duty_management': ('duty_management',),
    'duty_management_dashboard': ('duty_management_dashboard',),
    'add_doctor': ('add_doctor',),
    'edit_doctor': ('edit_doctor',),
    'delete_doctor': ('delete_doctor',),
    'admissions': ('admissions',),
    'inpatient_dashboard': ('inpatient_dashboard', 'admissions'),
    'inpatient_patient_workspace': ('inpatient_dashboard', 'admissions'),
    'add_inpatient_round': ('inpatient_dashboard', 'admissions'),
    'add_inpatient_medication': ('inpatient_dashboard', 'admissions'),
    'add_inpatient_test': ('inpatient_dashboard', 'admissions'),
    'admission_details': ('admissions',),
    'search_old_admitted_patient': ('admissions',),
    'admission_form_print': ('admission_form_print',),
    'concern_paper': ('concern_paper',),
    'discharge_bill': ('discharge_bill',),
    'discharge_bill_print': ('discharge_bill_print',),
    'discharge_due_collection': ('discharge_bill', 'due_collection'),
    'discharge_due_details': ('discharge_bill', 'due_collection'),
    'collect_discharge_due': ('discharge_bill', 'due_collection'),
    'saved_discharge_bill_print': ('discharge_bill_print',),
    'discharge_patients_list': ('discharge_patients_list',),
    # Admission staff already see the beds on the admission form, so they get the board too.
    'bed_board': BED_BOARD_PAGES,
    'bed_board_action': BED_BOARD_PAGES,
    'bed_setup': BED_BOARD_PAGES,
    'discharge_admission': ('admissions',),
    'pathology_dashboard': ('pathology_dashboard',),
    'sample_collect': ('sample_collect',),
    'collect_pathology_sample': ('sample_collect',),
    'update_pathology_status': ('pathology_dashboard',),
    'save_pathology_result': ('pathology_dashboard',),
    'pathology_result_print': ('pathology_result_print', 'patient_reports_print'),
    'test_billing': ('test_billing',),
    'patient_prescribed_tests': ('test_billing',),
    'test_bill_details': ('test_billing',),
    'test_bill_print': ('test_bill_print',),
    'test_return': ('test_return',),
    'due': ('test_due_collection', 'due_collection'),
    'test_due_collection': ('test_due_collection', 'due_collection'),
    'test_due_details': ('test_due_collection', 'due_collection'),
    'collect_test_due': ('test_due_collection', 'due_collection'),
    'tests': ('tests',),
    'medicine_stock_dashboard': ('medicine_stock_dashboard',),
    'edit_medicine_transaction': ('medicine_stock_dashboard',),
    'delete_medicine_transaction': ('medicine_stock_dashboard',),
    'delete_medicine_balance': ('medicine_stock_dashboard',),
    'medicine_sales': ('medicine_sales',),
    'save_medicine_sale': ('medicine_sales',),
    'daily_expenses': ('daily_expenses',),
    'daily_expenses_print': ('daily_expenses_print',),
    'all_transation': ('all_transation',),
    'today_due_collections': ('all_transation',),
    'all_transation_print': ('all_transation_print',),
    'delete_daily_expense': ('daily_expenses',),
    'medicine_sales_print': ('medicine_sales_print',),
    'medicine_sales_list': ('medicine_sales_list',),
    'medicine_sales_list_print': ('medicine_sales_list_print',),
    'medicine_monthly_report': ('medicine_monthly_report',),
    'medicine_return': ('medicine_return',),
    'medicine_stock_movements': ('medicine_stock_dashboard',),
    'delete_medicine_monthly_day_sales': ('medicine_monthly_report',),
    'delete_medicine_monthly_product_sales': ('medicine_monthly_report',),
    'delete_medicine_sale': ('medicine_sales_list',),
    'services': ('services',),
    'add_service': ('add_service',),
    'edit_service': ('edit_service',),
    'delete_service': ('services',),
}

APP_TIME_OFFSET = timedelta(hours=6)


def current_app_datetime():
    """Return the hospital-local current time used by SQLite '+6 hours' timestamps."""
    return datetime.utcnow() + APP_TIME_OFFSET


def current_timestamp_text():
    return current_app_datetime().strftime('%Y-%m-%d %H:%M:%S')


def current_calendar_date_text():
    return current_app_datetime().strftime('%Y-%m-%d')


def current_admission_date_text(now=None):
    """Use the next calendar date for admissions created from 12:00 PM onward."""
    admission_datetime = now or current_app_datetime()
    if admission_datetime.hour >= 12:
        admission_datetime += timedelta(days=1)
    return admission_datetime.strftime('%Y-%m-%d')


def current_calendar_month_text():
    return current_app_datetime().strftime('%Y-%m')


def current_invoice_date_code():
    return current_app_datetime().strftime('%y%m%d')


def _current_session_user_id():
    user_id = session.get('user_id')
    if user_id in (None, ''):
        return None
    if isinstance(user_id, (int, str)):
        return user_id
    return None


def _current_account_rows():
    """Read the current identity once per request, never across requests."""
    user_id = _current_session_user_id()
    if not user_id:
        return None, None
    current_request = get_current_request()
    key = (user_id, session.get('role'))
    cached = getattr(current_request, '_hms_account_rows', None)
    if cached is not None and cached[0] == key:
        return cached[1]
    admin_row = user_row = None
    if key[1] != 'user':
        admin_row = db.execute('SELECT * FROM admins WHERE id = ?', (user_id,)).fetchone()
    if key[1] != 'admin':
        # staff_role is appended (existing positional indexes are unchanged) so
        # workspace_account_role() does not need a second users query.
        user_row = db.execute('SELECT *, staff_role FROM users WHERE id = ?', (user_id,)).fetchone()
    rows = (admin_row, user_row)
    current_request._hms_account_rows = (key, rows)
    return rows


def isadmin():
    if session.get('role') == 'user':
        return False
    admin_row, _ = _current_account_rows()
    return bool(admin_row and admin_row[0] == _current_session_user_id())


def isuser():
    if session.get('role') == 'admin':
        return False
    _, user_row = _current_account_rows()
    return bool(user_row and user_row[0] == _current_session_user_id())


def get_user_page_keys(user_id=None):
    """Resolve grants once per user per request, with no shared permission cache."""
    user_id = user_id if user_id is not None else session.get('user_id')
    if not user_id:
        return []
    current_request = get_current_request()
    cache = getattr(current_request, '_hms_page_keys', None)
    if cache is None:
        cache = current_request._hms_page_keys = {}
    if user_id not in cache:
        rows = db.execute('SELECT page_key FROM user_permissions WHERE user_id = ? ORDER BY id ASC', (user_id,)).fetchall()
        cache[user_id] = tuple(row[0] for row in rows if row[0] in PAGE_BY_KEY)
    return list(cache[user_id])


def get_user_pages(user_id=None):
    """Return the page metadata assigned to a regular user."""
    assigned_keys = set(get_user_page_keys(user_id))
    return [page for page in PAGE_OPTIONS if page['key'] in assigned_keys]

def get_direct_nav_pages(pages, include_admin_only=True):
    """Return pages that can be opened directly from a menu."""
    return [
        page for page in pages
        if page.get('endpoint') and page.get('nav', True)
        and (include_admin_only or not page.get('admin_only'))
    ]

def set_user_page_permissions(user_id, page_keys):
    """Replace a regular user's page permissions."""
    clean_keys = [page_key for page_key in page_keys if page_key in PAGE_BY_KEY]
    get_current_request()._hms_page_keys = {}
    db.execute('DELETE FROM user_permissions WHERE user_id = ?', (user_id,))
    for page_key in clean_keys:
        db.execute(
            'INSERT OR IGNORE INTO user_permissions (user_id, page_key) VALUES (?, ?)',
            (user_id, page_key)
        )

def user_has_any_page(page_keys, user_id=None):
    """Check whether a regular user has at least one requested page key."""
    assigned_keys = set(get_user_page_keys(user_id))
    return any(page_key in assigned_keys for page_key in page_keys)

def can_access_page(page_key):
    """Template helper for hiding links the signed-in account cannot open."""
    if page_key == 'medicine':
        from .navigation import MEDICINE_ITEMS
        return any(can_access_page(item[0]) for item in MEDICINE_ITEMS)
    if page_key == 'bed_board':
        return any(isadmin() or (isuser() and user_has_any_page((key,))) for key in BED_BOARD_PAGES)
    if page_key == 'accounts':
        return any(can_access_page(key) for key in ('due_collection', 'daily_expenses', 'all_transation', 'test_due_collection', 'hr_reports'))
    if isadmin():
        return True
    if not isuser():
        return False
    return user_has_any_page((page_key,))

def get_first_allowed_page(user_id=None):
    """Return the first assigned page for a user, or None when no access is set."""
    pages = get_direct_nav_pages(get_user_pages(user_id), include_admin_only=False)
    return pages[0] if pages else None

def workspace_account_name():
    admin_row, user_row = _current_account_rows()
    account = admin_row or user_row
    return account[1] if account else 'Workspace'


def workspace_account_role():
    if isadmin():
        return 'Administrator'
    _, staff = _current_account_rows()
    if not staff:
        return 'Staff / User'
    return STAFF_ROLE_LABELS.get(staff[-1], 'Staff / User')


def inject_permission_helpers():
    from .navigation import SIDEBAR_ITEMS, MEDICINE_ITEMS, active_endpoint, patient_area, accounts_area, medicine_area, embedded_content
    return {
        'workspace_sidebar_items': SIDEBAR_ITEMS,
        'workspace_active_endpoint': active_endpoint,
        'workspace_patient_area': patient_area,
        'workspace_accounts_area': accounts_area,
        'workspace_medicine_area': medicine_area,
        'medicine_items': MEDICINE_ITEMS,
        'workspace_embedded': embedded_content,
        'staff_role_options': STAFF_ROLE_CHOICES,
        'staff_role_labels': STAFF_ROLE_LABELS,
        'workspace_account_role': workspace_account_role,
        'page_options': PAGE_OPTIONS,
        'permission_groups': PERMISSION_GROUPS,
        'can_access_page': can_access_page,
        'format_uhid': format_uhid,
        'format_date_display': format_date_display,
        'format_invoice_date': format_invoice_date,
        'format_month_display': format_month_display,
        'workspace_account_name': workspace_account_name,
    }

def enforce_user_page_permissions():
    """Enforce page-level permissions for regular users."""
    if request.endpoint in (None, 'login', 'logout', 'assets', 'static'):
        return None
    if isadmin() or not isuser():
        return None

    required_page_keys = ENDPOINT_PERMISSIONS.get(request.endpoint)
    if not required_page_keys or user_has_any_page(required_page_keys):
        return None

    if request.is_json or request.headers.get('X-Requested-With') == 'XMLHttpRequest':
        return jsonify({'success': False, 'error': 'You do not have permission to open this page.'}), 403

    if request.endpoint in PRINT_ENDPOINTS:
        return print_access_denied()

    first_allowed_page = get_first_allowed_page()
    if first_allowed_page:
        return redirect(url_for(first_allowed_page['endpoint']))
    session.clear()
    return redirect(url_for('login'))

def print_access_denied():
    """Explain a blocked print instead of silently redirecting (print pages open in new tabs)."""
    from django.http import HttpResponse
    return HttpResponse(
        '<!DOCTYPE html><html lang="en"><head><meta charset="UTF-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1.0"><title>Print access required</title>'
        '<style>body{margin:0;min-height:100vh;display:grid;place-items:center;background:#f5f9ff;'
        'font-family:Inter,"Segoe UI",Arial,sans-serif;color:#10386f}main{max-width:420px;margin:16px;padding:32px;'
        'text-align:center;background:#fff;border:1px solid #e2ebf8;border-top:4px solid #ed0731;border-radius:16px;'
        'box-shadow:0 14px 34px #123e7818}h1{margin:0 0 8px;font-size:20px}p{margin:0;color:#63779d;font-size:14px;'
        'line-height:1.6}@media print{main{display:none}}</style></head><body><main role="alert">'
        '<h1>Print access required</h1><p>Your account can open this page but is not allowed to print it. '
        'Ask an administrator to turn on print access for you.</p></main></body></html>',
        status=403,
    )


def get_current_actor():
    """Return the current actor id, role, and display name for audit logs."""
    user_id = session.get('user_id')

    session_role = session.get('role')
    if session_role == 'user':
        user_checker = db.execute('SELECT username FROM users WHERE id=?', (user_id,)).fetchone()
        return user_id, 'user', user_checker[0] if user_checker else 'Unknown user'

    admin_checker = db.execute('SELECT username FROM admins WHERE id=?', (user_id,)).fetchone()
    if admin_checker:
        return user_id, 'admin', admin_checker[0]

    user_checker = db.execute('SELECT username FROM users WHERE id=?', (user_id,)).fetchone()
    if user_checker:
        return user_id, 'user', user_checker[0]

    return user_id, 'user', 'Unknown user'


def amount_to_words(amount):
    """Convert a Taka amount into simple uppercase English words."""
    try:
        amount = int(round(float(amount or 0)))
    except (TypeError, ValueError, OverflowError):
        amount = 0

    if amount == 0:
        return 'ZERO'
    if amount < 0:
        # Negative indexes would silently pick wrong words (or raise) below.
        return 'MINUS ' + amount_to_words(-amount)

    ones = [
        '', 'One', 'Two', 'Three', 'Four', 'Five', 'Six', 'Seven', 'Eight',
        'Nine', 'Ten', 'Eleven', 'Twelve', 'Thirteen', 'Fourteen', 'Fifteen',
        'Sixteen', 'Seventeen', 'Eighteen', 'Nineteen'
    ]
    tens = [
        '', '', 'Twenty', 'Thirty', 'Forty', 'Fifty', 'Sixty', 'Seventy',
        'Eighty', 'Ninety'
    ]

    def under_hundred(number):
        if number < 20:
            return ones[number]
        return (tens[number // 10] + ' ' + ones[number % 10]).strip()

    def under_thousand(number):
        if number < 100:
            return under_hundred(number)
        return (ones[number // 100] + ' Hundred ' + under_hundred(number % 100)).strip()

    parts = []
    if amount >= 10000000:
        # Crores can exceed 999, so word them recursively (e.g. 1,200 Crore).
        parts.append(amount_to_words(amount // 10000000).title() + ' Crore')
        amount %= 10000000
    for value, label in ((100000, 'Lakh'), (1000, 'Thousand')):
        if amount >= value:
            parts.append(under_thousand(amount // value) + ' ' + label)
            amount %= value
    if amount:
        parts.append(under_thousand(amount))

    return ' '.join(parts).upper()


def parse_stored_datetime(value):
    """Parse common stored date/time strings without changing database storage."""
    if not value:
        return None

    text_value = str(value).strip()
    for date_format in (
        '%Y-%m-%d %H:%M:%S',
        '%Y-%m-%dT%H:%M:%S',
        '%Y-%m-%d %H:%M:%S.%f',
        '%Y-%m-%dT%H:%M:%S.%f',
        '%Y-%m-%d %H:%M',
        '%Y-%m-%dT%H:%M',
        '%Y-%m-%d',
    ):
        try:
            return datetime.strptime(text_value, date_format)
        except ValueError:
            continue

    return None


def has_time_component(value):
    text_value = str(value or '').strip()
    return ' ' in text_value or 'T' in text_value


def format_date_part(date_value):
    return date_value.strftime('%d %B %Y').lstrip('0')


def format_time_part(date_value):
    return date_value.strftime('%I:%M %p').lstrip('0')


def format_invoice_datetime(value):
    """Format stored ISO-like dates as 11 July 2026 03:25 PM for printable invoices."""
    date_value = parse_stored_datetime(value)
    if not date_value:
        return '-' if not value else str(value).strip()

    if has_time_component(value):
        return f"{format_date_part(date_value)} {format_time_part(date_value)}"
    return format_date_part(date_value)

def format_invoice_date(value):
    """Format stored ISO-like dates as 11 July 2026 without time."""
    date_value = parse_stored_datetime(value)
    if not date_value:
        return '-' if not value else str(value).strip()
    return format_date_part(date_value)

def format_date_display(value):
    """Format date text as 11 July 2026, preserving 12-hour time when present."""
    return format_invoice_datetime(value)


def format_uhid(value):
    """Translate internal patient/visit IDs to the permanent hospital UHID."""
    if value is None or str(value).strip() == '':
        return '-'

    text_value = str(value).strip()
    if text_value.upper().startswith('AJH'):
        return f"AJH{text_value[3:].strip()}"
    if text_value.isdigit():
        from .patient_identity import identity_map
        text_value = str(identity_map().get(int(text_value), int(text_value)))
    return f"AJH{text_value}"


def next_patient_record_id():
    """Next internal visit row ID. Call while holding the registration lock."""
    row = db.execute('SELECT COALESCE(MAX(id), 0) + 1 FROM patients').fetchone()
    return int(row[0])


def sync_patient_id_sequence():
    """Keep the id sequence at the highest id so other inserts never collide."""
    if connection.vendor == 'postgresql':
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT setval(pg_get_serial_sequence('patients', 'id'), "
                "GREATEST((SELECT COALESCE(MAX(id), 0) FROM patients), 1))"
            )


def normalize_uhid_search(value):
    """Strip the public AJH prefix for numeric UHID searches."""
    text_value = str(value or '').strip()
    if text_value.upper().startswith('AJH') and text_value[3:].strip().isdigit():
        return text_value[3:].strip()
    return text_value


def format_month_display(value):
    """Format a YYYY-MM or ISO-like date value as July 2026."""
    if not value:
        return '-'

    text_value = str(value).strip()
    for date_format in ('%Y-%m', '%Y-%m-%d', '%Y-%m-%d %H:%M:%S', '%Y-%m-%dT%H:%M:%S'):
        try:
            return datetime.strptime(text_value, date_format).strftime('%B %Y')
        except ValueError:
            continue

    return text_value


def add_log(patient_id, action, actor=None):
    user_id_db, role, actor_name = actor or get_current_actor()

    db.execute('''
        INSERT INTO logs (user_id, role, actor_name, patient_id, action, timestamp)
        VALUES (?, ?, ?, ?, ?, datetime('now', '+6 hours'))
    ''', (user_id_db, role, actor_name, patient_id, action))
    db.commit()


def add_system_log(action, patient_id=None, actor=None):
    """Record an admin/user activity in the existing logs table."""
    add_log(patient_id, action, actor)


def is_medicine_return_stock_note(note):
    """Return stock transactions restore balance but should not count as purchase stock-in."""
    return str(note or '').strip().lower().startswith('returned on ')


def get_medicine_balance_rows(search_query='', positive_only=False, limit=None):
    """Return medicine stock balances using one calculation for stock and sales screens."""
    transaction_rows = db.execute(
        '''
        SELECT id, medicine_name, batch_no, unit_type, transaction_type, quantity, price, transaction_date, note, created_by, created_at
        FROM medicine_transactions
        ORDER BY transaction_date ASC, id ASC
        '''
    ).fetchall()

    summary = {}
    for row in transaction_rows:
        medicine_name = row[1]
        batch_no = row[2] or 'General'
        unit_type = row[3] or 'strip'
        summary_key = (medicine_name, batch_no, unit_type)
        medicine_summary = summary.setdefault(summary_key, {
            'medicine_name': medicine_name,
            'batch_no': batch_no,
            'unit_type': unit_type,
            'stock_in': 0,
            'return_in': 0,
            'stock_out': 0,
            'balance': 0,
            'latest_price': row[6],
            'latest_date': row[7],
        })

        if row[4] == 'in':
            if is_medicine_return_stock_note(row[8]):
                medicine_summary['return_in'] += row[5]
            else:
                medicine_summary['stock_in'] += row[5]
            medicine_summary['balance'] += row[5]
        else:
            medicine_summary['stock_out'] += row[5]
            medicine_summary['balance'] -= row[5]

        medicine_summary['latest_price'] = row[6]
        medicine_summary['latest_date'] = row[7]

    from .models import MedicinePurchase
    purchases = {}
    for purchase in MedicinePurchase.objects.select_related('supplier', 'stock_entry').order_by('stock_entry__transaction_date', 'pk'):
        entry = purchase.stock_entry
        purchases[(entry.medicine_name, entry.batch_no, entry.unit_type)] = purchase
    summary_rows = list(summary.values())
    for row in summary_rows:
        purchase = purchases.get((row['medicine_name'], row['batch_no'], row['unit_type']))
        row.update(supplier=purchase.supplier.name if purchase else '',
                   strips_per_box=purchase.strips_per_box if purchase else 1,
                   strip_price=purchase.stock_entry.price if purchase else row['latest_price'],
                   box_price=float(purchase.box_price) if purchase else row['latest_price'])
    if search_query:
        search_text = search_query.lower()
        summary_rows = [
            row for row in summary_rows
            if search_text in row['medicine_name'].lower() or search_text in row['batch_no'].lower()
        ]
    if positive_only:
        summary_rows = [row for row in summary_rows if row['balance'] > 0]

    summary_rows.sort(key=lambda row: (row['medicine_name'].lower(), row['batch_no'].lower(), row['unit_type'].lower()))
    if limit is not None:
        summary_rows = summary_rows[:limit]
    return summary_rows


def validate_staff_page_permissions(page_keys, allow_empty=False):
    """Require real page grants and a page the employee can open after login."""
    clean_keys = list(dict.fromkeys(page_keys))
    if not clean_keys and allow_empty:
        return []
    if not clean_keys or any(key not in PAGE_BY_KEY for key in clean_keys):
        raise ValueError('Please choose at least one valid page this staff user can access.')
    pages = [PAGE_BY_KEY[key] for key in clean_keys]
    if not get_direct_nav_pages(pages, include_admin_only=False):
        raise ValueError('Please choose at least one main page in addition to detail or print permissions so this staff user can sign in.')
    return clean_keys


def register():
    if not isadmin():
        return redirect(url_for('login'))

    values = {'role': 'user', 'username': '', 'email': ''}
    page_keys = []

    def show_form(error=None):
        return render_template('register.html', error=error, form_values=values,
                               selected_permissions=page_keys)

    if request.method == 'POST':
        from django.core.exceptions import ValidationError
        from django.core.validators import validate_email
        from django.db.models import Q
        from .models import Admin, User

        values = {key: request.form.get(key, '').strip() for key in values}
        role, username, email = values['role'], values['username'], values['email']
        password = request.form.get('password', '')
        page_keys = request.form.getlist('page_permissions')
        if role != 'admin' and role not in STAFF_ROLE_LABELS:
            return show_form('Please choose a valid account role.')
        if not username or not email or not password:
            return show_form('Please fill in all required fields.')
        try:
            validate_email(email)
        except ValidationError:
            return show_form('Please enter a valid email address.')
        if not 8 <= len(password) <= 128:
            return show_form('Password must contain between 8 and 128 characters.')
        if role != 'admin':
            try:
                page_keys = validate_staff_page_permissions(page_keys)
            except ValueError as error:
                return show_form(str(error))
        duplicate = Q(username__iexact=username) | Q(email__iexact=email)
        if Admin.objects.filter(duplicate).exists() or User.objects.filter(duplicate).exists():
            return show_form('Username or email already exists. Please use different credentials.')
        try:
            with transaction.atomic():
                model = Admin if role == 'admin' else User
                account = model.objects.create(username=username, email=email,
                                               password=generate_password_hash(password),
                                               **({'staff_role': role} if role != 'admin' else {}))
                if role != 'admin':
                    set_user_page_permissions(account.pk, page_keys)
                label = 'Admin' if role == 'admin' else 'Staff user'
                add_system_log(f'{label} account created: {username} ({email})')
        except sqlite3.IntegrityError:
            return show_form('Username or email already exists. Please use different credentials.')
        return redirect(url_for('registered_users', success=f'{label} registered successfully.'))

    return show_form()


def login():
    session.clear()  # Clear any existing session data
    if request.method == 'POST':
        # Handle login logic here
        # Validate credentials and redirect accordingly
        if not request.form.get('username') or not request.form.get('password'):
            return render_template("login.html", error="Please enter both username and password.")
        else:
            username = request.form.get('username')
            password = request.form.get('password')

            user_checker = db.execute('SELECT * FROM users WHERE username = ?', (username,)).fetchone()
            admin_checker = db.execute('SELECT * FROM admins WHERE username = ?', (username,)).fetchone()

            if admin_checker and check_password_hash(admin_checker[2], password):
                    session['user_id'] = admin_checker[0]
                    session['role'] = 'admin'
                    return redirect(url_for('admin_portal', admin_success="admin login successful"))  # Redirect to the admin portal page after successful login
            elif user_checker and check_password_hash(user_checker[2], password):
                session['user_id'] = user_checker[0]
                session['role'] = 'user'
                first_allowed_page = get_first_allowed_page(user_checker[0])
                if not first_allowed_page:
                    session.clear()
                    return render_template("login.html", error="No page permission assigned. Please contact admin.")
                return redirect(url_for(first_allowed_page['endpoint'], user_success="login successful"))
            else:
                return render_template("login.html", error="Invalid username or password.")
    else:
        return render_template("login.html", error=request.args.get('error', '').strip())

def logout():
    session.clear()  # Clear the session data
    return redirect(url_for('login'))  # Redirect to the login page after logout

# Route to serve static assets (CSS, JS, images, etc.)
def assets(filename):
    if filename.startswith('advertisements/'):
        return send_from_directory(settings.ADVERTISEMENT_ROOT, filename[len('advertisements/'):])
    return send_from_directory('assets', filename)

def admin_portal():
    """Admin portal page - only accessible to admin."""
    if not isadmin():
        return redirect(url_for('login'))

    def count(sql):
        row = db.execute(sql).fetchone()
        return row[0] if row else 0

    overview = {
        'staff': count('SELECT COUNT(*) FROM users'),
        'admins': count('SELECT COUNT(*) FROM admins'),
        'doctors': count('SELECT COUNT(*) FROM doctors WHERE COALESCE(is_active, 1) = 1'),
        'services': count('SELECT COUNT(*) FROM services WHERE COALESCE(is_active, 1) = 1'),
    }
    recent_rows = db.execute(
        '''
        SELECT l.action, l.timestamp, l.role,
               COALESCE(l.actor_name, a.username, u.username) AS actor_name
        FROM logs l
        LEFT JOIN admins a ON l.role = 'admin' AND l.user_id = a.id
        LEFT JOIN users u ON l.role = 'user' AND l.user_id = u.id
        ORDER BY l.id DESC
        LIMIT 5
        '''
    ).fetchall()
    recent_activity = [
        {
            'action': row[0] or 'Activity recorded',
            'timestamp': row[1] or '',
            'role': row[2] or '',
            'actor_name': row[3] or 'Unknown user',
        }
        for row in recent_rows
    ]
    return render_template("admin_portal.html", overview=overview, recent_activity=recent_activity)


def logs():
    """Admin activity logs page."""
    if not isadmin():
        return redirect(url_for('login'))

    log_rows = db.execute(
        '''
        SELECT
            l.id,
            l.user_id,
            l.role,
            l.actor_name,
            l.patient_id,
            l.action,
            l.timestamp,
            COALESCE(a.username, u.username) AS actor_name,
            p.name AS patient_name
        FROM logs l
        LEFT JOIN admins a ON l.role = 'admin' AND l.user_id = a.id
        LEFT JOIN users u ON l.role = 'user' AND l.user_id = u.id
        LEFT JOIN patients p ON l.patient_id = p.id
        ORDER BY l.id DESC
        LIMIT 300
        '''
    ).fetchall()

    logs_list = []
    for row in log_rows:
        actor_name = row[3] or row[7]
        if not actor_name and row[2] == 'admin' and row[1] is None:
            actor_name = 'Former administrator'
        logs_list.append({
            'id': row[0],
            'user_id': row[1],
            'role': row[2],
            'patient_id': row[4],
            'action': row[5],
            'timestamp': row[6],
            'actor_name': actor_name or 'Unknown user',
            'patient_name': row[8] or ('Deleted patient' if row[4] else ''),
        })

    return render_template("logs.html", logs=logs_list, total_logs=len(logs_list))


def follow_up_dashboard():
    """Daily operational dashboard for accounts granted follow-up access."""
    if not (isadmin() or isuser()):
        return redirect(url_for('login'))

    admin_checker, user_checker = _current_account_rows()
    if isadmin() and admin_checker:
        profile_name = admin_checker[1]
    else:
        profile_name = user_checker[1] if user_checker else 'User'

    selected_date = request.args.get('date', '').strip() or current_calendar_date_text()
    try:
        datetime.strptime(selected_date, '%Y-%m-%d')
    except ValueError:
        selected_date = current_calendar_date_text()

    selected_month = selected_date[:7]

    patient_count = db.execute(
        'SELECT COUNT(*) FROM patients WHERE date(created_at) = ? AND daily_patient_id IS NOT NULL',
        (selected_date,)
    ).fetchone()[0]
    active_admission_count = db.execute(
        "SELECT COUNT(*) FROM admissions WHERE status = 'Admitted'"
    ).fetchone()[0]
    test_order_count = db.execute(
        'SELECT COUNT(*) FROM test_orders WHERE date(test_date) = ?',
        (selected_date,)
    ).fetchone()[0]
    bill_summary = db.execute(
        '''
        SELECT COUNT(*), COALESCE(SUM(total_amount), 0)
        FROM bills
        WHERE date(created_at) = ?
        ''',
        (selected_date,)
    ).fetchone()
    medicine_summary = db.execute(
        '''
        SELECT
            COUNT(*),
            COALESCE(SUM(grand_total), 0),
            COALESCE(SUM(received_amount), 0),
            COALESCE(SUM(due_amount), 0)
        FROM medicine_sales
        WHERE date(sale_date) = ?
        ''',
        (selected_date,)
    ).fetchone()
    compliance_count = db.execute(
        'SELECT COUNT(*) FROM logs WHERE date(timestamp) = ?',
        (selected_date,)
    ).fetchone()[0]
    duty_rows = db.execute(
        '''
        SELECT id, staff_role, staff_name, duty_date, shift, ward, round_completed, notes, created_at
        FROM duty_records
        WHERE date(duty_date) = ?
        ORDER BY created_at DESC, id DESC
        LIMIT 25
        ''',
        (selected_date,)
    ).fetchall()
    duty_completed = sum(1 for row in duty_rows if row[6])

    summary_cards = [
        {'label': 'Daily Patients', 'value': patient_count, 'icon': 'fas fa-hospital-user', 'note': 'Registered today'},
        {'label': 'Test Orders', 'value': test_order_count, 'icon': 'fas fa-vial', 'note': 'Pathology orders today'},
        {'label': 'Active Admissions', 'value': active_admission_count, 'icon': 'fas fa-bed-pulse', 'note': 'Currently admitted'},
        {'label': 'Service Bills', 'value': bill_summary[0] or 0, 'icon': 'fas fa-file-invoice', 'note': f"Tk {float(bill_summary[1] or 0):.2f}"},
        {'label': 'Medicine Sales', 'value': medicine_summary[0] or 0, 'icon': 'fas fa-pills', 'note': f"Tk {float(medicine_summary[1] or 0):.2f}"},
        {'label': 'Medicine Due', 'value': f"Tk {float(medicine_summary[3] or 0):.2f}", 'icon': 'fas fa-hand-holding-dollar', 'note': 'Pending pharmacy amount'},
        {'label': 'Compliance Logs', 'value': compliance_count, 'icon': 'fas fa-shield-halved', 'note': 'Actions recorded today'},
    ]

    compliance_logs = db.execute(
        '''
        SELECT
            l.id,
            l.user_id,
            l.role,
            l.actor_name,
            l.patient_id,
            l.action,
            l.timestamp,
            COALESCE(a.username, u.username) AS resolved_actor_name,
            p.name AS patient_name
        FROM logs l
        LEFT JOIN admins a ON l.role = 'admin' AND l.user_id = a.id
        LEFT JOIN users u ON l.role = 'user' AND l.user_id = u.id
        LEFT JOIN patients p ON l.patient_id = p.id
        WHERE date(l.timestamp) = ?
        ORDER BY l.id DESC
        LIMIT 25
        ''',
        (selected_date,)
    ).fetchall()

    medicine_sales_rows = db.execute(
        '''
        SELECT
            id, invoice_no, customer_name, customer_phone, subtotal, discount_amount,
            grand_total, received_amount, due_amount, payment_type, sale_date, created_at
        FROM medicine_sales
        WHERE date(sale_date) = ?
        ORDER BY created_at DESC, id DESC
        LIMIT 20
        ''',
        (selected_date,)
    ).fetchall()

    medicine_sales = []
    for row in medicine_sales_rows:
        item_rows = db.execute(
            '''
            SELECT medicine_name, batch_no, unit_type, quantity, unit_price, discount, line_total
            FROM medicine_sale_items
            WHERE sale_id = ?
            ORDER BY id ASC
            ''',
            (row[0],)
        ).fetchall()
        medicine_sales.append({
            'id': row[0],
            'invoice_no': row[1],
            'customer_name': row[2],
            'customer_phone': row[3],
            'subtotal': float(row[4] or 0),
            'discount_amount': float(row[5] or 0),
            'grand_total': float(row[6] or 0),
            'received_amount': float(row[7] or 0),
            'due_amount': float(row[8] or 0),
            'payment_type': row[9],
            'sale_date': row[10],
            'created_at': row[11],
            'items': item_rows,
        })

    patient_rows = db.execute(
        '''
        SELECT id, daily_patient_id, name, age, age_unit, gender, phone, patient_status,
               doctor_name, doctor_fee, created_at
        FROM patients
        WHERE date(created_at) = ?
        ORDER BY id DESC
        LIMIT 20
        ''',
        (selected_date,)
    ).fetchall()

    service_bills = db.execute(
        '''
        SELECT b.id, p.name, p.phone, b.total_amount, b.created_at
        FROM bills b
        JOIN patients p ON b.patient_id = p.id
        WHERE date(b.created_at) = ?
        ORDER BY b.id DESC
        LIMIT 20
        ''',
        (selected_date,)
    ).fetchall()

    test_orders = db.execute(
        '''
        SELECT t.id, p.name, p.phone, s.name, s.price, t.test_date
        FROM test_orders t
        JOIN patients p ON p.id = t.patient_id
        JOIN services s ON s.id = t.service_id
        WHERE date(t.test_date) = ?
        ORDER BY t.id DESC
        LIMIT 15
        ''',
        (selected_date,)
    ).fetchall()

    admissions_today = db.execute(
        '''
        SELECT a.id, p.name, p.phone, a.ward, a.bed_number, a.status, a.admission_date, a.created_at
        FROM admissions a
        JOIN patients p ON a.patient_id = p.id
        WHERE date(a.created_at) = ?
        ORDER BY a.id DESC
        LIMIT 15
        ''',
        (selected_date,)
    ).fetchall()

    low_stock_rows = [
        row for row in get_medicine_balance_rows(positive_only=True)
        if row['balance'] <= 10
    ][:10]

    month_totals = db.execute(
        '''
        SELECT
            COALESCE((SELECT SUM(total_amount) FROM bills WHERE strftime('%Y-%m', created_at) = ?), 0),
            COALESCE((SELECT SUM(grand_total) FROM medicine_sales WHERE strftime('%Y-%m', sale_date) = ?), 0),
            COALESCE((SELECT COUNT(*) FROM patients WHERE strftime('%Y-%m', created_at) = ?), 0)
        ''',
        (selected_month, selected_month, selected_month)
    ).fetchone()

    return render_template(
        'follow_up_dashboard.html',
        profile_name=profile_name,
        selected_date=selected_date,
        selected_month=selected_month,
        summary_cards=summary_cards,
        compliance_logs=compliance_logs,
        medicine_sales=medicine_sales,
        patient_rows=patient_rows,
        service_bills=service_bills,
        test_orders=test_orders,
        admissions_today=admissions_today,
        low_stock_rows=low_stock_rows,
        duty_rows=duty_rows,
        duty_completed=duty_completed,
        duty_pending=len(duty_rows) - duty_completed,
        month_totals={
            'service_revenue': float(month_totals[0] or 0),
            'medicine_revenue': float(month_totals[1] or 0),
            'patients': int(month_totals[2] or 0),
        },
    )


def duty_management_dashboard():
    """Records-only dashboard for one selected doctor and nurse duty day."""
    if not isadmin() and not isuser():
        return redirect(url_for('login'))

    admin_checker, user_checker = _current_account_rows()
    if admin_checker and admin_checker[0] == session.get('user_id'):
        profile_name = admin_checker[1]
    elif user_checker and user_checker[0] == session.get('user_id'):
        profile_name = user_checker[1]
    else:
        profile_name = 'User'

    selected_date = request.args.get('date', '').strip() or current_calendar_date_text()
    try:
        datetime.strptime(selected_date, '%Y-%m-%d')
    except ValueError:
        selected_date = current_calendar_date_text()

    duty_rows = db.execute(
        '''
        SELECT id, staff_role, staff_name, duty_date, shift, ward, round_completed, notes, created_by, created_at
        FROM duty_records
        WHERE date(duty_date) = ?
        ORDER BY date(duty_date) DESC, created_at DESC, id DESC
        ''',
        (selected_date,)
    ).fetchall()

    duty_records = [
        {
            'id': row[0],
            'staff_role': row[1],
            'staff_name': row[2],
            'duty_date': row[3],
            'shift': row[4],
            'ward': row[5],
            'round_completed': bool(row[6]),
            'notes': row[7] or '',
            'created_by': row[8],
            'created_at': row[9],
        }
        for row in duty_rows
    ]
    total_records = len(duty_records)
    completed_records = sum(1 for row in duty_records if row['round_completed'])
    doctor_records = sum(1 for row in duty_records if row['staff_role'] == 'doctor')
    nurse_records = sum(1 for row in duty_records if row['staff_role'] == 'nurse')
    today_records = total_records
    completion_rate = round((completed_records / total_records) * 100) if total_records else 0

    return render_template(
        'duty_management_dashboard.html',
        profile_name=profile_name,
        selected_date=selected_date,
        duty_records=duty_records,
        total_records=total_records,
        completed_records=completed_records,
        pending_records=total_records - completed_records,
        doctor_records=doctor_records,
        nurse_records=nurse_records,
        today_records=today_records,
        completion_rate=completion_rate,
    )


def dashboard():
    """User dashboard page - only accessible to logged-in users."""
    admin_checker, user_checker = _current_account_rows()

    if isadmin() or isuser():
        patient_count = db.execute('SELECT COUNT(*) FROM patients').fetchone()[0]
        doctor_count = db.execute('SELECT COUNT(*) FROM doctors WHERE COALESCE(is_active, 1) = 1').fetchone()[0]
        active_admission_count = db.execute("SELECT COUNT(*) FROM admissions WHERE status = 'Admitted'").fetchone()[0]
        # Show the authenticated account name in the dashboard profile dropdown.
        if admin_checker and admin_checker[0] == session.get('user_id'):
            profile_name = admin_checker[1]
        else:
            profile_name = user_checker[1]
        nav_pages = get_direct_nav_pages(
            PAGE_OPTIONS if isadmin() else get_user_pages(),
            include_admin_only=isadmin()
        )
        from .dashboard_data import dashboard_details
        dashboard_data = dashboard_details(
            current_calendar_date_text(),
            patients_allowed=can_access_page('patients_registration') or can_access_page('patients_info'),
            finances_allowed=isadmin(),
            appointments_allowed=can_access_page('patients_serial'),
        )
        if isadmin():
            return render_template("dashboard.html", admin=True, patient_count=patient_count, doctor_count=doctor_count, active_admission_count=active_admission_count, profile_name=profile_name, nav_pages=nav_pages, **dashboard_data)
        return render_template("dashboard.html", admin=False, patient_count=patient_count, doctor_count=doctor_count, active_admission_count=active_admission_count, profile_name=profile_name, nav_pages=nav_pages, **dashboard_data)
    else:
        return redirect(url_for('login'))


def build_patient_report(filters):
    """Build a filterable patient registration and consultation billing report."""
    today = current_calendar_date_text()

    def valid_date(value, fallback):
        value = (value or '').strip()
        try:
            return datetime.strptime(value, '%Y-%m-%d').strftime('%Y-%m-%d')
        except ValueError:
            return fallback

    from_date = valid_date(filters.get('from_date'), today)
    to_date = valid_date(filters.get('to_date'), today)
    if from_date > to_date:
        from_date, to_date = to_date, from_date

    keyword = (filters.get('keyword') or '').strip()
    doctor_name = (filters.get('doctor') or '').strip()
    patient_status = (filters.get('patient_status') or 'all').strip().upper()
    payment_status = (filters.get('payment_status') or 'all').strip().lower()
    if patient_status not in ('ALL', 'NEW', 'OLD'):
        patient_status = 'ALL'
    if payment_status not in ('all', 'paid', 'due', 'unbilled'):
        payment_status = 'all'

    where_clauses = ['date(p.created_at) BETWEEN ? AND ?']
    params = [from_date, to_date]
    normalized_keyword = normalize_uhid_search(keyword)
    if keyword.upper().startswith('AJH') and normalized_keyword.isdigit():
        where_clauses.append('COALESCE((SELECT master.uhid_number FROM patients master WHERE master.id = COALESCE(p.source_patient_id, p.id)), COALESCE(p.source_patient_id, p.id)) = ?')
        params.append(int(normalized_keyword))
    elif keyword:
        like_keyword = f'%{keyword}%'
        where_clauses.append('''
            (p.name LIKE ? OR p.phone LIKE ? OR p.doctor_name LIKE ?
             OR CAST(p.daily_patient_id AS TEXT) LIKE ?)
        ''')
        params.extend([like_keyword] * 4)
    if doctor_name:
        where_clauses.append('TRIM(p.doctor_name) = TRIM(?) COLLATE NOCASE')
        params.append(doctor_name)
    if patient_status != 'ALL':
        where_clauses.append('UPPER(COALESCE(p.patient_status, \'\')) = ?')
        params.append(patient_status)
    if payment_status == 'paid':
        where_clauses.append('COALESCE(p.doctor_fee, 0) > 0 AND COALESCE(p.doctor_due_amount, 0) <= 0')
    elif payment_status == 'due':
        where_clauses.append('COALESCE(p.doctor_due_amount, 0) > 0')
    elif payment_status == 'unbilled':
        where_clauses.append('COALESCE(p.doctor_fee, 0) <= 0')

    rows = db.execute(
        f'''
        SELECT p.id, COALESCE(p.source_patient_id, p.id), p.daily_patient_id,
               p.name, p.age, COALESCE(NULLIF(p.age_unit, ''), 'Y'), p.gender,
               p.phone, p.address, COALESCE(p.patient_status, '-'),
               COALESCE(NULLIF(p.doctor_name, ''), 'Not assigned'),
               COALESCE(p.doctor_fee, 0), COALESCE(p.doctor_paid_amount, 0),
               COALESCE(p.doctor_due_amount, 0),
               COALESCE(NULLIF(p.served_by, ''), 'Admin'), p.created_at
        FROM patients p
        WHERE {' AND '.join(where_clauses)}
        ORDER BY datetime(p.created_at) DESC, p.id DESC
        ''',
        params
    ).fetchall()
    report_rows = [
        {
            'id': row[0], 'uhid': row[1], 'ticket_no': row[2], 'name': row[3],
            'age': row[4], 'age_unit': row[5], 'gender': row[6] or '-',
            'phone': row[7] or '-', 'address': row[8] or '-', 'patient_status': row[9],
            'doctor_name': row[10], 'doctor_fee': float(row[11] or 0),
            'paid_amount': float(row[12] or 0), 'due_amount': float(row[13] or 0),
            'served_by': row[14], 'created_at': row[15],
        }
        for row in rows
    ]
    summary = {
        'visit_count': len(report_rows),
        'patient_count': len({row['uhid'] for row in report_rows}),
        'total_billing': sum(row['doctor_fee'] for row in report_rows),
        'total_paid': sum(row['paid_amount'] for row in report_rows),
        'total_due': sum(row['due_amount'] for row in report_rows),
        'new_count': sum(1 for row in report_rows if row['patient_status'].upper() == 'NEW'),
        'old_count': sum(1 for row in report_rows if row['patient_status'].upper() == 'OLD'),
    }
    doctor_options = [row[0] for row in db.execute('''
        SELECT DISTINCT TRIM(doctor_name)
        FROM patients
        WHERE NULLIF(TRIM(COALESCE(doctor_name, '')), '') IS NOT NULL
        ORDER BY TRIM(doctor_name) COLLATE NOCASE
    ''').fetchall()]
    clean_filters = {
        'from_date': from_date,
        'to_date': to_date,
        'keyword': keyword,
        'doctor': doctor_name,
        'patient_status': patient_status.lower(),
        'payment_status': payment_status,
    }
    return report_rows, summary, doctor_options, clean_filters


def build_pathology_report_sections(filters):
    """Build Step 1 patient cases and Step 2 tests for the Reports page."""
    where_clauses = ["""EXISTS (
        SELECT 1 FROM test_bills family
        WHERE COALESCE(family.parent_bill_id, family.id) = COALESCE(tb.parent_bill_id, tb.id)
          AND date(family.created_at) BETWEEN ? AND ?
          AND LOWER(COALESCE(family.sample_status, '')) <> 'returned'
          AND NOT EXISTS (SELECT 1 FROM test_bill_returns r WHERE r.test_bill_id = family.id)
    )""", "LOWER(COALESCE(tb.sample_status, '')) <> 'returned'",
        'NOT EXISTS (SELECT 1 FROM test_bill_returns r WHERE r.test_bill_id = tb.id)']
    params = [filters['from_date'], filters['to_date']]
    keyword = filters.get('keyword', '')
    doctor_name = filters.get('doctor', '')
    normalized_keyword = normalize_uhid_search(keyword)
    if keyword.upper().startswith('AJH') and normalized_keyword.isdigit():
        where_clauses.append('COALESCE((SELECT master.uhid_number FROM patients master WHERE master.id = COALESCE(p.source_patient_id, p.id)), COALESCE(p.source_patient_id, p.id)) = ?')
        params.append(int(normalized_keyword))
    elif keyword:
        like_keyword = f'%{keyword}%'
        where_clauses.append('''
            (p.name LIKE ? OR p.phone LIKE ? OR tb.invoice_no LIKE ?
             OR tb.doctor_name LIKE ? OR tbi.test_name LIKE ?)
        ''')
        params.extend([like_keyword] * 5)
    if doctor_name:
        where_clauses.append('TRIM(tb.doctor_name) = TRIM(?) COLLATE NOCASE')
        params.append(doctor_name)
    where_sql = ' AND '.join(where_clauses)

    case_rows = db.execute(
        f'''
        SELECT tb.id, tb.invoice_no, tb.created_at, COALESCE(tb.sample_status, 'Pending'),
               p.name, p.phone, COALESCE(p.source_patient_id, p.id),
               COALESCE(NULLIF(tb.doctor_name, ''), 'Not assigned'),
               p.age, COALESCE(NULLIF(p.age_unit, ''), 'Y'), p.gender,
               COALESCE(NULLIF(tb.delivery_time, ''), '-'),
               COUNT(tbi.id),
               SUM(CASE WHEN NULLIF(TRIM(COALESCE(tbi.result_value, '')), '') IS NOT NULL THEN 1 ELSE 0 END),
               GROUP_CONCAT(tbi.test_name, ', '), p.address, p.id,
               tb.total_amount, tb.received_amount, tb.due_amount,
               COALESCE(NULLIF(tb.payment_method, ''), 'Cash'),
               COALESCE(NULLIF(tb.referred_by, ''), NULLIF(tb.doctor_name, ''), '-')
        FROM test_bills tb
        JOIN patients p ON p.id = tb.patient_id
        JOIN test_bill_items tbi ON tbi.test_bill_id = tb.id
        WHERE {where_sql}
        GROUP BY tb.id, p.id
        ORDER BY CASE WHEN COUNT(tbi.id) = SUM(CASE WHEN NULLIF(TRIM(COALESCE(tbi.result_value, '')), '') IS NOT NULL THEN 1 ELSE 0 END) THEN 2 ELSE 1 END,
                 datetime(tb.created_at) DESC, tb.id DESC
        ''',
        params
    ).fetchall()
    cases = [
        {
            'bill_id': row[0], 'invoice_no': row[1], 'created_at': row[2],
            'sample_status': row[3], 'patient_name': row[4], 'phone': row[5] or '-',
            'patient_uhid': row[6], 'doctor_name': row[7],
            'age': row[8], 'age_unit': row[9], 'gender': row[10] or '-',
            'delivery_time': row[11] or '-',
            'test_count': int(row[12] or 0), 'completed_count': int(row[13] or 0),
            'test_names': row[14] or '',
            'address': row[15] or '-', 'patient_id': row[16],
            'total_amount': float(row[17] or 0), 'paid_amount': float(row[18] or 0),
            'due_amount': float(row[19] or 0), 'payment_method': row[20],
            'referred_by': row[21],
        }
        for row in case_rows
    ]
    order_rows = db.execute(
        f'''
        SELECT tbi.id, tb.id, tb.invoice_no, tb.created_at,
               COALESCE(tb.sample_status, 'Pending'), p.name,
               COALESCE(p.source_patient_id, p.id), COALESCE(NULLIF(tb.doctor_name, ''), 'Not assigned'),
               tbi.test_name, COALESCE(tbi.result_value, ''),
               COALESCE(tbi.result_updated_at, ''), COALESCE(tbi.result_updated_by, ''),
               tbi.price, COALESCE(NULLIF(s.sample_type, ''), '-'),
               tbi.result_print_count, COALESCE(tbi.result_printed_at, ''),
               COALESCE(tbi.result_printed_by, '')
        FROM test_bills tb
        JOIN patients p ON p.id = tb.patient_id
        JOIN test_bill_items tbi ON tbi.test_bill_id = tb.id
        LEFT JOIN services s ON s.id = tbi.service_id
        WHERE {where_sql}
        ORDER BY CASE WHEN NULLIF(TRIM(COALESCE(tbi.result_value, '')), '') IS NULL THEN 1 ELSE 2 END,
                 datetime(tb.created_at) DESC, tb.id DESC, tbi.id ASC
        ''',
        params
    ).fetchall()
    orders = [
        {
            'item_id': row[0], 'bill_id': row[1], 'invoice_no': row[2],
            'created_at': row[3], 'sample_status': row[4], 'patient_name': row[5],
            'patient_uhid': row[6], 'doctor_name': row[7], 'test_name': row[8],
            'result_value': row[9], 'result_updated_at': row[10], 'result_updated_by': row[11],
            'price': float(row[12] or 0), 'sample_type': row[13],
            'print_count': row[14], 'printed_at': row[15], 'printed_by': row[16],
        }
        for row in order_rows
    ]
    from .additional_tests import group_pathology_cases
    cases = group_pathology_cases(cases, orders)
    summary = {
        'patient_count': len(cases),
        'test_count': len(orders),
        'pending_count': sum(1 for item in orders if not item['result_value'].strip()),
        'completed_count': sum(1 for item in orders if item['result_value'].strip()),
    }
    return cases, orders, summary


def patient_reports():
    """Two-step pathology report desk without the result-entry panel."""
    if not isadmin() and not isuser():
        return redirect(url_for('login'))

    selected_date = request.args.get('date', '').strip() or current_calendar_date_text()
    try:
        datetime.strptime(selected_date, '%Y-%m-%d')
    except ValueError:
        selected_date = current_calendar_date_text()

    filters = {
        'from_date': selected_date,
        'to_date': selected_date,
        'keyword': '',
        'doctor': '',
        'patient_status': 'all',
        'payment_status': 'all',
    }
    pathology_cases, pathology_orders, pathology_summary = build_pathology_report_sections(filters)
    return render_template(
        'patient_reports.html', selected_date=selected_date,
        date_label=format_date_display(selected_date),
        pathology_cases=pathology_cases, pathology_orders=pathology_orders,
        pathology_summary=pathology_summary
    )


def patient_reports_print():
    """Printable version of the filtered patient report."""
    if not isadmin() and not isuser():
        return redirect(url_for('login'))
    rows, summary, _, filters = build_patient_report(request.args)
    return render_template(
        'patient_reports_print.html', rows=rows, summary=summary,
        filters=filters, printed_by=get_current_actor()[2],
        generated_at=current_timestamp_text()
    )


def daily_expenses():
    from .expense_workspace import daily_expenses_workspace
    return daily_expenses_workspace()



def build_all_transation_report(selected_date):
    from .transaction_workspace import build_report
    return build_report(selected_date)


def all_transation():
    """Day-wise hospital transaction summary across major account heads."""
    if not (isadmin() or isuser()):
        return redirect(url_for('login'))

    from .transaction_workspace import transaction_workspace
    return transaction_workspace()


def all_transation_print():
    """Printable day-wise hospital transaction bill."""
    if not (isadmin() or isuser()):
        return redirect(url_for('login'))

    from .transaction_workspace import build_report
    report = build_report(request.args.get('date', '').strip(), request.args)
    report['printed_by'] = get_current_actor()[2]
    report['report_time'] = datetime.strptime(current_timestamp_text(), '%Y-%m-%d %H:%M:%S').strftime('%I:%M %p')
    report['auto_print'] = request.args.get('auto_print') == '1'
    return render_template('all_transation_print.html', **report)


def daily_expenses_print():
    """Printable expense details for every entry matching the selected range."""
    from django.http import HttpResponse
    if not (isadmin() or isuser()):
        return redirect(url_for('login'))

    today = datetime.strptime(current_calendar_date_text(), '%Y-%m-%d').date()
    legacy_date = request.args.get('date', '').strip()
    selected_category = request.args.get('category', '').strip()
    keyword = request.args.get('keyword', '').strip()
    try:
        from_date = datetime.strptime(request.args.get('from_date') or legacy_date or today.replace(day=1).isoformat(), '%Y-%m-%d').date()
        to_date = datetime.strptime(request.args.get('to_date') or legacy_date or today.isoformat(), '%Y-%m-%d').date()
        if from_date > to_date:
            raise ValueError
    except ValueError:
        return HttpResponse('Please choose a valid expense date range.', status=400)

    where_clauses = ['expense_date >= ? AND expense_date <= ?']
    params = [from_date.isoformat(), to_date.isoformat()]
    if selected_category:
        where_clauses.append('category = ?')
        params.append(selected_category)
    if keyword:
        # Case-insensitive on every backend, matching the on-screen icontains filter.
        where_clauses.append('''(
            LOWER(description) LIKE ? OR LOWER(vendor) LIKE ? OR LOWER(note) LIKE ?
            OR LOWER(payment_method) LIKE ?
        )''')
        params.extend([f'%{keyword.lower()}%'] * 4)

    expense_rows = db.execute(
        f'''
        SELECT id, expense_date, category, description, vendor, amount,
               payment_method, note, created_by, created_at
        FROM daily_expenses
        WHERE {' AND '.join(where_clauses)}
        ORDER BY expense_date DESC, created_at DESC, id DESC
        ''',
        params
    ).fetchall()
    total_amount = sum(float(row[5] or 0) for row in expense_rows)

    return render_template(
        'daily_expenses_print.html',
        expense_rows=expense_rows,
        from_date=from_date.isoformat(),
        to_date=to_date.isoformat(),
        selected_category=selected_category,
        keyword=keyword,
        total_amount=total_amount,
        printed_by=get_current_actor()[2],
        auto_print=request.args.get('auto_print') == '1',
    )


def delete_daily_expense(expense_id):
    """Delete one daily expense entry. Admins only."""
    selected_date = request.form.get('selected_date', '').strip() or current_calendar_date_text()
    if not isadmin():
        return redirect(url_for('daily_expenses', date=selected_date, message='Only admin can delete expenses.'))

    expense = db.execute(
        'SELECT category, description, amount FROM daily_expenses WHERE id = ?',
        (expense_id,)
    ).fetchone()
    if not expense:
        return redirect(url_for('daily_expenses', date=selected_date, message='Expense entry not found.'))

    try:
        db.execute('DELETE FROM daily_expenses WHERE id = ?', (expense_id,))
        db.commit()
        add_system_log(f'Daily expense deleted: {expense[0]} Tk {float(expense[2] or 0):.2f}')
        return redirect(url_for('daily_expenses', date=selected_date, success='Expense deleted successfully.'))
    except sqlite3.Error:
        db.rollback()
        return redirect(url_for('daily_expenses', date=selected_date, message='Could not delete this expense.'))

def _sample_collect_filters(values):
    selected_date = values.get('date', '').strip() or current_calendar_date_text()
    try:
        datetime.strptime(selected_date, '%Y-%m-%d')
    except ValueError:
        selected_date = current_calendar_date_text()
    status = values.get('status', '').strip()
    if status not in ('Pending', 'Collected', 'Delivered', 'Returned'):
        status = ''
    return {'date': selected_date, 'keyword': values.get('keyword', '').strip(), 'status': status}


def sample_collect():
    """Collect samples against the same invoices used by the pathology workbench."""
    if not isadmin() and not isuser():
        return redirect(url_for('login'))
    from django.db.models import Q, Prefetch
    from .models import TestBill, TestBillItem

    filters = _sample_collect_filters(request.args)
    bills = TestBill.objects.filter(created_at__startswith=filters['date']).select_related('patient').prefetch_related(
        Prefetch('testbillitem_set', queryset=TestBillItem.objects.select_related('service').order_by('id'))
    ).order_by('created_at', 'id')
    if filters['keyword']:
        keyword = filters['keyword']
        bills = bills.filter(Q(invoice_no__icontains=keyword) | Q(patient__name__icontains=keyword)
                             | Q(patient__phone__icontains=keyword) | Q(patient__id__iexact=keyword)
                             | Q(testbillitem__test_name__icontains=keyword)).distinct()
    records = []
    counts = dict.fromkeys(('Pending', 'Collected', 'Delivered', 'Returned'), 0)
    for bill in bills:
        items = list(bill.testbillitem_set.all())
        status = bill.sample_status or 'Pending'
        if status in counts:
            counts[status] += 1
        if filters['status'] and status != filters['status']:
            continue
        records.append({'bill': bill, 'items': items, 'status': status})
    return render_template('sample_collect.html', records=records, counts=counts, filters=filters)


def collect_pathology_sample(test_bill_id):
    if not isadmin() and not isuser():
        return redirect(url_for('login'))
    from django.db.models import Q
    from .models import TestBill

    # A conditional update makes repeated submissions harmless and preserves
    # delivered/returned invoices even if their status changes after page load.
    TestBill.objects.filter(pk=test_bill_id, testbillitem__isnull=False).filter(
        Q(sample_status='Pending') | Q(sample_status='') | Q(sample_status__isnull=True)
    ).update(sample_status='Collected')
    return redirect(url_for('sample_collect', **_sample_collect_filters(request.form)))


def pathology_dashboard():
    """Professional pathology workbench backed by patient test invoices."""
    if not isadmin() and not isuser():
        return redirect(url_for('login'))

    admin_checker, user_checker = _current_account_rows()

    if admin_checker and admin_checker[0] == session.get('user_id'):
        profile_name = admin_checker[1]
    else:
        profile_name = user_checker[1]

    selected_date = request.args.get('date', '').strip() or current_calendar_date_text()
    if selected_date:
        try:
            datetime.strptime(selected_date, '%Y-%m-%d')
        except ValueError:
            selected_date = current_calendar_date_text()

    active_bill_filter = """LOWER(COALESCE(tb.sample_status, '')) <> 'returned'
        AND NOT EXISTS (SELECT 1 FROM test_bill_returns returned WHERE returned.test_bill_id = tb.id)"""
    date_where = 'WHERE ' + active_bill_filter + (' AND date(tb.created_at) = ?' if selected_date else '')
    # Display the entire linked visit when any active invoice was billed on this day.
    work_where = 'WHERE ' + active_bill_filter + (""" AND EXISTS (
        SELECT 1 FROM test_bills family
        WHERE COALESCE(family.parent_bill_id, family.id) = COALESCE(tb.parent_bill_id, tb.id)
          AND date(family.created_at) = ?
          AND LOWER(COALESCE(family.sample_status, '')) <> 'returned'
          AND NOT EXISTS (SELECT 1 FROM test_bill_returns r WHERE r.test_bill_id = family.id)
    )""" if selected_date else '')
    bill_active_where = 'WHERE ' + active_bill_filter.replace('tb.', 'test_bills.')
    bill_date_where = bill_active_where + (' AND date(created_at) = ?' if selected_date else '')
    query_params = (selected_date,) if selected_date else ()
    date_label = format_date_display(selected_date) if selected_date else 'All pathology records'

    available_tests = db.execute("SELECT COUNT(*) FROM services WHERE type = 'test' AND COALESCE(is_active, 1) = 1").fetchone()[0]
    total_bills = db.execute(
        f"SELECT COUNT(*) FROM test_bills {bill_date_where}",
        query_params
    ).fetchone()[0]
    total_patients = db.execute(
        f"SELECT COUNT(DISTINCT patient_id) FROM test_bills {bill_date_where}",
        query_params
    ).fetchone()[0]
    total_test_items = db.execute(
        '''
        SELECT COUNT(*)
        FROM test_bill_items tbi
        JOIN test_bills tb ON tb.id = tbi.test_bill_id
        {date_where}
        '''.format(date_where=date_where),
        query_params
    ).fetchone()[0]
    resulted_items = db.execute(
        '''
        SELECT COUNT(*)
        FROM test_bill_items tbi
        JOIN test_bills tb ON tb.id = tbi.test_bill_id
        {date_where}
        {where_joiner} NULLIF(TRIM(COALESCE(tbi.result_value, '')), '') IS NOT NULL
        '''.format(
            date_where=date_where,
            where_joiner='AND' if date_where else 'WHERE'
        ),
        query_params
    ).fetchone()[0]
    open_result_items = max(int(total_test_items or 0) - int(resulted_items or 0), 0)
    totals = db.execute(
        '''
        SELECT
            COALESCE(SUM(total_amount), 0),
            COALESCE(SUM(due_amount), 0),
            SUM(CASE WHEN sample_status = 'Pending' THEN 1 ELSE 0 END),
            SUM(CASE WHEN sample_status = 'Collected' THEN 1 ELSE 0 END),
            SUM(CASE WHEN sample_status = 'Delivered' THEN 1 ELSE 0 END)
        FROM test_bills
        {bill_date_where}
        '''.format(bill_date_where=bill_date_where),
        query_params
    ).fetchone()

    pathology_orders = db.execute(
        '''
        SELECT
            tbi.id,
            tb.id,
            tb.invoice_no,
            tb.created_at,
            tb.doctor_name,
            tb.referred_by,
            tb.sample_status,
            tb.delivery_time,
            tb.total_amount,
            tb.due_amount,
            p.name,
            p.phone,
            p.age,
            COALESCE(NULLIF(p.age_unit, ''), 'Y'),
            p.gender,
            COALESCE(p.source_patient_id, p.id) AS patient_uhid,
            tbi.test_name,
            tbi.price,
            tbi.result_value,
            tbi.result_note,
            tbi.result_updated_at,
            tbi.result_updated_by,
            (
                SELECT COUNT(*)
                FROM test_bill_items earlier_item
                WHERE earlier_item.test_bill_id = tbi.test_bill_id
                  AND earlier_item.id <= tbi.id
            ) AS patient_test_serial,
            COALESCE(s.reference_ranges, ''),
            COALESCE(s.test_category, ''),
            p.id,
            tbi.result_print_count, COALESCE(tbi.result_printed_at, ''),
            COALESCE(tbi.result_printed_by, '')
        FROM test_bills tb
        JOIN patients p ON p.id = tb.patient_id
        JOIN test_bill_items tbi ON tbi.test_bill_id = tb.id
        LEFT JOIN services s ON s.id = tbi.service_id
        {date_where}
        ORDER BY
            datetime(tb.created_at) ASC,
            tb.id ASC,
            patient_test_serial ASC,
            tbi.id ASC
        '''.format(date_where=work_where),
        query_params
    ).fetchall()

    patient_cases = db.execute(
        '''
        SELECT
            tb.id,
            tb.invoice_no,
            tb.created_at,
            tb.sample_status,
            tb.delivery_time,
            tb.total_amount,
            tb.due_amount,
            p.name,
            p.phone,
            p.age,
            COALESCE(NULLIF(p.age_unit, ''), 'Y'),
            p.gender,
            COALESCE(p.source_patient_id, p.id) AS patient_uhid,
            tb.doctor_name,
            tb.referred_by,
            COUNT(tbi.id) AS test_count,
            SUM(CASE WHEN NULLIF(TRIM(COALESCE(tbi.result_value, '')), '') IS NOT NULL THEN 1 ELSE 0 END) AS completed_count,
            GROUP_CONCAT(tbi.test_name, ', ') AS test_names,
            (
                SELECT COUNT(*)
                FROM test_bills earlier_tb
                WHERE date(earlier_tb.created_at) = date(tb.created_at)
                  AND LOWER(COALESCE(earlier_tb.sample_status, '')) <> 'returned'
                  AND NOT EXISTS (SELECT 1 FROM test_bill_returns returned WHERE returned.test_bill_id = earlier_tb.id)
                  AND (
                      datetime(earlier_tb.created_at) < datetime(tb.created_at)
                      OR (
                          datetime(earlier_tb.created_at) = datetime(tb.created_at)
                          AND earlier_tb.id <= tb.id
                      )
                  )
            ) AS daily_serial
        FROM test_bills tb
        JOIN patients p ON p.id = tb.patient_id
        JOIN test_bill_items tbi ON tbi.test_bill_id = tb.id
        {date_where}
        GROUP BY tb.id, p.id
        ORDER BY
            daily_serial ASC,
            datetime(tb.created_at) ASC,
            tb.id ASC
        '''.format(date_where=work_where),
        query_params
    ).fetchall()
    patient_cases = [
        {
            'bill_id': row[0],
            'invoice_no': row[1],
            'created_at': row[2],
            'sample_status': row[3] or 'Pending',
            'delivery_time': row[4],
            'total_amount': float(row[5] or 0),
            'due_amount': float(row[6] or 0),
            'patient_name': row[7],
            'phone': row[8],
            'age': row[9],
            'age_unit': row[10],
            'gender': row[11],
            'patient_uhid': row[12],
            'doctor_name': row[13],
            'referred_by': row[14],
            'test_count': int(row[15] or 0),
            'completed_count': int(row[16] or 0),
            'test_names': row[17] or '',
            'daily_serial': row[18],
        }
        for row in patient_cases
    ]

    category_rows = db.execute(
        '''
        SELECT tbi.test_name, COUNT(*)
        FROM test_bill_items tbi
        JOIN test_bills tb ON tb.id = tbi.test_bill_id
        {date_where}
        GROUP BY tbi.test_name
        '''.format(date_where=date_where),
        query_params
    ).fetchall()
    category_rules = [
        ('Hematology', ('cbc', 'blood', 'hb', 'hemoglobin', 'esr', 'platelet', 'tc', 'dc')),
        ('Biochemistry', ('glucose', 'sugar', 'creatinine', 'urea', 'lipid', 'cholesterol', 'bilirubin', 'sgpt', 'sgot', 'lft', 'rft', 'uric')),
        ('Microbiology', ('culture', 'urine', 'stool', 'sputum', 'widal', 'gram')),
        ('Serology', ('hbsag', 'vdrl', 'hiv', 'antigen', 'antibody', 'crp', 'aso', 'ra factor')),
    ]
    category_colors = {
        'Hematology': '#2378ff',
        'Biochemistry': '#24c486',
        'Microbiology': '#f59e0b',
        'Serology': '#7357f6',
        'Others': '#8aa4ca',
    }
    category_counts = {name: 0 for name, _ in category_rules}
    category_counts['Others'] = 0
    for test_name, count in category_rows:
        normalized_name = (test_name or '').lower()
        matched_category = 'Others'
        for category_name, keywords in category_rules:
            if any(keyword in normalized_name for keyword in keywords):
                matched_category = category_name
                break
        category_counts[matched_category] += int(count or 0)
    category_total = sum(category_counts.values()) or 0
    test_categories = [
        {
            'name': name,
            'count': count,
            'percent': round((count / category_total) * 100) if category_total else 0,
            'color': category_colors[name],
        }
        for name, count in category_counts.items()
        if count > 0
    ]

    ready_to_deliver_count = db.execute(
        '''
        SELECT COUNT(DISTINCT tb.id)
        FROM test_bills tb
        JOIN test_bill_items tbi ON tbi.test_bill_id = tb.id
        {date_where}
        {where_joiner} tb.sample_status = 'Collected'
          AND NULLIF(TRIM(COALESCE(tbi.result_value, '')), '') IS NOT NULL
        '''.format(
            date_where=date_where,
            where_joiner='AND' if date_where else 'WHERE'
        ),
        query_params
    ).fetchone()[0]
    pending_summary = [
        {'label': 'Sample Pending', 'value': int(totals[2] or 0), 'icon': 'fas fa-hourglass-half', 'tone': 'amber'},
        {'label': 'Sample Collected', 'value': int(totals[3] or 0), 'icon': 'fas fa-vial-circle-check', 'tone': 'blue'},
        {'label': 'Awaiting Result', 'value': open_result_items, 'icon': 'fas fa-file-circle-question', 'tone': 'purple'},
        {'label': 'Ready to Deliver', 'value': int(ready_to_deliver_count or 0), 'icon': 'fas fa-file-circle-check', 'tone': 'green'},
    ]

    trend_rows = db.execute(
        '''
        SELECT date(created_at), COUNT(*), COALESCE(SUM(total_amount), 0)
        FROM test_bills
        {bill_active_where}
        GROUP BY date(created_at)
        ORDER BY date(created_at) DESC
        LIMIT 14
        '''.format(bill_active_where=bill_active_where)
    ).fetchall()
    trend_points = [
        {
            'date': row[0],
            'label': format_date_display(row[0]),
            'invoices': int(row[1] or 0),
            'revenue': float(row[2] or 0),
        }
        for row in reversed(trend_rows)
    ]

    recent_reports = db.execute(
        '''
        SELECT tb.id, tb.invoice_no, p.name, tbi.test_name, tbi.result_updated_at, tb.sample_status, tbi.id
        FROM test_bill_items tbi
        JOIN test_bills tb ON tb.id = tbi.test_bill_id
        JOIN patients p ON p.id = tb.patient_id
        {date_where}
        AND NULLIF(TRIM(COALESCE(tbi.result_value, '')), '') IS NOT NULL
        ORDER BY datetime(tbi.result_updated_at) DESC, tbi.id DESC
        LIMIT 8
        '''.format(date_where=date_where),
        query_params
    ).fetchall()
    recent_reports = [
        {
            'bill_id': row[0],
            'invoice_no': row[1],
            'patient_name': row[2],
            'test_name': row[3],
            'updated_at': row[4],
            'sample_status': row[5] or 'Pending',
            'item_id': row[6],
        }
        for row in recent_reports
    ]

    pathology_orders = [
        {
            'item_id': row[0],
            'bill_id': row[1],
            'invoice_no': row[2],
            'created_at': row[3],
            'doctor_name': row[4],
            'referred_by': row[5],
            'sample_status': row[6] or 'Pending',
            'delivery_time': row[7],
            'total_amount': float(row[8] or 0),
            'due_amount': float(row[9] or 0),
            'patient_name': row[10],
            'phone': row[11],
            'age': row[12],
            'age_unit': row[13],
            'gender': row[14],
            'patient_uhid': row[15],
            'test_name': row[16],
            'price': float(row[17] or 0),
            'result_value': row[18] or '',
            'result_note': row[19] or '',
            'result_updated_at': row[20] or '',
            'result_updated_by': row[21] or '',
            'patient_test_serial': row[22],
            'reference_ranges': row[23],
            'test_category': row[24],
            'patient_id': row[25],
            'print_count': row[26], 'printed_at': row[27], 'printed_by': row[28],
        }
        for row in pathology_orders
    ]

    from .additional_tests import group_pathology_cases
    patient_cases = group_pathology_cases(patient_cases, pathology_orders)
    from .semen_analysis import GROUPS as semen_groups, TEST_NAMES as semen_names
    from .urine_analysis import GROUPS as urine_groups, TEST_NAMES as urine_names

    return render_template(
        'pathology_dashboard.html',
        semen_groups=semen_groups, semen_names=semen_names,
        urine_groups=urine_groups, urine_names=urine_names,
        profile_name=profile_name,
        admin=isadmin(),
        selected_date=selected_date,
        date_label=date_label,
        selected_item=request.args.get('selected_item', '').strip(),
        available_tests=available_tests,
        total_bills=total_bills,
        total_patients=total_patients,
        total_test_items=total_test_items,
        resulted_items=resulted_items,
        open_result_items=open_result_items,
        total_revenue=float(totals[0] or 0),
        total_due=float(totals[1] or 0),
        pending_count=int(totals[2] or 0),
        collected_count=int(totals[3] or 0),
        delivered_count=int(totals[4] or 0),
        trend_points=trend_points,
        pending_summary=pending_summary,
        test_categories=test_categories,
        recent_reports=recent_reports,
        patient_cases=patient_cases,
        pathology_orders=pathology_orders,
    )


def update_pathology_status(test_bill_id):
    """Update sample/report status for one test invoice from Pathology."""
    if not isadmin() and not isuser():
        return redirect(url_for('login'))

    selected_date = request.form.get('selected_date', '').strip()
    sample_status = request.form.get('sample_status', '').strip()
    redirect_args = {'date': selected_date} if selected_date else {}
    if sample_status not in ('Pending', 'Collected', 'Delivered'):
        return redirect(url_for('pathology_dashboard', **redirect_args))

    from .models import TestBill
    from .additional_tests import active_family
    with transaction.atomic():
        bill = TestBill.objects.select_for_update().filter(pk=test_bill_id).first()
        if not bill or not active_family(bill.parent_bill_id or bill.pk).filter(pk=bill.pk).exists():
            return redirect(url_for('pathology_dashboard', **redirect_args))
        if bill.parent_bill_id and request.form.get('sample_action'):
            if bill.sample_status != 'Pending' or sample_status != 'Collected':
                return redirect(url_for('pathology_dashboard', **redirect_args))
            action = request.form.get('sample_action')
            if action not in ('reuse', 'collected'):
                return redirect(url_for('pathology_dashboard', **redirect_args))
            note = 'Existing sample confirmed suitable' if action == 'reuse' else 'New sample collected'
            actor = get_current_actor()
            note += f' by {actor[2]} on {current_timestamp_text()}'
            bill.sample_status = 'Collected'
            bill.remarks = f'{bill.remarks} | {note}' if bill.remarks else note
            bill.save(update_fields=['sample_status', 'remarks'])
            add_system_log(f'{note} for additional invoice {bill.invoice_no}', bill.patient_id, actor)
            selected_item = request.form.get('selected_item', '')
            if selected_item.isdigit():
                redirect_args['selected_item'] = selected_item
            return redirect(url_for('pathology_dashboard', **redirect_args))

    db.execute(
        'UPDATE test_bills SET sample_status = ? WHERE id = ?',
        (sample_status, test_bill_id)
    )
    db.commit()
    return redirect(url_for('pathology_dashboard', **redirect_args))


def save_pathology_result(test_item_id):
    """Save the entered result value for one billed pathology test item."""
    if not isadmin() and not isuser():
        return redirect(url_for('login'))

    selected_date = request.form.get('selected_date', '').strip()
    result_value = request.form.get('result_value', '').strip()
    result_note = request.form.get('result_note', '').strip()
    actor = get_current_actor()
    actor_name = actor[2]
    redirect_args = {'date': selected_date} if selected_date else {}

    test_item = db.execute(
        '''
        SELECT tbi.id, tbi.test_name, tb.patient_id, tb.invoice_no, tb.id,
               NULLIF(TRIM(COALESCE(tbi.result_value, '')), '')
        FROM test_bill_items tbi
        JOIN test_bills tb ON tb.id = tbi.test_bill_id
        WHERE tbi.id = ?
        ''',
        (test_item_id,)
    ).fetchone()
    if not test_item:
        return redirect(url_for('pathology_dashboard', **redirect_args))

    if test_item[5] is not None:
        if request.form.get('result_action') == 'save':
            return redirect(url_for('pathology_dashboard', selected_item=test_item_id, **redirect_args))
        return redirect(url_for('pathology_result_print', test_item_id=test_item_id))

    from . import semen_analysis, urine_analysis
    structured = (semen_analysis if semen_analysis.is_semen_analysis(test_item[1])
                  else urine_analysis if urine_analysis.is_urine_analysis(test_item[1]) else None)
    if structured:
        try:
            result_value = structured.serialize_result(request.form)
        except ValueError as exc:
            return jsonify({'error': str(exc)}), 400

    db.execute(
        '''
        UPDATE test_bill_items
        SET result_value = ?,
            result_note = ?,
            result_updated_at = CASE
                WHEN ? = '' THEN NULL
                ELSE datetime('now', '+6 hours')
            END,
            result_updated_by = CASE
                WHEN ? = '' THEN NULL
                ELSE ?
            END
        WHERE id = ?
        ''',
        (result_value, result_note, result_value, result_value, actor_name, test_item_id)
    )
    if result_value:
        add_system_log(f"Pathology result saved for {test_item[1]} on invoice {test_item[3]}", test_item[2], actor)
    else:
        add_system_log(f"Pathology result cleared for {test_item[1]} on invoice {test_item[3]}", test_item[2], actor)

    db.commit()
    if result_value and request.form.get('result_action') != 'save':
        return redirect(url_for('pathology_result_print', test_item_id=test_item_id))
    redirect_args['selected_item'] = test_item_id
    return redirect(url_for('pathology_dashboard', **redirect_args))


def pathology_result_print(test_item_id):
    """Printable laboratory result report for one selected pathology test."""
    if not isadmin() and not isuser():
        return redirect(url_for('login'))

    if request.method == 'POST':
        from .models import TestBillItem
        from django.db.models import F
        with transaction.atomic():
            item = TestBillItem.objects.select_for_update().filter(pk=test_item_id).first()
            if not item or not (item.result_value or '').strip():
                return jsonify({'error': 'A saved result is required before printing.'}), 400
            actor = get_current_actor()
            printed_at = current_timestamp_text()
            TestBillItem.objects.filter(pk=item.pk).update(
                result_print_count=F('result_print_count') + 1,
                result_printed_at=printed_at, result_printed_by=actor[2],
            )
            add_system_log(
                f'Pathology report print requested for {item.test_name} on invoice {item.test_bill.invoice_no}',
                item.test_bill.patient_id, actor,
            )
        return jsonify({'printed': True, 'printed_at': printed_at, 'printed_by': actor[2]})

    report = db.execute(
        '''
        SELECT tb.id, tb.invoice_no, tb.created_at, tb.doctor_name, tb.referred_by,
               tb.sample_status, tb.delivery_time, p.name, p.age,
               COALESCE(NULLIF(p.age_unit, ''), 'Y'), p.gender, p.phone,
               COALESCE(p.source_patient_id, p.id) AS patient_uhid
        FROM test_bills tb
        JOIN patients p ON p.id = tb.patient_id
        JOIN test_bill_items selected_item ON selected_item.test_bill_id = tb.id
        WHERE selected_item.id = ?
        ''', (test_item_id,)
    ).fetchone()
    if not report:
        return redirect(url_for('pathology_dashboard'))

    item_rows = db.execute(
        '''
        SELECT tbi.test_name, tbi.result_value, tbi.result_note,
               tbi.result_updated_at, tbi.result_updated_by,
               COALESCE(NULLIF(s.sample_type, ''), 'Not specified'),
               COALESCE(NULLIF(s.test_category, ''), 'Laboratory Investigation'),
               COALESCE(NULLIF(s.unit, ''), '-'),
               COALESCE(NULLIF(s.reference_ranges, ''), '-')
        FROM test_bill_items tbi
        LEFT JOIN services s ON s.id = tbi.service_id
        WHERE tbi.id = ?
        ''', (test_item_id,)
    ).fetchall()
    items = [
        {
            'test_name': row[0], 'result': row[1] or 'Pending',
            'methodology': row[2] or '-', 'updated_at': row[3] or '',
            'updated_by': row[4] or '', 'sample_type': row[5],
            'category': row[6], 'unit': row[7], 'reference_ranges': row[8],
        }
        for row in item_rows
    ]
    completed_items = [item for item in items if item['result'] != 'Pending']
    from .semen_analysis import report_groups
    from .urine_analysis import report_groups as urine_report_groups
    for item in items:
        item['semen_groups'] = report_groups(item['test_name'], item['result'])
        item['urine_groups'] = urine_report_groups(item['test_name'], item['result'])
    latest_result_at = max((item['updated_at'] for item in completed_items), default=report[2] or '')
    verified_by = next((item['updated_by'] for item in reversed(completed_items) if item['updated_by']), get_current_actor()[2])

    from .pathology_print_settings import pathology_signatories
    from .report_barcodes import laboratory_barcode
    response = render_template(
        'pathology_result_print.html', report=report, items=items,
        laboratory_barcode=laboratory_barcode(report[1]),
        pathology_signatories=pathology_signatories(),
        latest_result_at=latest_result_at, verified_by=verified_by,
        printed_by=get_current_actor()[2],
        preview_only=request.args.get('preview') == '1',
        pathology_return_url=url_for(
            'pathology_dashboard', date=(report[2] or '')[:10], selected_item=test_item_id,
        ),
    )
    from django.utils.cache import add_never_cache_headers
    add_never_cache_headers(response)
    return response


def medicine_stock_dashboard():
    """Medicine stock dashboard for accounts granted stock permission."""
    from .models import MedicineSupplier
    admin_checker, user_checker = _current_account_rows()

    if not (isadmin() or isuser()):
        return redirect(url_for('login'))
    if admin_checker and admin_checker[0] == session.get('user_id'):
        profile_name = admin_checker[1]
    else:
        profile_name = user_checker[1]

    transaction_rows = db.execute(
        '''
        SELECT id, medicine_name, batch_no, unit_type, transaction_type, quantity, price, transaction_date, note, created_by, created_at
        FROM medicine_transactions
        ORDER BY transaction_date ASC, id ASC
        '''
    ).fetchall()

    transactions = [
        {
            'id': row[0],
            'medicine_name': row[1],
            'batch_no': row[2],
            'unit_type': row[3],
            'transaction_type': row[4],
            'quantity': row[5],
            'price': row[6],
            'transaction_date': row[7],
            'note': row[8] or 'No remarks added',
            'created_by': row[9],
            'created_at': row[10],
        }
        for row in transaction_rows
    ]

    error = request.args.get('message')

    if request.method == 'POST':
        if 'box_quantity' in request.form:
            from .medicine_suppliers import record_purchase
            return record_purchase()
        medicine_name = request.form.get('medicine_name', '').strip()
        batch_no = request.form.get('batch_no', '').strip()
        unit_type = request.form.get('unit_type', 'strip').strip().lower()
        transaction_type = request.form.get('transaction_type', '').strip()
        quantity = request.form.get('quantity', '').strip()
        price = request.form.get('price', '').strip()
        transaction_date = request.form.get('transaction_date', '').strip() or current_calendar_date_text()
        note = request.form.get('note', '').strip()

        try:
            quantity_value = int(quantity)
            price_value = float(price)
            if (not medicine_name or unit_type not in ('strip', 'box') or transaction_type != 'in'
                    or not 0 < quantity_value <= 2147483647 or not math.isfinite(price_value) or price_value <= 0):
                raise ValueError

            db.execute(
                '''
                INSERT INTO medicine_transactions (
                    medicine_name, batch_no, unit_type, transaction_type, quantity, price,
                    transaction_date, note, created_by, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ''',
                (
                    medicine_name,
                    batch_no or 'General',
                    unit_type,
                    transaction_type,
                    quantity_value,
                    price_value,
                    transaction_date,
                    note or 'No remarks added',
                    str(session.get('user_id')),
                    current_timestamp_text(),
                )
            )
            db.commit()
            return redirect(url_for('medicine_stock_dashboard'))
        except (ValueError, TypeError):
            if not error:
                error = 'Please enter a valid medicine name, unit, quantity, and price.'

    summary_rows = get_medicine_balance_rows()
    total_stock_in = sum(row['stock_in'] for row in summary_rows)
    total_return_in = sum(row['return_in'] for row in summary_rows)
    total_stock_out = sum(row['stock_out'] for row in summary_rows)
    active_medicines = len(summary_rows)
    low_stock_count = sum(1 for row in summary_rows if 0 < row['balance'] <= 10)
    inventory_value = sum(row['balance'] * row['latest_price'] for row in summary_rows if row['balance'] > 0)

    newest_transactions = list(reversed(transactions))
    recent_stock_in = [
        entry for entry in newest_transactions
        if entry['transaction_type'] == 'in' and not is_medicine_return_stock_note(entry['note'])
    ][:8]
    recent_return_in = [
        entry for entry in newest_transactions
        if entry['transaction_type'] == 'in' and is_medicine_return_stock_note(entry['note'])
    ][:8]
    recent_stock_out = [entry for entry in newest_transactions if entry['transaction_type'] == 'out'][:8]

    return render_template(
        "medicine_stock_dashboard.html",
        profile_name=profile_name,
        error=error,
        summary_rows=summary_rows,
        recent_stock_in=recent_stock_in,
        recent_return_in=recent_return_in,
        recent_stock_out=recent_stock_out,
        total_stock_in=total_stock_in,
        total_return_in=total_return_in,
        total_stock_out=total_stock_out,
        active_medicines=active_medicines,
        low_stock_count=low_stock_count,
        inventory_value=inventory_value,
        today=current_calendar_date_text(),
        admin=isadmin(),
        existing_medicine_names=sorted({row['medicine_name'] for row in transactions}),
        existing_supplier_names=list(MedicineSupplier.objects.order_by('name').values_list('name', flat=True)),
    )


def medicine_stock_movements(movement_type):
    """Detailed medicine stock movement pages for stock in, return in, and sold/issued."""
    if not (isadmin() or isuser()):
        return redirect(url_for('login'))
    movement_configs = {
        'stock-in': {
            'title': 'Stock In Details',
            'label': 'Stock In',
            'kicker': 'Incoming Stock',
            'icon': 'fas fa-arrow-trend-up',
            'tone': 'in',
            'empty': 'No stock-in records found.',
            'where': "transaction_type = 'in' AND LOWER(TRIM(COALESCE(note, ''))) NOT LIKE 'returned on %'",
        },
        'return-in': {
            'title': 'Return In Details',
            'label': 'Return In',
            'kicker': 'Returned Stock',
            'icon': 'fas fa-rotate-left',
            'tone': 'return',
            'empty': 'No return-in records found.',
            'where': "transaction_type = 'in' AND LOWER(TRIM(COALESCE(note, ''))) LIKE 'returned on %'",
        },
        'sold-issued': {
            'title': 'Sold / Issued Details',
            'label': 'Sold / Issued',
            'kicker': 'Outgoing Stock',
            'icon': 'fas fa-cash-register',
            'tone': 'out',
            'empty': 'No sold / issued records found.',
            'where': "transaction_type = 'out'",
        },
    }
    movement_config = movement_configs.get(movement_type)
    if not movement_config:
        return redirect(url_for('medicine_stock_dashboard'))

    selected_date = request.args.get('date', '').strip() or current_calendar_date_text()
    if selected_date:
        try:
            datetime.strptime(selected_date, '%Y-%m-%d')
        except ValueError:
            selected_date = current_calendar_date_text()
    keyword = request.args.get('q', '').strip()

    where_clauses = [movement_config['where']]
    params = []
    if selected_date:
        where_clauses.append('date(transaction_date) = ?')
        params.append(selected_date)
    if keyword:
        like_keyword = f'%{keyword}%'
        where_clauses.append(
            '''
            (
                medicine_name LIKE ?
                OR batch_no LIKE ?
                OR unit_type LIKE ?
                OR note LIKE ?
                OR created_by LIKE ?
            )
            '''
        )
        params.extend([like_keyword, like_keyword, like_keyword, like_keyword, like_keyword])

    movement_rows = db.execute(
        f'''
        SELECT id, medicine_name, batch_no, unit_type, transaction_type, quantity, price,
               transaction_date, note, created_by, created_at
        FROM medicine_transactions
        WHERE {' AND '.join(where_clauses)}
        ORDER BY date(transaction_date) DESC, datetime(created_at) DESC, id DESC
        ''',
        params
    ).fetchall()
    movements = [
        {
            'id': row[0],
            'medicine_name': row[1],
            'batch_no': row[2] or 'General',
            'unit_type': row[3] or 'strip',
            'transaction_type': row[4],
            'quantity': int(row[5] or 0),
            'price': float(row[6] or 0),
            'transaction_date': row[7],
            'note': row[8] or 'No remarks added',
            'created_by': row[9] or 'Unknown',
            'created_at': row[10],
        }
        for row in movement_rows
    ]

    from .models import MedicinePurchase
    purchase_by_entry = {p.stock_entry_id: p for p in MedicinePurchase.objects.select_related('supplier')}
    for item in movements:
        purchase = purchase_by_entry.get(item['id'])
        item.update(supplier=purchase.supplier.name if purchase else '',
                    box_quantity=purchase.box_quantity if purchase else 0,
                    strips_per_box=purchase.strips_per_box if purchase else 1)
    total_quantity = sum(item['quantity'] for item in movements)
    total_value = sum(item['quantity'] * item['price'] for item in movements)
    medicine_count = len({(item['medicine_name'], item['batch_no'], item['unit_type']) for item in movements})

    return render_template(
        'medicine_stock_movements.html',
        movement_type=movement_type,
        movement_config=movement_config,
        movements=movements,
        selected_date=selected_date,
        keyword=keyword,
        total_quantity=total_quantity,
        total_value=total_value,
        medicine_count=medicine_count,
        today=current_calendar_date_text(),
        admin=isadmin(),
    )


def medicine_sales():
    """Medicine POS sales screen - only accessible to logged-in users."""
    admin_checker, user_checker = _current_account_rows()

    if not (isadmin() or isuser()):
        return redirect(url_for('login'))

    if admin_checker and admin_checker[0] == session.get('user_id'):
        profile_name = admin_checker[1]
    else:
        profile_name = user_checker[1]

    search_query = request.args.get('q', '').strip()
    medicine_rows = get_medicine_balance_rows(positive_only=True)
    selected_customer = request.args.get('customer', '').strip()

    customers = [
        {'name': row[0], 'phone': row[1], 'address': row[2]}
        for row in db.execute(
            '''
            SELECT name, phone, address
            FROM patients
            ORDER BY id DESC
            LIMIT 8
            '''
        ).fetchall()
    ]
    selected_customer_info = next(
        (customer for customer in customers if customer['name'] == selected_customer),
        None
    )
    customer_name_value = request.args.get('customer_name', '').strip()
    customer_phone_value = request.args.get('customer_phone', '').strip()
    customer_address_value = request.args.get('customer_address', '').strip()
    if selected_customer_info:
        customer_name_value = customer_name_value or selected_customer_info['name']
        customer_phone_value = customer_phone_value or selected_customer_info['phone']
        customer_address_value = customer_address_value or selected_customer_info['address']

    cart_items = []
    for row in medicine_rows:
        price = float(row['strip_price'] or 0)
        packaged_strips = row['unit_type'] == 'strip' and row['strips_per_box'] > 1
        per_box = row['strips_per_box'] if packaged_strips else 1
        cart_items.append({
            'product': row['medicine_name'],
            'batch': row['batch_no'],
            'unit': row['unit_type'].title(),
            'available': row['balance'],
            'qty': 0,
            'price': price,
            'strip_price': price,
            'box_price': float(row['box_price']) if packaged_strips else price,
            'strips_per_box': per_box,
            'can_sell_strip': row['unit_type'] == 'strip',
            'can_sell_box': row['unit_type'] == 'box' or packaged_strips,
            'available_boxes': row['balance'] // per_box,
            'discount': 0.00,
            'total': 0.00,
        })

    subtotal = sum(item['qty'] * item['price'] for item in cart_items)
    total_discount = sum(item['discount'] for item in cart_items)
    taxable_amount = max(subtotal - total_discount, 0)
    vat_tax = 0.0
    grand_total = taxable_amount + vat_tax
    paid_amount = grand_total
    due_change = paid_amount - grand_total
    today = current_calendar_date_text()
    invoice_count = db.execute(
        "SELECT COUNT(*) FROM medicine_sales WHERE date(sale_date) = ?",
        (today,)
    ).fetchone()[0]

    return render_template(
        "medicine_sales.html",
        profile_name=profile_name,
        customers=customers,
        selected_customer=selected_customer,
        customer_name_value=customer_name_value,
        customer_phone_value=customer_phone_value,
        customer_address_value=customer_address_value,
        cart_items=cart_items,
        search_query=search_query,
        subtotal=subtotal,
        total_discount=total_discount,
        vat_tax=vat_tax,
        grand_total=grand_total,
        paid_amount=paid_amount,
        due_change=due_change,
        invoice_no=f"MS-{current_invoice_date_code()}-{invoice_count + 1:03d}",
        today=today,
        admin=isadmin(),
    )


@transaction.atomic
def save_medicine_sale():
    """Persist a medicine sale, sale items, and matching stock-out entries."""
    if not (isadmin() or isuser()):
        return jsonify({'success': False, 'error': 'Please login to save a sale.'}), 401

    if request.method != 'POST':
        return jsonify({'success': False, 'error': 'Use POST to save a sale.'}), 405, {'Allow': 'POST'}

    # Stock is a ledger rather than a row balance. Lock its table before reading
    # so simultaneous sales and stock edits cannot spend the same inventory.
    if connection.vendor == 'postgresql':
        with connection.cursor() as cursor:
            cursor.execute('LOCK TABLE medicine_transactions, medicine_sales IN SHARE ROW EXCLUSIVE MODE')

    payload = request.get_json(silent=True) or {}
    if not isinstance(payload, dict):
        return jsonify({'success': False, 'error': 'Send a sale object.'}), 400
    items = payload.get('items') or []
    if not isinstance(items, list) or not items:
        return jsonify({'success': False, 'error': 'Please add at least one item with quantity before saving.'}), 400

    cleaned_items = []
    requested_stock = {}
    stock_catalog = {(row['medicine_name'], row['batch_no'], row['unit_type']): row
                     for row in get_medicine_balance_rows()}
    for item in items:
        if not isinstance(item, dict):
            return jsonify({'success': False, 'error': 'One or more sale items are invalid.'}), 400
        try:
            medicine_name = str(item.get('product', '')).strip()
            batch_no = str(item.get('batch', '')).strip() or 'General'
            unit_type = str(item.get('unit', 'strip')).strip().lower()
            raw_quantity = item.get('quantity', 0)
            quantity = int(raw_quantity)
            unit_price = float(item.get('price', 0))
            line_discount = float(item.get('discount', 0))
            if (isinstance(raw_quantity, bool) or float(raw_quantity) != quantity
                    or not 0 < quantity <= 2147483647
                    or not all(math.isfinite(value) for value in (unit_price, line_discount))):
                raise ValueError
        except (TypeError, ValueError, OverflowError):
            return jsonify({'success': False, 'error': 'One or more sale items are invalid.'}), 400

        if not medicine_name or quantity <= 0 or unit_price < 0:
            continue
        if unit_type not in ('strip', 'box'):
            unit_type = 'strip'

        stock_unit = str(item.get('stockUnit') or unit_type).lower()
        stock_row = stock_catalog.get((medicine_name, batch_no, stock_unit))
        if unit_type == 'box' and not stock_row and not item.get('stockUnit'):
            stock_unit = 'strip'
            stock_row = stock_catalog.get((medicine_name, batch_no, stock_unit))
        multiplier = 1
        if unit_type == 'box' and stock_unit == 'strip' and stock_row and stock_row['strips_per_box'] > 1:
            multiplier = stock_row['strips_per_box']
        elif unit_type != stock_unit:
            return jsonify({'success': False, 'error': 'This medicine does not have the requested sale unit.'}), 400
        available_quantity = int(stock_row['balance']) if stock_row else 0
        stock_quantity = quantity * multiplier
        if stock_quantity > 2147483647:
            return jsonify({'success': False, 'error': 'Requested stock quantity is too large.'}), 400
        stock_key = (medicine_name, batch_no, stock_unit)
        requested_stock[stock_key] = requested_stock.get(stock_key, 0) + stock_quantity
        if requested_stock[stock_key] > available_quantity:
            return jsonify({
                'success': False,
                'error': f'Only {available_quantity} {stock_unit}(s) available for {medicine_name} batch {batch_no}.'
            }), 400

        line_discount = min(max(line_discount, 0), quantity * unit_price)
        line_total = max((quantity * unit_price) - line_discount, 0)
        cleaned_items.append({
            'medicine_name': medicine_name,
            'batch_no': batch_no,
            'unit_type': unit_type,
            'quantity': quantity,
            'unit_price': unit_price,
            'discount': line_discount,
            'line_total': line_total,
            'stock_unit_type': stock_unit,
            'stock_units_per_item': multiplier,
            'stock_quantity': stock_quantity,
        })

    if not cleaned_items:
        return jsonify({'success': False, 'error': 'Please set quantity above 0 before saving.'}), 400

    subtotal = sum(item['quantity'] * item['unit_price'] for item in cleaned_items)
    line_subtotal = sum(item['line_total'] for item in cleaned_items)
    line_discounts = sum(item['discount'] for item in cleaned_items)
    discount_type = payload.get('discountType') if payload.get('discountType') in ('flat', 'percent') else 'flat'
    try:
        discount_value = float(payload.get('discountValue') or 0)
        tax_value = float(payload.get('taxValue') or 0)
        delivery_cost = float(payload.get('deliveryCost') or 0)
        received_amount = float(payload.get('receivedAmount') or 0)
        if not all(math.isfinite(value) for value in (discount_value, tax_value, delivery_cost, received_amount)):
            raise ValueError
        discount_value, tax_value, delivery_cost, received_amount = (
            max(value, 0) for value in (discount_value, tax_value, delivery_cost, received_amount))
    except (TypeError, ValueError):
        return jsonify({'success': False, 'error': 'Payment summary contains invalid values.'}), 400

    order_discount = line_subtotal * (discount_value / 100) if discount_type == 'percent' else discount_value
    discount_amount = min(order_discount + line_discounts, subtotal)
    taxable_amount = max(line_subtotal - order_discount, 0)
    tax_type = payload.get('taxType') if payload.get('taxType') in ('none', 'flat', 'percent') else 'none'
    tax_amount = taxable_amount * (tax_value / 100) if tax_type == 'percent' else (tax_value if tax_type == 'flat' else 0)
    grand_total = taxable_amount + tax_amount + delivery_cost
    if not all(math.isfinite(value) for value in (subtotal, discount_amount, tax_amount, grand_total)):
        return jsonify({'success': False, 'error': 'Payment summary exceeds the supported amount.'}), 400
    due_amount = max(grand_total - received_amount, 0)
    change_amount = max(received_amount - grand_total, 0)
    payment_type = str(payload.get('paymentType') or 'Cash').strip() or 'Cash'
    customer_name = str(payload.get('customerName') or 'Walk-in Customer').strip() or 'Walk-in Customer'
    customer_phone = ''.join(character for character in str(payload.get('customerPhone') or '') if character.isdigit())[:11]
    customer_address = str(payload.get('customerAddress') or '').strip()
    registered_customer = db.execute(
        '''
        SELECT phone, address
        FROM patients
        WHERE name = ?
        ORDER BY id DESC
        LIMIT 1
        ''',
        (customer_name,)
    ).fetchone()
    if registered_customer:
        customer_phone = customer_phone or (registered_customer[0] or '')
        customer_address = customer_address or (registered_customer[1] or '')
    sale_date = current_calendar_date_text()
    created_at = current_timestamp_text()
    invoice_prefix = f"MS-{current_invoice_date_code()}-"
    invoice_numbers = db.execute('SELECT invoice_no FROM medicine_sales WHERE invoice_no LIKE ?',
                                (invoice_prefix + '%',)).fetchall()
    invoice_sequence = max((int(row[0][len(invoice_prefix):]) for row in invoice_numbers
                            if row[0][len(invoice_prefix):].isdigit()), default=0) + 1
    invoice_no = f"{invoice_prefix}{invoice_sequence:03d}"

    try:
        cursor = db.execute(
            '''
            INSERT INTO medicine_sales (
                invoice_no, customer_name, customer_phone, customer_address, subtotal, discount_type,
                discount_value, discount_amount, tax_type, tax_value, tax_amount,
                delivery_cost, grand_total, received_amount, due_amount, change_amount,
                payment_type, sale_date, created_by, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ''',
            (
                invoice_no, customer_name, customer_phone, customer_address, subtotal, discount_type,
                discount_value, discount_amount, tax_type, tax_value, tax_amount,
                delivery_cost, grand_total, received_amount, due_amount, change_amount,
                payment_type, sale_date, str(session.get('user_id')), created_at
            )
        )
        sale_id = cursor.lastrowid

        for item in cleaned_items:
            db.execute(
                '''
                INSERT INTO medicine_sale_items (
                    sale_id, medicine_name, batch_no, unit_type, quantity,
                    unit_price, discount, line_total, stock_unit_type, stock_units_per_item
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ''',
                (
                    sale_id, item['medicine_name'], item['batch_no'], item['unit_type'],
                    item['quantity'], item['unit_price'], item['discount'], item['line_total'],
                    item['stock_unit_type'], item['stock_units_per_item']
                )
            )
            db.execute(
                '''
                INSERT INTO medicine_transactions (
                    medicine_name, batch_no, unit_type, transaction_type, quantity, price,
                    transaction_date, note, created_by, created_at
                ) VALUES (?, ?, ?, 'out', ?, ?, ?, ?, ?, ?)
                ''',
                (
                    item['medicine_name'], item['batch_no'], item['stock_unit_type'],
                    item['stock_quantity'], item['unit_price'] / item['stock_units_per_item'], sale_date,
                    f'Sold on invoice {invoice_no}', str(session.get('user_id')), created_at
                )
            )

        db.commit()
    except sqlite3.Error:
        transaction.set_rollback(True)
        return jsonify({'success': False, 'error': 'Could not save this sale. Please try again.'}), 500

    return jsonify({
        'success': True,
        'sale': {
            'id': sale_id,
            'invoice_no': invoice_no,
            'customer_name': customer_name,
            'customer_phone': customer_phone,
            'customer_address': customer_address,
            'subtotal': subtotal,
            'discount_amount': discount_amount,
            'tax_amount': tax_amount,
            'delivery_cost': delivery_cost,
            'grand_total': grand_total,
            'received_amount': received_amount,
            'due_amount': due_amount,
            'change_amount': change_amount,
            'payment_type': payment_type,
            'sale_date': sale_date,
            'created_at': created_at,
            'print_url': url_for('medicine_sales_print', sale_id=sale_id),
            'items': cleaned_items,
        }
    })


def medicine_sales_print(sale_id):
    """Printable medicine sales invoice."""
    if not (isadmin() or isuser()):
        return redirect(url_for('login'))

    sale_row = db.execute(
        '''
        SELECT id, invoice_no, customer_name, customer_phone, customer_address, subtotal, discount_type,
               discount_value, discount_amount, tax_type, tax_value, tax_amount,
               delivery_cost, grand_total, received_amount, due_amount, change_amount,
               payment_type, sale_date, created_by, created_at
        FROM medicine_sales
        WHERE id = ?
        ''',
        (sale_id,)
    ).fetchone()

    if not sale_row:
        return redirect(url_for('medicine_sales_list', message='Medicine sale invoice not found.'))

    item_rows = db.execute(
        '''
        SELECT medicine_name, batch_no, unit_type, quantity, unit_price, discount, line_total
        FROM medicine_sale_items
        WHERE sale_id = ?
        ORDER BY id ASC
        ''',
        (sale_id,)
    ).fetchall()

    created_by_id = sale_row[19]
    if created_by_id == 'root_admin':
        prepared_by = 'Former administrator'
    else:
        prepared_user = db.execute('SELECT username FROM admins WHERE id = ?', (created_by_id,)).fetchone()
        if not prepared_user:
            prepared_user = db.execute('SELECT username FROM users WHERE id = ?', (created_by_id,)).fetchone()
        prepared_by = prepared_user[0] if prepared_user and prepared_user[0] else 'Unknown user'

    customer_phone = sale_row[3] or ''
    customer_address = sale_row[4] or ''
    if not customer_address and sale_row[2] and sale_row[2] != 'Walk-in Customer':
        registered_customer = db.execute(
            '''
            SELECT phone, address
            FROM patients
            WHERE name = ?
            ORDER BY id DESC
            LIMIT 1
            ''',
            (sale_row[2],)
        ).fetchone()
        if registered_customer:
            customer_phone = customer_phone or (registered_customer[0] or '')
            customer_address = registered_customer[1] or ''

    sale = {
        'id': sale_row[0],
        'invoice_no': sale_row[1],
        'customer_name': sale_row[2],
        'customer_phone': customer_phone,
        'customer_address': customer_address,
        'subtotal': sale_row[5],
        'discount_type': sale_row[6],
        'discount_value': sale_row[7],
        'discount_amount': sale_row[8],
        'tax_type': sale_row[9],
        'tax_value': sale_row[10],
        'tax_amount': sale_row[11],
        'delivery_cost': sale_row[12],
        'grand_total': sale_row[13],
        'received_amount': sale_row[14],
        'due_amount': sale_row[15],
        'change_amount': sale_row[16],
        'payment_type': sale_row[17],
        'sale_date': sale_row[18],
        'sale_date_display': format_invoice_date(sale_row[18]),
        'created_by': created_by_id,
        'created_at': sale_row[20],
        'created_at_display': format_invoice_datetime(sale_row[20]),
        'barcode': sale_row[1],
    }
    items = [
        {
            'medicine_name': item[0],
            'batch_no': item[1],
            'unit_type': item[2],
            'quantity': item[3],
            'unit_price': item[4],
            'discount': item[5],
            'line_total': item[6],
        }
        for item in item_rows
    ]
    printed_by = get_current_actor()[2]
    return_url = url_for('medicine_sales_list', date=sale['sale_date'])

    return render_template(
        'medicine_sales_print.html',
        sale=sale,
        items=items,
        amount_in_words=amount_to_words(sale['grand_total']),
        prepared_by=prepared_by,
        printed_by=printed_by,
        return_url=return_url
    )


@transaction.atomic
def medicine_return():
    """Return sold medicines, add stock back, and keep reports auditable."""
    if not (isadmin() or isuser()):
        return redirect(url_for('login'))

    admin_checker, user_checker = _current_account_rows()
    if admin_checker and admin_checker[0] == session.get('user_id'):
        profile_name = admin_checker[1]
    elif user_checker and user_checker[0] == session.get('user_id'):
        profile_name = user_checker[1]
    else:
        profile_name = 'User'

    message = None
    success = None
    selected_sale = None
    selected_items = []
    sale_search_results = []
    refundable_balance = 0
    invoice_query = request.args.get('invoice', '').strip()

    if request.method == 'POST':
        if connection.vendor == 'postgresql':
            with connection.cursor() as cursor:
                cursor.execute('LOCK TABLE medicine_transactions, medicine_sales, medicine_returns IN SHARE ROW EXCLUSIVE MODE')
        sale_id = request.form.get('sale_id', '').strip()
        reason = request.form.get('reason', '').strip()
        if not sale_id.isdigit():
            return redirect(url_for('medicine_return', message='Please select a valid invoice.'))

        sale_row = db.execute(
            '''
            SELECT id, invoice_no, customer_name, customer_phone,
                   grand_total, received_amount, delivery_cost
            FROM medicine_sales
            WHERE id = ?
            ''',
            (sale_id,)
        ).fetchone()
        if not sale_row:
            return redirect(url_for('medicine_return', message='Invoice not found.'))

        item_rows = db.execute(
            '''
            SELECT
                msi.id,
                msi.medicine_name,
                msi.batch_no,
                msi.unit_type,
                msi.quantity,
                msi.unit_price,
                msi.discount,
                msi.line_total,
                COALESCE((
                    SELECT SUM(mri.quantity)
                    FROM medicine_return_items mri
                    JOIN medicine_returns mr ON mr.id = mri.return_id
                    WHERE mri.sale_item_id = msi.id
                ), 0) AS returned_quantity,
                msi.stock_unit_type,
                msi.stock_units_per_item
            FROM medicine_sale_items msi
            WHERE msi.sale_id = ?
            ORDER BY msi.id ASC
            ''',
            (sale_row[0],)
        ).fetchall()

        item_by_id = {str(row[0]): row for row in item_rows}
        original_items_total = sum(float(row[7] or 0) for row in item_rows)
        # Spread invoice discounts and tax over the returned merchandise. Delivery
        # is a separate charge, and a refund must never exceed cash received.
        merchandise_total = max(float(sale_row[4] or 0) - float(sale_row[6] or 0), 0)
        refund_ratio = merchandise_total / original_items_total if original_items_total else 0
        return_items = []
        for sale_item_id in dict.fromkeys(request.form.getlist('sale_item_id')):
            row = item_by_id.get(str(sale_item_id))
            if not row:
                return redirect(url_for('medicine_return', invoice=sale_row[1], message='One of the selected medicines does not belong to this invoice.'))
            try:
                return_qty = int(request.form.get(f'return_qty_{sale_item_id}', 0) or 0)
                if return_qty < 0:
                    raise ValueError
            except (TypeError, ValueError):
                return redirect(url_for('medicine_return', invoice=sale_row[1], message='Return quantities must be whole numbers of zero or more.'))
            remaining_qty = max(int(row[4] or 0) - int(row[8] or 0), 0)
            if return_qty <= 0:
                continue
            if return_qty > remaining_qty:
                return redirect(url_for(
                    'medicine_return',
                    invoice=sale_row[1],
                    message=f'Only {remaining_qty} {row[3]}(s) can be returned for {row[1]}.'
                ))

            original_qty = max(int(row[4] or 0), 1)
            discount_per_unit = float(row[6] or 0) / original_qty
            line_total_per_unit = float(row[7] or 0) / original_qty * refund_ratio
            return_items.append({
                'sale_item_id': row[0],
                'medicine_name': row[1],
                'batch_no': row[2] or 'General',
                'unit_type': row[3] or 'strip',
                'quantity': return_qty,
                'unit_price': float(row[5] or 0),
                'discount': round(discount_per_unit * return_qty, 2),
                'line_total': round(line_total_per_unit * return_qty, 2),
                'stock_unit_type': row[9] or row[3] or 'strip',
                'stock_units_per_item': max(int(row[10] or 1), 1),
            })

        if not return_items:
            return redirect(url_for('medicine_return', invoice=sale_row[1], message='Enter at least one return quantity.'))

        return_date = current_calendar_date_text()
        created_at = current_timestamp_text()
        return_prefix = f"MR-{current_invoice_date_code()}-"
        return_numbers = db.execute('SELECT return_no FROM medicine_returns WHERE return_no LIKE ?',
                                    (return_prefix + '%',)).fetchall()
        return_sequence = max((int(row[0][len(return_prefix):]) for row in return_numbers
                               if row[0][len(return_prefix):].isdigit()), default=0) + 1
        return_no = f"{return_prefix}{return_sequence:03d}"
        subtotal = sum(item['quantity'] * item['unit_price'] for item in return_items)
        discount_amount = sum(item['discount'] for item in return_items)
        previous_refunds = db.execute('SELECT COALESCE(SUM(refund_amount), 0) FROM medicine_returns WHERE sale_id=?',
                                     (sale_row[0],)).fetchone()[0]
        remaining_paid = max(min(float(sale_row[5] or 0), float(sale_row[4] or 0)) - float(previous_refunds or 0), 0)
        refund_amount = round(min(sum(item['line_total'] for item in return_items), remaining_paid), 2)

        try:
            cursor = db.execute(
                '''
                INSERT INTO medicine_returns (
                    return_no, sale_id, invoice_no, customer_name, customer_phone,
                    reason, subtotal, discount_amount, refund_amount, return_date,
                    created_by, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ''',
                (
                    return_no, sale_row[0], sale_row[1], sale_row[2], sale_row[3],
                    reason, subtotal, discount_amount, refund_amount, return_date,
                    str(session.get('user_id')), created_at
                )
            )
            return_id = cursor.lastrowid
            for item in return_items:
                db.execute(
                    '''
                    INSERT INTO medicine_return_items (
                        return_id, sale_item_id, medicine_name, batch_no, unit_type,
                        quantity, unit_price, discount, line_total
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ''',
                    (
                        return_id, item['sale_item_id'], item['medicine_name'], item['batch_no'],
                        item['unit_type'], item['quantity'], item['unit_price'],
                        item['discount'], item['line_total']
                    )
                )
                db.execute(
                    '''
                    INSERT INTO medicine_transactions (
                        medicine_name, batch_no, unit_type, transaction_type, quantity, price,
                        transaction_date, note, created_by, created_at
                    ) VALUES (?, ?, ?, 'in', ?, ?, ?, ?, ?, ?)
                    ''',
                    (
                        item['medicine_name'], item['batch_no'], item['stock_unit_type'],
                        item['quantity'] * item['stock_units_per_item'],
                        item['unit_price'] / item['stock_units_per_item'], return_date,
                        f'Returned on {return_no} from invoice {sale_row[1]}',
                        str(session.get('user_id')), created_at
                    )
                )
            db.commit()
            add_system_log(f'Medicine return {return_no} saved for invoice {sale_row[1]}')
            return redirect(url_for('medicine_return', invoice=sale_row[1], success=f'{return_no} saved. Stock and reports updated.'))
        except sqlite3.Error:
            transaction.set_rollback(True)
            return redirect(url_for('medicine_return', invoice=sale_row[1], message='Could not save medicine return. Please try again.'))

    if invoice_query:
        selected_sale = db.execute(
            '''
            SELECT id, invoice_no, customer_name, customer_phone, customer_address,
                   grand_total, sale_date, created_at, received_amount, delivery_cost
            FROM medicine_sales
            WHERE invoice_no = ? OR CAST(id AS TEXT) = ?
            ORDER BY id DESC
            LIMIT 1
            ''',
            (invoice_query, invoice_query)
        ).fetchone()
        if not selected_sale:
            search_term = f'%{invoice_query}%'
            sale_search_results = db.execute(
                '''
                SELECT id, invoice_no, customer_name, customer_phone, customer_address,
                       grand_total, sale_date, created_at, received_amount, delivery_cost
                FROM medicine_sales
                WHERE LOWER(customer_name) LIKE LOWER(?) OR customer_phone LIKE ? OR LOWER(invoice_no) LIKE LOWER(?)
                ORDER BY datetime(created_at) DESC, id DESC
                LIMIT 12
                ''',
                (search_term, search_term, search_term)
            ).fetchall()
            if len(sale_search_results) == 1:
                selected_sale = sale_search_results[0]
        if selected_sale:
            item_rows = db.execute(
                '''
                SELECT
                    msi.id,
                    msi.medicine_name,
                    msi.batch_no,
                    msi.unit_type,
                    msi.quantity,
                    msi.unit_price,
                    msi.discount,
                    msi.line_total,
                    COALESCE((
                        SELECT SUM(mri.quantity)
                        FROM medicine_return_items mri
                        JOIN medicine_returns mr ON mr.id = mri.return_id
                        WHERE mri.sale_item_id = msi.id
                    ), 0) AS returned_quantity
                FROM medicine_sale_items msi
                WHERE msi.sale_id = ?
                ORDER BY msi.id ASC
                ''',
                (selected_sale[0],)
            ).fetchall()
            original_total = sum(float(row[7] or 0) for row in item_rows)
            merchandise_total = max(float(selected_sale[5] or 0) - float(selected_sale[9] or 0), 0)
            refund_ratio = merchandise_total / original_total if original_total else 0
            refunded = db.execute('SELECT COALESCE(SUM(refund_amount), 0) FROM medicine_returns WHERE sale_id=?',
                                  (selected_sale[0],)).fetchone()[0]
            refundable_balance = max(min(float(selected_sale[8] or 0), float(selected_sale[5] or 0)) - float(refunded or 0), 0)
            for row in item_rows:
                sold_qty = int(row[4] or 0)
                returned_qty = int(row[8] or 0)
                remaining_qty = max(sold_qty - returned_qty, 0)
                unit_refund = float(row[7] or 0) / max(sold_qty, 1) * refund_ratio
                selected_items.append({
                    'id': row[0],
                    'medicine_name': row[1],
                    'batch_no': row[2],
                    'unit_type': row[3],
                    'sold_quantity': sold_qty,
                    'returned_quantity': returned_qty,
                    'remaining_quantity': remaining_qty,
                    'unit_price': float(row[5] or 0),
                    'discount': float(row[6] or 0),
                    'line_total': float(row[7] or 0),
                    'unit_refund': unit_refund,
                })
        else:
            if sale_search_results:
                message = 'Select a matching invoice to continue the return.'
            else:
                message = 'No medicine sale invoice, customer name, or phone number found.'

    recent_returns = db.execute(
        '''
        SELECT return_no, invoice_no, customer_name, refund_amount, return_date, created_at
        FROM medicine_returns
        ORDER BY datetime(created_at) DESC, id DESC
        LIMIT 12
        '''
    ).fetchall()

    return render_template(
        'medicine_return.html',
        profile_name=profile_name,
        invoice_query=invoice_query,
        selected_sale=selected_sale,
        selected_items=selected_items,
        refundable_balance=refundable_balance,
        sale_search_results=sale_search_results,
        recent_returns=recent_returns,
        message=message or request.args.get('message'),
        success=success or request.args.get('success'),
        admin=isadmin(),
    )


def build_medicine_sales_list_report(selected_date):
    """Return daily sales, return, and medicine summary data for list and print views."""
    sales_rows = db.execute(
        '''
        SELECT id, invoice_no, customer_name, customer_phone, customer_address, subtotal, discount_amount,
               tax_amount, delivery_cost, grand_total, received_amount, due_amount,
               change_amount, payment_type, sale_date, created_at
        FROM medicine_sales
        WHERE date(sale_date) = ?
        ORDER BY created_at DESC, id DESC
        ''',
        (selected_date,)
    ).fetchall()

    sales = []
    medicine_summary_map = {}
    total_medicine_quantity = 0
    total_line_items = 0

    for row in sales_rows:
        item_rows = db.execute(
            '''
            SELECT medicine_name, batch_no, unit_type, quantity, unit_price, discount, line_total
            FROM medicine_sale_items
            WHERE sale_id = ?
            ORDER BY id ASC
            ''',
            (row[0],)
        ).fetchall()
        sale_items = []
        for item in item_rows:
            quantity = int(item[3] or 0)
            unit_price = float(item[4] or 0)
            discount = float(item[5] or 0)
            line_total = float(item[6] or 0)
            sale_item = {
                'medicine_name': item[0],
                'batch_no': item[1],
                'unit_type': item[2],
                'quantity': quantity,
                'unit_price': unit_price,
                'discount': discount,
                'line_total': line_total,
            }
            sale_items.append(sale_item)
            total_medicine_quantity += quantity
            total_line_items += 1

            summary_key = (
                sale_item['medicine_name'] or 'Unknown Medicine',
                sale_item['batch_no'] or '-',
                sale_item['unit_type'] or '-',
            )
            if summary_key not in medicine_summary_map:
                medicine_summary_map[summary_key] = {
                    'medicine_name': summary_key[0],
                    'batch_no': summary_key[1],
                    'unit_type': summary_key[2],
                    'quantity': 0,
                    'gross_amount': 0.0,
                    'discount_amount': 0.0,
                    'net_amount': 0.0,
                    'invoice_count': set(),
                }
            medicine_summary_map[summary_key]['quantity'] += quantity
            medicine_summary_map[summary_key]['gross_amount'] += quantity * unit_price
            medicine_summary_map[summary_key]['discount_amount'] += discount
            medicine_summary_map[summary_key]['net_amount'] += line_total
            medicine_summary_map[summary_key]['invoice_count'].add(row[1])

        sales.append({
            'id': row[0],
            'invoice_no': row[1],
            'customer_name': row[2],
            'customer_phone': row[3],
            'customer_address': row[4],
            'subtotal': float(row[5] or 0),
            'discount_amount': float(row[6] or 0),
            'tax_amount': float(row[7] or 0),
            'delivery_cost': float(row[8] or 0),
            'grand_total': float(row[9] or 0),
            'received_amount': float(row[10] or 0),
            'due_amount': float(row[11] or 0),
            'change_amount': float(row[12] or 0),
            'payment_type': row[13],
            'sale_date': row[14],
            'created_at': row[15],
            'items': sale_items,
        })

    return_rows = db.execute(
        '''
        SELECT return_no, invoice_no, customer_name, customer_phone, subtotal,
               discount_amount, refund_amount, reason, return_date, created_at
        FROM medicine_returns
        WHERE date(return_date) = ?
        ORDER BY created_at DESC, id DESC
        ''',
        (selected_date,)
    ).fetchall()
    returns = [
        {
            'return_no': row[0],
            'invoice_no': row[1],
            'customer_name': row[2],
            'customer_phone': row[3],
            'subtotal': float(row[4] or 0),
            'discount_amount': float(row[5] or 0),
            'refund_amount': float(row[6] or 0),
            'reason': row[7],
            'return_date': row[8],
            'created_at': row[9],
        }
        for row in return_rows
    ]
    total_returns = sum(item['refund_amount'] for item in returns)
    medicine_summary = []
    for item in medicine_summary_map.values():
        item['invoice_count'] = len(item['invoice_count'])
        medicine_summary.append(item)
    medicine_summary.sort(key=lambda item: item['medicine_name'].lower())

    return {
        'sales': sales,
        'returns': returns,
        'medicine_summary': medicine_summary,
        'total_sales': sum(sale['grand_total'] for sale in sales) - total_returns,
        'gross_sales': sum(sale['subtotal'] for sale in sales),
        'total_discount': sum(sale['discount_amount'] for sale in sales),
        'total_returns': total_returns,
        'total_due': sum(sale['due_amount'] for sale in sales),
        'sales_count': len(sales),
        'return_count': len(returns),
        'total_line_items': total_line_items,
        'total_medicine_quantity': total_medicine_quantity,
    }


def medicine_sales_list():
    """Date-wise medicine sales list."""
    admin_checker, user_checker = _current_account_rows()

    if not (isadmin() or isuser()):
        return redirect(url_for('login'))

    if admin_checker and admin_checker[0] == session.get('user_id'):
        profile_name = admin_checker[1]
    else:
        profile_name = user_checker[1]

    selected_date = request.args.get('date', '').strip() or current_calendar_date_text()
    report_data = build_medicine_sales_list_report(selected_date)

    return render_template(
        "medicine_sales_list.html",
        profile_name=profile_name,
        selected_date=selected_date,
        admin=isadmin(),
        **report_data,
    )


def medicine_sales_list_print():
    """Printable daily medicine sales list."""
    if not (isadmin() or isuser()):
        return redirect(url_for('login'))

    selected_date = request.args.get('date', '').strip() or current_calendar_date_text()
    _, _, profile_name = get_current_actor()
    report_data = build_medicine_sales_list_report(selected_date)

    return render_template(
        "medicine_sales_list_print.html",
        profile_name=profile_name,
        selected_date=selected_date,
        return_url=url_for('medicine_sales_list', date=selected_date),
        **report_data,
    )


def medicine_monthly_report():
    """Monthly medicine sales report for admins and permitted users."""
    if not (isadmin() or isuser()):
        return redirect(url_for('login'))
    if isuser() and not user_has_any_page(ENDPOINT_PERMISSIONS['medicine_monthly_report']):
        return redirect(url_for('login'))

    admin_checker, user_checker = _current_account_rows()
    if admin_checker and admin_checker[0] == session.get('user_id'):
        profile_name = admin_checker[1]
    elif user_checker and user_checker[0] == session.get('user_id'):
        profile_name = user_checker[1]
    else:
        profile_name = 'User'

    selected_month = request.args.get('month', '').strip() or current_calendar_month_text()
    try:
        month_start = datetime.strptime(selected_month, '%Y-%m')
    except ValueError:
        month_start = current_app_datetime().replace(day=1)
        selected_month = month_start.strftime('%Y-%m')

    next_month = (month_start.replace(day=28) + timedelta(days=4)).replace(day=1)
    month_start_text = month_start.strftime('%Y-%m-%d')
    next_month_text = next_month.strftime('%Y-%m-%d')
    report_month_label = month_start.strftime('%B %Y')

    summary_row = db.execute(
        '''
        SELECT
            COUNT(*) AS invoice_count,
            COALESCE(SUM(subtotal), 0) AS gross_sales,
            COALESCE(SUM(discount_amount), 0) AS discount_amount,
            COALESCE(SUM(tax_amount), 0) AS tax_amount,
            COALESCE(SUM(delivery_cost), 0) AS delivery_cost,
            COALESCE(SUM(grand_total), 0) AS net_sales,
            COALESCE(SUM(received_amount), 0) AS received_amount,
            COALESCE(SUM(due_amount), 0) AS due_amount
        FROM medicine_sales
        WHERE date(sale_date) >= ? AND date(sale_date) < ?
        ''',
        (month_start_text, next_month_text)
    ).fetchone()

    return_summary_row = db.execute(
        '''
        SELECT
            COUNT(*) AS return_count,
            COALESCE(SUM(subtotal), 0) AS returned_subtotal,
            COALESCE(SUM(discount_amount), 0) AS returned_discount,
            COALESCE(SUM(refund_amount), 0) AS refund_amount
        FROM medicine_returns
        WHERE date(return_date) >= ? AND date(return_date) < ?
        ''',
        (month_start_text, next_month_text)
    ).fetchone()

    item_summary_row = db.execute(
        '''
        SELECT
            COALESCE(SUM(quantity), 0) AS total_units,
            COUNT(DISTINCT medicine_name || '|' || batch_no || '|' || unit_type) AS product_count
        FROM (
            SELECT msi.medicine_name, msi.batch_no, msi.unit_type, msi.quantity
            FROM medicine_sale_items msi
            JOIN medicine_sales ms ON ms.id = msi.sale_id
            WHERE date(ms.sale_date) >= ? AND date(ms.sale_date) < ?
            UNION ALL
            SELECT mri.medicine_name, mri.batch_no, mri.unit_type, -mri.quantity
            FROM medicine_return_items mri
            JOIN medicine_returns mr ON mr.id = mri.return_id
            WHERE date(mr.return_date) >= ? AND date(mr.return_date) < ?
        )
        ''',
        (month_start_text, next_month_text, month_start_text, next_month_text)
    ).fetchone()

    product_rows_raw = db.execute(
        '''
        WITH product_activity AS (
            SELECT
                msi.medicine_name,
                msi.batch_no,
                msi.unit_type,
                ms.id AS document_id,
                msi.quantity AS quantity,
                msi.unit_price AS unit_price,
                msi.quantity * msi.unit_price AS gross_amount,
                msi.discount AS discount_amount,
                msi.line_total AS net_amount
            FROM medicine_sale_items msi
            JOIN medicine_sales ms ON ms.id = msi.sale_id
            WHERE date(ms.sale_date) >= ? AND date(ms.sale_date) < ?
            UNION ALL
            SELECT
                mri.medicine_name,
                mri.batch_no,
                mri.unit_type,
                -mr.id AS document_id,
                -mri.quantity AS quantity,
                mri.unit_price AS unit_price,
                -(mri.quantity * mri.unit_price) AS gross_amount,
                -mri.discount AS discount_amount,
                -mri.line_total AS net_amount
            FROM medicine_return_items mri
            JOIN medicine_returns mr ON mr.id = mri.return_id
            WHERE date(mr.return_date) >= ? AND date(mr.return_date) < ?
        )
        SELECT
            medicine_name,
            batch_no,
            unit_type,
            COUNT(DISTINCT document_id) AS invoice_count,
            SUM(quantity) AS quantity,
            AVG(unit_price) AS avg_price,
            SUM(gross_amount) AS gross_amount,
            SUM(discount_amount) AS discount_amount,
            SUM(net_amount) AS net_amount
        FROM product_activity
        GROUP BY medicine_name, batch_no, unit_type
        HAVING SUM(quantity) != 0 OR SUM(net_amount) != 0
        ORDER BY net_amount DESC, quantity DESC, medicine_name ASC
        ''',
        (month_start_text, next_month_text, month_start_text, next_month_text)
    ).fetchall()

    daily_rows_raw = db.execute(
        '''
        WITH daily_activity AS (
            SELECT
                date(sale_date) AS sale_day,
                1 AS invoice_count,
                grand_total AS net_sales,
                received_amount AS received_amount,
                due_amount AS due_amount
            FROM medicine_sales
            WHERE date(sale_date) >= ? AND date(sale_date) < ?
            UNION ALL
            SELECT
                date(return_date) AS sale_day,
                0 AS invoice_count,
                -refund_amount AS net_sales,
                -refund_amount AS received_amount,
                0 AS due_amount
            FROM medicine_returns
            WHERE date(return_date) >= ? AND date(return_date) < ?
        )
        SELECT
            sale_day,
            COALESCE(SUM(invoice_count), 0) AS invoice_count,
            COALESCE(SUM(net_sales), 0) AS net_sales,
            COALESCE(SUM(received_amount), 0) AS received_amount,
            COALESCE(SUM(due_amount), 0) AS due_amount
        FROM daily_activity
        GROUP BY sale_day
        ORDER BY sale_day ASC
        ''',
        (month_start_text, next_month_text, month_start_text, next_month_text)
    ).fetchall()

    date_product_rows_raw = db.execute(
        '''
        WITH date_product_activity AS (
            SELECT
                date(ms.sale_date) AS sale_day,
                msi.medicine_name,
                msi.batch_no,
                msi.unit_type,
                ms.id AS document_id,
                msi.quantity AS quantity,
                msi.quantity * msi.unit_price AS gross_amount,
                msi.discount AS discount_amount,
                msi.line_total AS net_amount
            FROM medicine_sale_items msi
            JOIN medicine_sales ms ON ms.id = msi.sale_id
            WHERE date(ms.sale_date) >= ? AND date(ms.sale_date) < ?
            UNION ALL
            SELECT
                date(mr.return_date) AS sale_day,
                mri.medicine_name,
                mri.batch_no,
                mri.unit_type,
                -mr.id AS document_id,
                -mri.quantity AS quantity,
                -(mri.quantity * mri.unit_price) AS gross_amount,
                -mri.discount AS discount_amount,
                -mri.line_total AS net_amount
            FROM medicine_return_items mri
            JOIN medicine_returns mr ON mr.id = mri.return_id
            WHERE date(mr.return_date) >= ? AND date(mr.return_date) < ?
        )
        SELECT
            sale_day,
            medicine_name,
            batch_no,
            unit_type,
            COUNT(DISTINCT document_id) AS invoice_count,
            SUM(quantity) AS quantity,
            SUM(gross_amount) AS gross_amount,
            SUM(discount_amount) AS discount_amount,
            SUM(net_amount) AS net_amount
        FROM date_product_activity
        GROUP BY sale_day, medicine_name, batch_no, unit_type
        HAVING SUM(quantity) != 0 OR SUM(net_amount) != 0
        ORDER BY sale_day ASC, medicine_name ASC, batch_no ASC, unit_type ASC
        ''',
        (month_start_text, next_month_text, month_start_text, next_month_text)
    ).fetchall()

    report_summary = {
        'invoice_count': int(summary_row[0] or 0),
        'return_count': int(return_summary_row[0] or 0),
        'return_amount': float(return_summary_row[3] or 0),
        'gross_sales': float(summary_row[1] or 0) - float(return_summary_row[1] or 0),
        'discount_amount': float(summary_row[2] or 0) - float(return_summary_row[2] or 0),
        'tax_amount': float(summary_row[3] or 0),
        'delivery_cost': float(summary_row[4] or 0),
        'net_sales': float(summary_row[5] or 0) - float(return_summary_row[3] or 0),
        'received_amount': float(summary_row[6] or 0) - float(return_summary_row[3] or 0),
        'due_amount': float(summary_row[7] or 0),
        'total_units': int(item_summary_row[0] or 0),
        'product_count': int(item_summary_row[1] or 0),
    }

    product_rows = [
        {
            'medicine_name': row[0],
            'batch_no': row[1],
            'unit_type': row[2],
            'invoice_count': int(row[3] or 0),
            'quantity': int(row[4] or 0),
            'avg_price': float(row[5] or 0),
            'gross_amount': float(row[6] or 0),
            'discount_amount': float(row[7] or 0),
            'net_amount': float(row[8] or 0),
        }
        for row in product_rows_raw
    ]

    daily_rows = [
        {
            'sale_day': row[0],
            'invoice_count': int(row[1] or 0),
            'net_sales': float(row[2] or 0),
            'received_amount': float(row[3] or 0),
            'due_amount': float(row[4] or 0),
        }
        for row in daily_rows_raw
    ]

    date_product_rows = [
        {
            'sale_day': row[0],
            'medicine_name': row[1],
            'batch_no': row[2],
            'unit_type': row[3],
            'invoice_count': int(row[4] or 0),
            'quantity': int(row[5] or 0),
            'gross_amount': float(row[6] or 0),
            'discount_amount': float(row[7] or 0),
            'net_amount': float(row[8] or 0),
        }
        for row in date_product_rows_raw
    ]

    return render_template(
        "medicine_monthly_report.html",
        profile_name=profile_name,
        selected_month=selected_month,
        report_month_label=report_month_label,
        generated_at=current_timestamp_text(),
        report_summary=report_summary,
        product_rows=product_rows,
        daily_rows=daily_rows,
        date_product_rows=date_product_rows,
        admin=isadmin(),
    )


def delete_medicine_sale_records(sale_ids):
    """Delete medicine sale invoices, returns, and matching stock rows as one operation."""
    cleaned_sale_ids = [int(sale_id) for sale_id in sale_ids if sale_id]
    if not cleaned_sale_ids:
        return 0

    placeholders = ','.join('?' for _ in cleaned_sale_ids)
    sale_rows = db.execute(
        f'SELECT id, invoice_no FROM medicine_sales WHERE id IN ({placeholders})',
        cleaned_sale_ids
    ).fetchall()
    if not sale_rows:
        return 0

    return_rows = db.execute(
        f'SELECT id, return_no FROM medicine_returns WHERE sale_id IN ({placeholders})',
        cleaned_sale_ids
    ).fetchall()
    if return_rows:
        return_ids = [row[0] for row in return_rows]
        return_placeholders = ','.join('?' for _ in return_ids)
        return_notes = [f'Returned on {row[1]}' for row in return_rows]
        note_clauses = ' OR '.join('note LIKE ?' for _ in return_notes)
        db.execute(
            f"DELETE FROM medicine_transactions WHERE transaction_type = 'in' AND ({note_clauses})",
            [f'{note}%' for note in return_notes]
        )
        db.execute(
            f'DELETE FROM medicine_return_items WHERE return_id IN ({return_placeholders})',
            return_ids
        )
        db.execute(
            f'DELETE FROM medicine_returns WHERE id IN ({return_placeholders})',
            return_ids
        )

    invoice_notes = [f'Sold on invoice {row[1]}' for row in sale_rows]
    note_placeholders = ','.join('?' for _ in invoice_notes)
    db.execute(
        f"DELETE FROM medicine_transactions WHERE transaction_type = 'out' AND note IN ({note_placeholders})",
        invoice_notes
    )
    db.execute(
        f'DELETE FROM medicine_sale_items WHERE sale_id IN ({placeholders})',
        cleaned_sale_ids
    )
    db.execute(
        f'DELETE FROM medicine_sales WHERE id IN ({placeholders})',
        cleaned_sale_ids
    )
    return len(sale_rows)


def delete_medicine_monthly_day_sales():
    """Delete all medicine sale invoices for one report date."""
    if not isadmin():
        return redirect(url_for('medicine_monthly_report'))

    sale_day = request.form.get('sale_day', '').strip()
    selected_month = request.form.get('month', '').strip() or current_calendar_month_text()
    try:
        datetime.strptime(sale_day, '%Y-%m-%d')
    except ValueError:
        return redirect(url_for('medicine_monthly_report', month=selected_month))

    sale_rows = db.execute(
        'SELECT id FROM medicine_sales WHERE date(sale_date) = ?',
        (sale_day,)
    ).fetchall()

    try:
        delete_medicine_sale_records([row[0] for row in sale_rows])
        db.commit()
    except sqlite3.Error:
        db.rollback()

    return redirect(url_for('medicine_monthly_report', month=selected_month))


def delete_medicine_monthly_product_sales():
    """Delete all invoices in the selected month that contain a product batch/unit."""
    if not isadmin():
        return redirect(url_for('medicine_monthly_report'))

    selected_month = request.form.get('month', '').strip() or current_calendar_month_text()
    medicine_name = request.form.get('medicine_name', '').strip()
    batch_no = request.form.get('batch_no', '').strip() or 'General'
    unit_type = request.form.get('unit_type', '').strip().lower()
    try:
        month_start = datetime.strptime(selected_month, '%Y-%m')
    except ValueError:
        month_start = current_app_datetime().replace(day=1)
        selected_month = month_start.strftime('%Y-%m')

    if not medicine_name or unit_type not in ('strip', 'box'):
        return redirect(url_for('medicine_monthly_report', month=selected_month))

    next_month = (month_start.replace(day=28) + timedelta(days=4)).replace(day=1)
    sale_rows = db.execute(
        '''
        SELECT DISTINCT ms.id
        FROM medicine_sales ms
        JOIN medicine_sale_items msi ON msi.sale_id = ms.id
        WHERE date(ms.sale_date) >= ?
          AND date(ms.sale_date) < ?
          AND msi.medicine_name = ?
          AND COALESCE(NULLIF(msi.batch_no, ''), 'General') = ?
          AND msi.unit_type = ?
        ''',
        (
            month_start.strftime('%Y-%m-%d'),
            next_month.strftime('%Y-%m-%d'),
            medicine_name,
            batch_no,
            unit_type,
        )
    ).fetchall()

    try:
        delete_medicine_sale_records([row[0] for row in sale_rows])
        db.commit()
    except sqlite3.Error:
        db.rollback()

    return redirect(url_for('medicine_monthly_report', month=selected_month))


def delete_medicine_sale(sale_id):
    """Allow admins to delete a medicine sale and its matching stock-out records."""
    if not isadmin():
        return redirect(url_for('medicine_sales_list'))

    selected_date = request.form.get('selected_date', '').strip()
    sale_row = db.execute(
        'SELECT invoice_no, sale_date FROM medicine_sales WHERE id = ?',
        (sale_id,)
    ).fetchone()
    if not sale_row:
        return redirect(url_for('medicine_sales_list', date=selected_date or current_calendar_date_text()))

    sale_date = selected_date or sale_row[1] or current_calendar_date_text()

    try:
        delete_medicine_sale_records([sale_id])
        db.commit()
    except sqlite3.Error:
        db.rollback()

    return redirect(url_for('medicine_sales_list', date=sale_date))


def edit_medicine_transaction(transaction_id):
    """Update a stock entry when stock permission is granted."""
    if not (isadmin() or isuser()):
        return redirect(url_for('login'))
    from .models import MedicinePurchase
    if MedicinePurchase.objects.filter(stock_entry_id=transaction_id).exists():
        return redirect(url_for('medicine_payments' if can_access_page('medicine_payments') else 'medicine_stock_dashboard',
                                message='Edit supplier purchases from Payments to keep the ledger consistent.'))

    next_movement_type = request.form.get('next_movement_type', '').strip()
    quantity = request.form.get('quantity', '').strip()
    price = request.form.get('price', '').strip()

    try:
        quantity_value = int(quantity)
        price_value = float(price)
        if not 0 < quantity_value <= 2147483647 or not math.isfinite(price_value) or price_value <= 0:
            raise ValueError

        db.execute(
            '''
            UPDATE medicine_transactions
            SET quantity = ?, price = ?
            WHERE id = ?
            ''',
            (quantity_value, price_value, transaction_id)
        )
        db.commit()
    except (ValueError, TypeError):
        pass

    if next_movement_type in ('stock-in', 'return-in', 'sold-issued'):
        return redirect(url_for('medicine_stock_movements', movement_type=next_movement_type))
    return redirect(url_for('medicine_stock_dashboard'))


def delete_medicine_transaction(transaction_id):
    """Delete one stock movement when stock permission is granted."""
    if not (isadmin() or isuser()):
        return redirect(url_for('login'))
    from .models import MedicinePurchase
    if MedicinePurchase.objects.filter(stock_entry_id=transaction_id).exists():
        return redirect(url_for('medicine_stock_dashboard', message='Supplier purchases are retained in the payment ledger and cannot be deleted here.'))

    next_movement_type = request.form.get('next_movement_type', '').strip()
    db.execute('DELETE FROM medicine_transactions WHERE id = ?', (transaction_id,))
    db.commit()
    if next_movement_type in ('stock-in', 'return-in', 'sold-issued'):
        return redirect(url_for('medicine_stock_movements', movement_type=next_movement_type))
    return redirect(url_for('medicine_stock_dashboard'))


def delete_medicine_balance():
    """Delete a medicine batch balance when stock permission is granted."""
    if not (isadmin() or isuser()):
        return redirect(url_for('login'))

    medicine_name = request.form.get('medicine_name', '').strip()
    batch_no = request.form.get('batch_no', '').strip() or 'General'
    unit_type = request.form.get('unit_type', '').strip().lower()
    from .models import MedicinePurchase
    if MedicinePurchase.objects.filter(stock_entry__medicine_name=medicine_name,
            stock_entry__batch_no=batch_no, stock_entry__unit_type=unit_type).exists():
        return redirect(url_for('medicine_stock_dashboard', message='This batch has supplier purchases and cannot be deleted from the stock ledger.'))
    if medicine_name and unit_type in ('strip', 'box'):
        db.execute(
            '''
            DELETE FROM medicine_transactions
            WHERE medicine_name = ?
              AND COALESCE(NULLIF(batch_no, ''), 'General') = ?
              AND unit_type = ?
            ''',
            (medicine_name, batch_no, unit_type)
        )
        db.commit()

    return redirect(url_for('medicine_stock_dashboard'))

def patient():
    return redirect(url_for('patients_registration'))


def care_appointment_for_registration(appointment_id):
    """The Care booking selected on the registration form, or None."""
    appointment_id = str(appointment_id or '').strip()
    if not appointment_id.isdigit():
        return None
    from care.models import Appointment
    return Appointment.objects.select_related('schedule').filter(pk=int(appointment_id)).first()

def add_patient():
    """Page/API to add new patient information - accessible to any logged-in account."""
    if isadmin() or isuser():
        redirect_endpoint = request.args.get('next')
        if redirect_endpoint != 'patients_registration':
            redirect_endpoint = 'patients_registration'

        def patient_redirect(**kwargs):
            return redirect(url_for(redirect_endpoint, **kwargs))

        if request.method == 'POST':
            name = request.form.get('name')
            age = request.form.get('age')
            age_unit = (request.form.get('age_unit') or 'Y').upper()
            gender = request.form.get('gender')
            phone = request.form.get('phone')
            email = request.form.get('email')
            dob = request.form.get('dob') or ''
            blood_group = request.form.get('blood_group')
            address = request.form.get('address')
            emergency_contact_name = request.form.get('emergency_contact_name') or ''
            emergency_contact_phone = request.form.get('emergency_contact_phone') or ''
            medical_history = request.form.get('medical_history')
            serial_no = request.form.get('serial_no', '').strip()
            patient_status = request.form.get('patient_status')
            doctor_name = request.form.get('doctor_name')
            doctor_designation = request.form.get('doctor_designation')
            referer_name = request.form.get('referer_name')
            doctor_fee = request.form.get('doctor_fee')
            doctor_paid_amount = request.form.get('doctor_paid_amount')
            doctor_payment_method = request.form.get('doctor_payment_method', 'Cash').strip()
            if doctor_payment_method not in ('Cash', 'Bkash', 'Nagad', 'Card', 'Bank'):
                if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
                    return {"success": False, "error": "Please select a valid payment type."}, 400
                return patient_redirect(error="Please select a valid payment type.")
            existing_patient_id = request.form.get('existing_patient_id', '').strip()
            save_action = request.form.get('save_action')
            save_action = 'save_print' if save_action == 'save_print' else 'register'
            print_format = request.form.get('print_format', 'a5').strip().lower()
            if print_format not in ('a5', 'thermal'):
                print_format = 'a5'
            is_ajax = request.headers.get('X-Requested-With') == 'XMLHttpRequest'

            if not name or not age or not gender or not phone or not blood_group or not address or not patient_status or not doctor_name:
                if is_ajax:
                    return {"success": False, "error": "Please fill in all required fields."}, 400
                return patient_redirect(error="Please fill in all required fields.")
            if not age.isdigit() or int(age) < 0:
                if is_ajax:
                    return {"success": False, "error": "Please enter a valid age."}, 400
                return patient_redirect(error="Please enter a valid age.")
            if age_unit not in ('Y', 'M', 'D'):
                age_unit = 'Y'
            if not phone.isdigit() or len(phone) < 7:
                if is_ajax:
                    return {"success": False, "error": "Please enter a valid phone number."}, 400
                return patient_redirect(error="Please enter a valid phone number.")
            doctor_fee_value = 0.0
            doctor_paid_value = 0.0
            doctor_due_value = 0.0
            if save_action == 'save_print':
                configured_doctor = db.execute('''
                    SELECT COALESCE(consultation_fee, 0)
                    FROM doctors
                    WHERE TRIM(name) = TRIM(?) COLLATE NOCASE
                      AND COALESCE(is_active, 1) = 1
                    ORDER BY id ASC
                    LIMIT 1
                ''', (doctor_name,)).fetchone()
                try:
                    doctor_fee_value = float(configured_doctor[0] if configured_doctor else doctor_fee)
                    doctor_paid_value = float(doctor_paid_amount or 0)
                    if (
                        not math.isfinite(doctor_fee_value)
                        or not math.isfinite(doctor_paid_value)
                        or doctor_fee_value <= 0
                        or doctor_paid_value < 0
                        or doctor_paid_value > doctor_fee_value
                    ):
                        raise ValueError
                except (TypeError, ValueError):
                    if is_ajax:
                        return {"success": False, "error": "Set a valid fee on the Doctors page and enter a valid paid amount."}, 400
                    return patient_redirect(error="Set a valid fee on the Doctors page and enter a valid paid amount.")
                doctor_due_value = max(doctor_fee_value - doctor_paid_value, 0)

            source_patient_id = None
            if existing_patient_id:
                if not existing_patient_id.isdigit():
                    if is_ajax:
                        return {"success": False, "error": "Selected old patient is invalid."}, 400
                    return patient_redirect(error="Selected old patient is invalid.")
                existing_patient = db.execute(
                    '''
                    SELECT id
                    FROM patients
                    WHERE id = ?
                      AND source_patient_id IS NULL
                    ''',
                    (existing_patient_id,)
                ).fetchone()
                if not existing_patient:
                    if is_ajax:
                        return {"success": False, "error": "Old patient was not found in All Patients List."}, 404
                    return patient_redirect(error="Old patient was not found in All Patients List.")
                source_patient_id = existing_patient[0]
                patient_status = patient_status or 'OLD'

            # Share Care's booking lock so a simultaneous online booking sees
            # this registered visit before reserving the remaining capacity.
            from care.models import WriteLock
            WriteLock.objects.select_for_update().get(pk=1)
            from care.patient_serials import next_desk_ticket
            if save_action == 'register' and source_patient_id:
                # The selected person already has a master record. Registering
                # again must not duplicate them or turn a profile save into a visit.
                message = 'Patient is already in All Patients. Use Save & Print to create a daily visit.'
                if is_ajax:
                    return {'success': True, 'patient_id': source_patient_id, 'ticket_no': None,
                            'next_daily_ticket_no': next_desk_ticket(current_calendar_date_text()),
                            'print_url': None, 'registration_view': 'all', 'message': message}, 200
                return patient_redirect(success=message)
            appointment = care_appointment_for_registration(request.form.get('appointment_id', '')) if save_action == 'save_print' else None
            if appointment is not None:
                # The Care booking's number is recorded as Serial No.
                serial_no = str(appointment.serial)
            daily_ticket_no = next_desk_ticket(current_calendar_date_text()) if save_action == 'save_print' else None
            if save_action == 'register':
                serial_no = ''
            # Internal visit IDs and permanent UHIDs use separate counters.
            next_patient_id = next_patient_record_id()
            from .patient_identity import allocate_uhid_number, invalidate_identity_map
            uhid_number = allocate_uhid_number() if source_patient_id is None else None

            cursor = db.execute('''INSERT INTO patients (
                                      id, daily_patient_id, serial_no, name, age, age_unit, gender, phone, email,
                                      dob, blood_group, address, emergency_contact_name, emergency_contact_phone,
                                      medical_history, patient_status, doctor_name, doctor_designation,
                                      referer_name, doctor_fee, doctor_paid_amount, doctor_due_amount, doctor_payment_method,
                                      source_patient_id, served_by, uhid_number, created_at
                                  )
                                  VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, datetime('now', '+6 hours'))''',
                                (
                                    next_patient_id, daily_ticket_no, serial_no, name, age, age_unit, gender, phone, email,
                                    dob, blood_group, address, emergency_contact_name, emergency_contact_phone,
                                    medical_history, patient_status, doctor_name, doctor_designation,
                                    referer_name, doctor_fee_value, doctor_paid_value, doctor_due_value, doctor_payment_method,
                                    source_patient_id, get_current_actor()[2], uhid_number
                                ))
            db.commit()
            patient_id = cursor.lastrowid
            invalidate_identity_map()
            sync_patient_id_sequence()
            if save_action == 'register':
                add_system_log(f"Patient profile registered: {name} ({phone})", patient_id)
            elif source_patient_id:
                add_system_log(f"Old patient daily bill created: {name} ({phone}), ticket no {daily_ticket_no}", patient_id)
            else:
                add_system_log(f"Patient created: {name} ({phone}), ticket no {daily_ticket_no}", patient_id)

            print_url = url_for('ticket_print', patient_id=patient_id, print_format=print_format) if save_action == 'save_print' else None
            if is_ajax:
                return {
                    "success": True, "patient_id": patient_id,
                    "ticket_no": daily_ticket_no,
                    "next_daily_ticket_no": next_desk_ticket(current_calendar_date_text()),
                    "print_url": print_url,
                    "registration_view": 'list' if save_action == 'save_print' else 'all',
                }, 200

            if save_action == 'save_print':
                return redirect(print_url)

            return patient_redirect(success="Patient registered in All Patients successfully.")
        return patient_redirect()
    else:
        return redirect(url_for('login'))

def delete_patient(patient_id):
    """Delete a patient - only admin can delete."""
    return_view = request.form.get('return_view', 'list').strip().lower()
    selected_date = request.form.get('selected_date', '').strip()
    redirect_args = {'view': 'all'} if return_view == 'all' else {'view': 'list'}
    if selected_date and return_view != 'all':
        redirect_args['date'] = selected_date

    if not isadmin():
        return redirect(url_for('patients_registration', **redirect_args, error="Only admin can delete patients."))

    patient = db.execute('SELECT id, name, phone FROM patients WHERE id = ?', (patient_id,)).fetchone()
    if not patient:
        return redirect(url_for('patients_registration', **redirect_args, error="Patient not found."))

    try:
        db.execute('DELETE FROM patients WHERE id = ?', (patient_id,))
        db.commit()
        add_system_log(f"Patient deleted: {patient[1]} ({patient[2]})", patient_id)
        return redirect(url_for('patients_registration', **redirect_args, success="Patient deleted successfully."))
    except sqlite3.IntegrityError:
        return redirect(url_for('patients_registration', **redirect_args, error="Cannot delete patient because they have associated records."))


@transaction.atomic
def visit_return():
    """Return a doctor visit ticket. Admins and permitted users can use this page."""
    if not (isadmin() or isuser()):
        return redirect(url_for('login'))

    query = request.args.get('q', '').strip()
    selected_patient_id = request.args.get('patient_id', '').strip()
    message = request.args.get('message', '').strip()
    success = request.args.get('success', '').strip()

    if request.method == 'POST':
        patient_id = request.form.get('patient_id', '').strip()
        reason = request.form.get('reason', '').strip()
        try:
            patient_id_value = int(patient_id)
            refund_amount = float(request.form.get('refund_amount') or 0)
            if not math.isfinite(refund_amount) or refund_amount < 0:
                raise ValueError
        except (TypeError, ValueError):
            return redirect(url_for('visit_return', message='Please select a valid visit and refund amount.'))

        from .models import Patient
        Patient.objects.select_for_update().filter(pk=patient_id_value).first()

        patient_row = db.execute(
            '''
            SELECT id, COALESCE(source_patient_id, id) AS patient_uhid, daily_patient_id,
                   name, phone, doctor_name, doctor_fee
            FROM patients
            WHERE id = ?
            ''',
            (patient_id_value,)
        ).fetchone()
        if not patient_row:
            return redirect(url_for('visit_return', message='Visit ticket not found.'))

        existing_return = db.execute(
            'SELECT return_no FROM patient_visit_returns WHERE patient_id = ?',
            (patient_id_value,)
        ).fetchone()
        if existing_return:
            return redirect(url_for(
                'visit_return',
                patient_id=patient_id_value,
                message=f'This visit is already returned on {existing_return[0]}.'
            ))

        paid = db.execute('SELECT doctor_paid_amount FROM patients WHERE id = ?', (patient_id_value,)).fetchone()[0]
        if refund_amount > float(paid or 0):
            return redirect(url_for('visit_return', message='Refund cannot exceed the amount paid.'))

        return_date = current_calendar_date_text()
        created_at = current_timestamp_text()
        return_no = next_daily_return_no('patient_visit_returns', 'VR')

        try:
            db.execute(
                '''
                INSERT INTO patient_visit_returns (
                    return_no, patient_id, patient_uhid, ticket_no, patient_name, phone,
                    doctor_name, doctor_fee, refund_amount, reason, return_date,
                    created_by, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ''',
                (
                    return_no,
                    patient_row[0],
                    patient_row[1],
                    patient_row[2],
                    patient_row[3],
                    patient_row[4],
                    patient_row[5] or '',
                    float(patient_row[6] or 0),
                    refund_amount,
                    reason,
                    return_date,
                    str(session.get('user_id')),
                    created_at,
                )
            )
            db.execute(
                "UPDATE patients SET patient_status = 'Returned' WHERE id = ?",
                (patient_id_value,)
            )
            db.commit()
            add_system_log(f"Visit return {return_no} saved for {patient_row[3]} ticket {patient_row[2]}", patient_id_value)
            return redirect(url_for('visit_return', patient_id=patient_id_value, success=f'{return_no} saved successfully.'))
        except sqlite3.IntegrityError:
            transaction.set_rollback(True)
            return redirect(url_for('visit_return', patient_id=patient_id_value, message='This visit return is already saved.'))
        except sqlite3.Error:
            transaction.set_rollback(True)
            return redirect(url_for('visit_return', patient_id=patient_id_value, message='Could not save this visit return. Please try again.'))

    selected_visit = None
    if selected_patient_id.isdigit():
        selected_visit = db.execute(
            '''
            SELECT
                p.id,
                COALESCE(p.source_patient_id, p.id) AS patient_uhid,
                p.daily_patient_id,
                p.name,
                p.age,
                COALESCE(NULLIF(p.age_unit, ''), 'Y') AS age_unit,
                p.gender,
                p.phone,
                p.address,
                p.doctor_name,
                p.doctor_designation,
                p.referer_name,
                p.doctor_fee,
                p.patient_status,
                p.created_at,
                pvr.return_no,
                pvr.refund_amount,
                pvr.reason,
                pvr.created_at
            FROM patients p
            LEFT JOIN patient_visit_returns pvr ON pvr.patient_id = p.id
            WHERE p.id = ?
            ''',
            (int(selected_patient_id),)
        ).fetchone()
        if not selected_visit:
            message = message or 'Visit ticket not found.'
    elif query:
        selected_visit = db.execute(
            '''
            SELECT
                p.id,
                COALESCE(p.source_patient_id, p.id) AS patient_uhid,
                p.daily_patient_id,
                p.name,
                p.age,
                COALESCE(NULLIF(p.age_unit, ''), 'Y') AS age_unit,
                p.gender,
                p.phone,
                p.address,
                p.doctor_name,
                p.doctor_designation,
                p.referer_name,
                p.doctor_fee,
                p.patient_status,
                p.created_at,
                pvr.return_no,
                pvr.refund_amount,
                pvr.reason,
                pvr.created_at
            FROM patients p
            LEFT JOIN patient_visit_returns pvr ON pvr.patient_id = p.id
            WHERE CAST(p.id AS TEXT) = ?
               OR CAST(COALESCE(p.daily_patient_id, '') AS TEXT) = ?
               OR p.phone = ?
               OR p.name LIKE ?
            ORDER BY datetime(p.created_at) DESC, p.id DESC
            LIMIT 1
            ''',
            (query, query, query, f'%{query}%')
        ).fetchone()
        if not selected_visit:
            message = message or 'No visit ticket found.'

    recent_returns = db.execute(
        '''
        SELECT return_no, patient_uhid, ticket_no, patient_name, refund_amount, return_date, created_at
        FROM patient_visit_returns
        ORDER BY datetime(created_at) DESC, id DESC
        LIMIT 12
        '''
    ).fetchall()

    return render_template(
        'visit_return.html',
        query=query,
        selected_visit=selected_visit,
        recent_returns=recent_returns,
        message=message,
        success=success,
        admin=isadmin(),
    )

def get_admission_print_record(admission_id):
    """Return admission details used by the admission form and concern paper."""
    row = db.execute('''
        SELECT
            a.id,
            a.patient_id,
            a.doctor_id,
            COALESCE(p.source_patient_id, p.id),
            p.name,
            p.age,
            COALESCE(NULLIF(p.age_unit, ''), 'Y'),
            p.gender,
            p.phone,
            p.address,
            a.admission_date,
            a.ward,
            a.room_number,
            a.bed_number,
            a.guardian_name,
            a.guardian_relation,
            a.reason,
            a.notes,
            a.status,
            COALESCE(d.name, 'Not assigned'),
            a.admission_fee,
            a.created_at,
            COALESCE(NULLIF(p.referer_name, ''), 'Self'),
            COALESCE(
                NULLIF(a.admitted_by, ''),
                adm.username,
                usr.username,
                CASE WHEN a.created_by IS NULL THEN 'Admin' ELSE CAST(a.created_by AS TEXT) END,
                'Staff'
            )
        FROM admissions a
        JOIN patients p ON a.patient_id = p.id
        LEFT JOIN doctors d ON a.doctor_id = d.id
        LEFT JOIN admins adm ON a.created_by = adm.id
        LEFT JOIN users usr ON a.created_by = usr.id
        WHERE a.id = ?
    ''', (admission_id,)).fetchone()

    if not row:
        return None

    return {
        'id': row[0],
        'patient_id': row[1],
        'doctor_id': row[2],
        'registration_no': row[3],
        'patient_name': row[4],
        'age': row[5],
        'age_unit': row[6],
        'gender': row[7],
        'phone': row[8],
        'address': row[9],
        'admission_date': row[10],
        'ward': row[11],
        'room_number': row[12],
        'bed_number': row[13],
        'guardian_name': row[14],
        'guardian_relation': row[15],
        'reason': row[16],
        'notes': row[17],
        'status': row[18],
        'doctor_name': row[19],
        'admission_fee': row[20],
        'created_at': row[21],
        'referer_name': row[22],
        'admitted_by': row[23],
    }


def format_concern_paper_date(value):
    """Format an ISO date as 11 July 2026 for the concern paper."""
    return format_invoice_date(value)


def admissions():
    """Admit patients and display admission records."""
    if not isadmin() and not isuser():
        return redirect(url_for('login'))

    if request.method == 'POST':
        patient_id = request.form.get('patient_id')
        doctor_id = request.form.get('doctor_id') or None
        admission_date = current_admission_date_text()
        room_number = (request.form.get('room_number') or '').strip()
        bed_number = (request.form.get('bed_number') or '').strip()
        admission_fee_text = (request.form.get('admission_fee') or '').strip()
        guardian_name = (request.form.get('guardian_name') or '').strip()
        guardian_relation = (request.form.get('guardian_relation') or '').strip()
        reason = (request.form.get('reason') or '').strip()
        notes = request.form.get('notes')
        ward = 'Cabin' if room_number.lower().startswith('cabin') else 'Room'

        if not patient_id or not patient_id.isdigit():
            return redirect(url_for('admissions', message="Please select a valid patient."))

        patient = db.execute('SELECT id, name FROM patients WHERE id = ?', (patient_id,)).fetchone()
        if not patient:
            return redirect(url_for('admissions', message="Patient not found."))

        if not admission_date or not room_number or not admission_fee_text or not guardian_name or not guardian_relation or not reason:
            return redirect(url_for('admissions', message="Please fill in all required admission fields."))

        try:
            admission_fee = float(admission_fee_text)
        except ValueError:
            return redirect(url_for('admissions', message="Please enter a valid admission fee."))

        if not math.isfinite(admission_fee) or admission_fee < 0:
            return redirect(url_for('admissions', message="Admission fee must be a valid non-negative amount."))

        # Beds come from the Bed Board; the row lock makes two simultaneous admissions to
        # the same bed wait for each other, so the occupied check below sees the first one.
        from .bed_board import lock_bed_for_admission, record_admission
        selected_bed, bed_error = lock_bed_for_admission(room_number)
        if bed_error:
            return redirect(url_for('admissions', message=bed_error))

        occupied_bed = db.execute('''
            SELECT a.patient_id, p.name
            FROM admissions a
            JOIN patients p ON a.patient_id = p.id
            WHERE a.status = 'Admitted'
              AND a.room_number = ?
            LIMIT 1
        ''', (room_number,)).fetchone()
        if occupied_bed:
            return redirect(url_for(
                'admissions',
                message=f"Bed {room_number} is already assigned to {occupied_bed[1]}."
            ))

        if doctor_id and not doctor_id.isdigit():
            doctor_id = None

        if doctor_id:
            doctor = db.execute('SELECT id FROM doctors WHERE id = ? AND COALESCE(is_active, 1) = 1', (doctor_id,)).fetchone()
            if not doctor:
                doctor_id = None

        _, _, admitted_by = get_current_actor()

        admission_cursor = db.execute('''
            INSERT INTO admissions (
                patient_id, doctor_id, admission_date, ward, room_number,
                bed_number, admission_fee, guardian_name, guardian_relation, reason, notes,
                status, created_by, admitted_by, created_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'Admitted', ?, ?, datetime('now', '+6 hours'))
        ''', (
            patient_id, doctor_id, admission_date, ward, room_number,
            bed_number, admission_fee, guardian_name, guardian_relation, reason, notes,
            session.get('user_id'), admitted_by
        ))
        admission_id = admission_cursor.lastrowid
        record_admission(selected_bed, admission_id, patient[1])
        db.commit()
        session['last_admission_id'] = admission_id
        add_log(patient_id, "Patient admitted")
        return redirect(url_for('admission_form_print', admission_id=admission_id, auto_print=1))

    selected_date = request.args.get('date', '').strip() or current_admission_date_text()
    active_admission = None
    active_admission_id = request.args.get('admission_id', '').strip() or str(session.get('last_admission_id') or '')
    if active_admission_id.isdigit():
        active_admission = get_admission_print_record(active_admission_id)
        if not active_admission and session.get('last_admission_id') == int(active_admission_id):
            session.pop('last_admission_id', None)

    patient_list = db.execute('''
        SELECT id, name, age, age_unit, gender, phone, address, COALESCE(source_patient_id, id) AS patient_uhid
        FROM patients
        ORDER BY id DESC
    ''').fetchall()
    doctor_list = db.execute('''
        SELECT id, name, specialization
        FROM doctors
        WHERE COALESCE(is_active, 1) = 1
        ORDER BY name ASC
    ''').fetchall()
    occupied_bed_rows = db.execute('''
        SELECT room_number, patient_id
        FROM admissions
        WHERE status = 'Admitted'
          AND room_number IS NOT NULL
          AND room_number != ''
    ''').fetchall()
    occupied_beds = {row[0]: row[1] for row in occupied_bed_rows}
    from .bed_board import admission_bed_options
    bed_options, unavailable_beds, reserved_beds = admission_bed_options()
    admission_list = db.execute('''
        SELECT
            a.id,
            p.id,
            p.name,
            p.phone,
            p.age,
            p.age_unit,
            p.gender,
            a.admission_date,
            a.ward,
            a.room_number,
            a.bed_number,
            a.guardian_name,
            a.guardian_relation,
            COALESCE(d.name, 'Not assigned'),
            a.reason,
            a.status,
            a.created_at,
            a.admission_fee,
            COALESCE(NULLIF(a.admitted_by, ''), 'Admin') AS served_by
        FROM admissions a
        JOIN patients p ON a.patient_id = p.id
        LEFT JOIN doctors d ON a.doctor_id = d.id
        WHERE date(a.admission_date) = ?
        ORDER BY a.id DESC
    ''', (selected_date,)).fetchall()

    return render_template(
        "admission.html",
        patients=patient_list,
        doctors=doctor_list,
        admissions=admission_list,
        active_admission=active_admission,
        bed_options=bed_options,
        occupied_beds=occupied_beds,
        unavailable_beds=unavailable_beds,
        reserved_beds=reserved_beds,
        preselect_bed=request.args.get('bed', '').strip(),
        available_bed_count=sum(bed not in occupied_beds and bed not in unavailable_beds for bed in bed_options),
        admin=isadmin(),
        selected_date=selected_date,
        default_admission_date=current_admission_date_text(),
        message=request.args.get('message'),
        success=request.args.get('success')
    )


def admission_details(admission_id):
    """Return the complete admission record for the Admission Records modal."""
    if not isadmin() and not isuser():
        return jsonify({'success': False, 'error': 'Please sign in again.'}), 401

    record = get_admission_print_record(admission_id)
    if not record:
        return jsonify({'success': False, 'error': 'Admission record was not found.'}), 404

    admission_time = '-'
    if record['created_at']:
        try:
            admission_time = datetime.strptime(record['created_at'], '%Y-%m-%d %H:%M:%S').strftime('%I:%M:%S %p')
        except ValueError:
            admission_time = record['created_at']

    return jsonify({
        'success': True,
        'admission': {
            'id': record['id'],
            'registration_no': record['registration_no'],
            'uhid_display': format_uhid(record['registration_no']),
            'patient_name': record['patient_name'],
            'age': record['age'],
            'age_unit': record['age_unit'],
            'gender': record['gender'],
            'phone': record['phone'] or '-',
            'address': record['address'] or '-',
            'admission_date': format_date_display(record['admission_date']),
            'admission_time': admission_time,
            'ward': record['ward'] or '-',
            'bed_number': record['room_number'] or record['bed_number'] or '-',
            'guardian_name': record['guardian_name'] or '-',
            'guardian_relation': record['guardian_relation'] or '-',
            'doctor_name': record['doctor_name'] or 'Not assigned',
            'reason': record['reason'] or '-',
            'notes': record['notes'] or '-',
            'status': record['status'] or 'Admitted',
            'admission_fee': float(record['admission_fee'] or 0),
            'referer_name': record['referer_name'] or 'Self',
            'served_by': record['admitted_by'] or 'Admin',
            'print_url': url_for('concern_paper', admission_id=record['id']),
        }
    })


def _get_active_inpatient(admission_id):
    """Return one active admission with the patient's complete clinical profile."""
    row = db.execute('''
        SELECT
            a.id, a.patient_id, COALESCE(p.source_patient_id, p.id), p.name,
            p.age, COALESCE(NULLIF(p.age_unit, ''), 'Y'), p.gender, p.phone,
            p.email, p.dob, p.blood_group, p.address, p.medical_history,
            p.emergency_contact_name, p.emergency_contact_phone,
            a.admission_date, a.ward, a.room_number, a.bed_number,
            a.guardian_name, a.guardian_relation, a.reason, a.notes,
            a.doctor_id, COALESCE(d.name, 'Not assigned'),
            COALESCE(d.designation, d.specialization, ''), a.status, a.created_at
        FROM admissions a
        JOIN patients p ON p.id = a.patient_id
        LEFT JOIN doctors d ON d.id = a.doctor_id
        WHERE a.id = ? AND a.status = 'Admitted'
    ''', (admission_id,)).fetchone()
    if not row:
        return None
    keys = (
        'id', 'patient_id', 'uhid', 'name', 'age', 'age_unit', 'gender', 'phone',
        'email', 'dob', 'blood_group', 'address', 'medical_history',
        'emergency_contact_name', 'emergency_contact_phone', 'admission_date',
        'ward', 'room_number', 'bed_number', 'guardian_name', 'guardian_relation',
        'reason', 'notes', 'doctor_id', 'doctor_name', 'doctor_designation',
        'status', 'created_at'
    )
    return dict(zip(keys, row))


def inpatient_dashboard(admission_id=None):
    """Clinical dashboard for currently admitted patients."""
    if not isadmin() and not isuser():
        return redirect(url_for('login'))

    admission_rows = db.execute('''
        SELECT
            a.id, p.name, COALESCE(p.source_patient_id, p.id), p.age,
            COALESCE(NULLIF(p.age_unit, ''), 'Y'), p.gender, p.phone,
            a.room_number, a.bed_number, a.admission_date,
            COALESCE(d.name, 'Not assigned'), a.reason,
            (SELECT COUNT(*) FROM inpatient_rounds r WHERE r.admission_id = a.id),
            (SELECT COUNT(*) FROM inpatient_medications m WHERE m.admission_id = a.id AND m.status = 'Active'),
            (SELECT COUNT(*) FROM inpatient_test_orders t WHERE t.admission_id = a.id AND t.status IN ('Ordered', 'Pending')),
            (SELECT MAX(r.round_date) FROM inpatient_rounds r WHERE r.admission_id = a.id)
        FROM admissions a
        JOIN patients p ON p.id = a.patient_id
        LEFT JOIN doctors d ON d.id = a.doctor_id
        WHERE a.status = 'Admitted'
        ORDER BY a.admission_date ASC, a.id ASC
    ''').fetchall()
    admission_keys = (
        'id', 'name', 'uhid', 'age', 'age_unit', 'gender', 'phone', 'room_number',
        'bed_number', 'admission_date', 'doctor_name', 'reason', 'round_count',
        'medicine_count', 'pending_test_count', 'last_round_date'
    )
    admitted_patients = [dict(zip(admission_keys, row)) for row in admission_rows]

    if admission_id is None and admitted_patients:
        admission_id = admitted_patients[0]['id']
    patient = _get_active_inpatient(admission_id) if admission_id else None
    if admission_id and not patient:
        return redirect(url_for('inpatient_dashboard', message='The selected patient is not currently admitted.'))

    rounds = []
    medications = []
    test_orders = []
    if patient:
        round_rows = db.execute('''
            SELECT r.id, r.round_date, r.round_time, r.blood_pressure, r.temperature,
                   r.pulse, r.respiratory_rate, r.spo2, r.clinical_observation,
                   r.assessment, r.care_plan, COALESCE(d.name, r.doctor_name, 'Clinical staff'),
                   r.created_at
            FROM inpatient_rounds r
            LEFT JOIN doctors d ON d.id = r.doctor_id
            WHERE r.admission_id = ?
            ORDER BY r.round_date DESC, r.created_at DESC, r.id DESC
        ''', (patient['id'],)).fetchall()
        round_keys = ('id', 'round_date', 'round_time', 'blood_pressure', 'temperature', 'pulse', 'respiratory_rate', 'spo2', 'clinical_observation', 'assessment', 'care_plan', 'doctor_name', 'created_at')
        rounds = [dict(zip(round_keys, row)) for row in round_rows]

        medication_rows = db.execute('''
            SELECT id, medicine_name, dose, route, frequency, duration, start_date,
                   instructions, status, prescribed_by, created_at
            FROM inpatient_medications
            WHERE admission_id = ?
            ORDER BY CASE WHEN status = 'Active' THEN 0 ELSE 1 END, id DESC
        ''', (patient['id'],)).fetchall()
        medication_keys = ('id', 'medicine_name', 'dose', 'route', 'frequency', 'duration', 'start_date', 'instructions', 'status', 'prescribed_by', 'created_at')
        medications = [dict(zip(medication_keys, row)) for row in medication_rows]

        test_rows = db.execute('''
            SELECT t.id, t.test_name, t.priority, t.clinical_note, t.status,
                   t.ordered_by, t.ordered_at, COALESCE(s.test_category, 'Investigation')
            FROM inpatient_test_orders t
            LEFT JOIN services s ON s.id = t.service_id
            WHERE t.admission_id = ?
            ORDER BY CASE WHEN t.priority = 'Urgent' THEN 0 ELSE 1 END, t.id DESC
        ''', (patient['id'],)).fetchall()
        test_keys = ('id', 'test_name', 'priority', 'clinical_note', 'status', 'ordered_by', 'ordered_at', 'category')
        test_orders = [dict(zip(test_keys, row)) for row in test_rows]

    doctors = db.execute('''
        SELECT id, name, COALESCE(designation, specialization, '')
        FROM doctors WHERE COALESCE(is_active, 1) = 1 ORDER BY name
    ''').fetchall()
    tests = db.execute('''
        SELECT id, name, COALESCE(test_category, 'Laboratory Investigation')
        FROM services
        WHERE type = 'test' AND COALESCE(is_active, 1) = 1
        ORDER BY test_category, name
    ''').fetchall()
    _, _, profile_name = get_current_actor()
    pending_tests = sum(item['pending_test_count'] for item in admitted_patients)
    active_wards = len({item['room_number'] or item['bed_number'] for item in admitted_patients})
    today = current_calendar_date_text()
    rounds_today = sum(1 for item in admitted_patients if str(item['last_round_date'] or '')[:10] == today)
    stay_day = None
    if patient:
        try:
            admitted_on = datetime.strptime(str(patient['admission_date'])[:10], '%Y-%m-%d').date()
            stay_day = max(1, (datetime.strptime(today, '%Y-%m-%d').date() - admitted_on).days + 1)
        except (TypeError, ValueError):
            stay_day = None

    return render_template(
        'inpatient_dashboard.html',
        admitted_patients=admitted_patients,
        patient=patient,
        rounds=rounds,
        medications=medications,
        test_orders=test_orders,
        doctors=doctors,
        tests=tests,
        profile_name=profile_name,
        total_admitted=len(admitted_patients),
        active_wards=active_wards,
        pending_tests=pending_tests,
        rounds_today=rounds_today,
        stay_day=stay_day,
        today=today,
        medicine_catalog=_inpatient_medicine_names(),
        message=request.args.get('message'),
        success=request.args.get('success'),
    )


def _inpatient_medicine_names():
    """Active names from the prescription medicine catalog, offered as suggestions for inpatient orders."""
    try:
        from .models import PrescriptionMedicine
        return list(PrescriptionMedicine.objects.filter(is_active=True).values_list('name', flat=True)[:2000])
    except Exception:
        return []


def inpatient_patient_workspace(admission_id):
    return inpatient_dashboard(admission_id)


def add_inpatient_round(admission_id):
    if not isadmin() and not isuser():
        return redirect(url_for('login'))
    patient = _get_active_inpatient(admission_id)
    if not patient:
        return redirect(url_for('inpatient_dashboard', message='Patient is no longer admitted.'))

    observation = request.form.get('clinical_observation', '').strip()
    doctor_id = request.form.get('doctor_id', '').strip()
    round_date = request.form.get('round_date', '').strip() or current_calendar_date_text()
    round_time = request.form.get('round_time', '').strip() or datetime.now().strftime('%H:%M')
    if not observation:
        return redirect(url_for('inpatient_patient_workspace', admission_id=admission_id, message='Clinical observation is required for a doctor round.'))
    doctor_row = None
    if doctor_id.isdigit():
        doctor_row = db.execute('SELECT id, name FROM doctors WHERE id = ? AND COALESCE(is_active, 1) = 1', (doctor_id,)).fetchone()
    actor_id, _, actor_name = get_current_actor()
    db.execute('''
        INSERT INTO inpatient_rounds (
            admission_id, doctor_id, round_date, round_time, blood_pressure,
            temperature, pulse, respiratory_rate, spo2, clinical_observation,
            assessment, care_plan, doctor_name, created_by, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, datetime('now', '+6 hours'))
    ''', (
        admission_id, doctor_row[0] if doctor_row else patient['doctor_id'], round_date, round_time,
        request.form.get('blood_pressure', '').strip(), request.form.get('temperature', '').strip(),
        request.form.get('pulse', '').strip(), request.form.get('respiratory_rate', '').strip(),
        request.form.get('spo2', '').strip(), observation,
        request.form.get('assessment', '').strip(), request.form.get('care_plan', '').strip(),
        doctor_row[1] if doctor_row else actor_name, str(actor_id)
    ))
    db.commit()
    add_log(patient['patient_id'], 'Inpatient doctor round recorded')
    return redirect(url_for('inpatient_patient_workspace', admission_id=admission_id, success='Doctor round recorded successfully.'))


def add_inpatient_medication(admission_id):
    if not isadmin() and not isuser():
        return redirect(url_for('login'))
    patient = _get_active_inpatient(admission_id)
    if not patient:
        return redirect(url_for('inpatient_dashboard', message='Patient is no longer admitted.'))
    medicine_name = request.form.get('medicine_name', '').strip()
    dose = request.form.get('dose', '').strip()
    frequency = request.form.get('frequency', '').strip()
    route = request.form.get('route', '').strip() or 'Oral'
    if not medicine_name or not dose or not frequency:
        return redirect(url_for('inpatient_patient_workspace', admission_id=admission_id, message='Medicine name, dose and frequency are required.'))
    _, _, actor_name = get_current_actor()
    db.execute('''
        INSERT INTO inpatient_medications (
            admission_id, medicine_name, dose, route, frequency, duration,
            start_date, instructions, status, prescribed_by, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'Active', ?, datetime('now', '+6 hours'))
    ''', (
        admission_id, medicine_name, dose, route, frequency,
        request.form.get('duration', '').strip(),
        request.form.get('start_date', '').strip() or current_calendar_date_text(),
        request.form.get('instructions', '').strip(), actor_name
    ))
    db.commit()
    add_log(patient['patient_id'], f'Inpatient medicine added: {medicine_name}')
    return redirect(url_for('inpatient_patient_workspace', admission_id=admission_id, success='Medicine order added successfully.'))


def add_inpatient_test(admission_id):
    if not isadmin() and not isuser():
        return redirect(url_for('login'))
    patient = _get_active_inpatient(admission_id)
    if not patient:
        return redirect(url_for('inpatient_dashboard', message='Patient is no longer admitted.'))
    service_id = request.form.get('service_id', '').strip()
    priority = request.form.get('priority', 'Routine').strip()
    service = None
    if service_id.isdigit():
        service = db.execute("SELECT id, name FROM services WHERE id = ? AND type = 'test' AND COALESCE(is_active, 1) = 1", (service_id,)).fetchone()
    if not service:
        return redirect(url_for('inpatient_patient_workspace', admission_id=admission_id, message='Please select a valid investigation.'))
    if priority not in ('Routine', 'Urgent'):
        priority = 'Routine'
    _, _, actor_name = get_current_actor()
    db.execute('''
        INSERT INTO inpatient_test_orders (
            admission_id, service_id, test_name, priority, clinical_note,
            status, ordered_by, ordered_at
        ) VALUES (?, ?, ?, ?, ?, 'Ordered', ?, datetime('now', '+6 hours'))
    ''', (admission_id, service[0], service[1], priority, request.form.get('clinical_note', '').strip(), actor_name))
    db.commit()
    add_log(patient['patient_id'], f'Inpatient investigation ordered: {service[1]}')
    return redirect(url_for('inpatient_patient_workspace', admission_id=admission_id, success='Investigation ordered successfully.'))


def admission_form_print(admission_id):
    """Render the A4 admission form and optionally open the print dialog."""
    if not isadmin() and not isuser():
        return redirect(url_for('login'))

    record = get_admission_print_record(admission_id)
    if not record:
        return redirect(url_for('admissions', message="Admission record not found."))

    admission_time = ''
    if record['created_at']:
        try:
            admission_time = datetime.strptime(record['created_at'], '%Y-%m-%d %H:%M:%S').strftime('%I:%M:%S %p')
        except ValueError:
            admission_time = record['created_at']

    return render_template(
        'admission_form_print.html',
        record=record,
        admission_time=admission_time,
        auto_print=request.args.get('auto_print') == '1'
    )

def search_old_admitted_patient():
    """Find discharged patients who can be admitted again."""
    if not isadmin() and not isuser():
        return jsonify({'success': False, 'patients': []}), 401

    keyword = request.args.get('keyword', '').strip()
    if len(keyword) < 2:
        return jsonify({'success': True, 'patients': []})

    search_keyword = normalize_uhid_search(keyword)

    search_term = f'%{search_keyword}%'
    rows = db.execute('''
        SELECT
            a.id,
            p.id,
            COALESCE(p.source_patient_id, p.id) AS patient_uhid,
            p.name,
            p.phone,
            p.age,
            COALESCE(NULLIF(p.age_unit, ''), 'Y') AS age_unit,
            p.gender,
            a.room_number,
            a.guardian_name,
            a.guardian_relation,
            COALESCE(a.doctor_id, ''),
            COALESCE(d.name, 'Not assigned') AS doctor_name,
            a.reason,
            a.notes,
            a.admission_date,
            a.discharged_at
        FROM admissions a
        JOIN patients p ON a.patient_id = p.id
        LEFT JOIN doctors d ON a.doctor_id = d.id
        WHERE a.status = 'Discharged'
          AND a.id = (
              SELECT MAX(a2.id)
              FROM admissions a2
              WHERE a2.patient_id = a.patient_id
                AND a2.status = 'Discharged'
          )
          AND NOT EXISTS (
              SELECT 1
              FROM admissions active
              WHERE active.patient_id = a.patient_id
                AND active.status = 'Admitted'
          )
          AND (
              CAST(a.id AS TEXT) LIKE ?
              OR CAST(p.id AS TEXT) LIKE ?
              OR CAST(COALESCE((SELECT master.uhid_number FROM patients master WHERE master.id = COALESCE(p.source_patient_id, p.id)), COALESCE(p.source_patient_id, p.id)) AS TEXT) LIKE ?
              OR p.name LIKE ?
              OR p.phone LIKE ?
              OR a.room_number LIKE ?
          )
        ORDER BY
            CASE WHEN p.phone = ? THEN 0 ELSE 1 END,
            datetime(COALESCE(a.discharged_at, a.created_at)) DESC,
            a.id DESC
        LIMIT 12
    ''', (
        search_term, search_term, search_term, search_term, search_term, search_term, search_keyword
    )).fetchall()

    patients = [
        {
            'admission_id': row[0],
            'patient_id': row[1],
            'patient_uhid': row[2], 'uhid_display': format_uhid(row[2]),
            'name': row[3],
            'phone': row[4] or '',
            'age': row[5],
            'age_unit': row[6],
            'gender': row[7] or '',
            'room_number': row[8] or '',
            'guardian_name': row[9] or '',
            'guardian_relation': row[10] or '',
            'doctor_id': row[11] or '',
            'doctor_name': row[12] or 'Not assigned',
            'reason': row[13] or '',
            'notes': row[14] or '',
            'admission_date': format_date_display(row[15]),
            'discharged_at': format_date_display(row[16]),
        }
        for row in rows
    ]
    return jsonify({'success': True, 'patients': patients})

def concern_paper(admission_id):
    """Print the consent/concern paper for an admitted patient."""
    if not isadmin() and not isuser():
        return redirect(url_for('login'))

    record = get_admission_print_record(admission_id)
    if not record:
        return redirect(url_for('admissions', message="Admission record not found."))

    return render_template(
        'concern_paper.html',
        record=record,
        print_date=format_concern_paper_date(record['admission_date'])
    )


def accounts_dashboard():
    if not isadmin() and not isuser():
        return redirect(url_for('login'))
    if can_access_page('due_collection'):
        return redirect(url_for('due_collection_hub', **({'_workspace': 'content'} if request.args.get('_workspace') == 'content' else {})))
    return render_template('accounts_dashboard.html')


def collection_history():
    """Read-only, detailed hospital payment history."""
    if not isadmin() and not isuser():
        return redirect(url_for('login'))
    from .collection_history_workspace import collection_history_workspace
    return collection_history_workspace()


def due_collection_hub():
    """Central desk for doctor, pathology and discharge due collection."""
    if not isadmin() and not isuser():
        return redirect(url_for('login'))

    from .transaction_workspace import money

    test_due = db.execute(
        '''SELECT COUNT(*), COALESCE(SUM(due_amount), 0) FROM test_bills
           WHERE due_amount > 0 AND NOT EXISTS
           (SELECT 1 FROM test_bill_returns r WHERE r.test_bill_id = test_bills.id)'''
    ).fetchone()
    discharge_due = db.execute(
        'SELECT COUNT(*), COALESCE(SUM(due_amount), 0) FROM discharge_bills WHERE due_amount > 0'
    ).fetchone()
    doctor_due = db.execute(
        'SELECT COUNT(*), COALESCE(SUM(doctor_due_amount), 0) FROM patients WHERE doctor_due_amount > 0 AND NOT EXISTS (SELECT 1 FROM patient_visit_returns r WHERE r.patient_id = patients.id)'
    ).fetchone()
    test_due_total = money(test_due[1])
    discharge_due_total = money(discharge_due[1])
    doctor_due_total = money(doctor_due[1])
    return render_template(
        'due_collection_hub.html',
        test_due_count=int(test_due[0] or 0),
        test_due_total=test_due_total,
        discharge_due_count=int(discharge_due[0] or 0),
        discharge_due_total=discharge_due_total,
        doctor_due_count=int(doctor_due[0] or 0),
        doctor_due_total=doctor_due_total,
        total_outstanding=test_due_total + discharge_due_total + doctor_due_total,
    )


def doctor_fee_due_collection():
    """Show outstanding registration consultation fees for collection."""
    if not isadmin() and not isuser():
        return redirect(url_for('login'))

    keyword = request.args.get('keyword', '').strip()
    sort = request.args.get('sort', 'newest')
    sort_options = {
        'newest': 'datetime(p.created_at) DESC, p.id DESC',
        'oldest': 'datetime(p.created_at) ASC, p.id ASC',
        'highest': 'p.doctor_due_amount DESC, datetime(p.created_at) DESC',
        'patient': 'p.name COLLATE NOCASE ASC, datetime(p.created_at) DESC',
    }
    order_clause = sort_options.get(sort, sort_options['newest'])
    where_clauses = ['p.doctor_due_amount > 0', 'NOT EXISTS (SELECT 1 FROM patient_visit_returns r WHERE r.patient_id = p.id)']
    params = []
    normalized_keyword = normalize_uhid_search(keyword)
    if keyword.upper().startswith('AJH') and normalized_keyword.isdigit():
        where_clauses.append('COALESCE((SELECT master.uhid_number FROM patients master WHERE master.id = COALESCE(p.source_patient_id, p.id)), COALESCE(p.source_patient_id, p.id)) = ?')
        params.append(int(normalized_keyword))
    elif keyword:
        like_keyword = f'%{keyword}%'
        where_clauses.append('''
            (p.name LIKE ? OR p.phone LIKE ? OR p.doctor_name LIKE ?
             OR CAST(p.daily_patient_id AS TEXT) LIKE ?)
        ''')
        params.extend([like_keyword] * 4)

    rows = db.execute(
        f'''
        SELECT p.id, p.daily_patient_id, p.name, p.phone,
               COALESCE(p.source_patient_id, p.id), p.doctor_name,
               p.doctor_fee, p.doctor_paid_amount, p.doctor_due_amount,
               p.created_at, p.age, COALESCE(NULLIF(p.age_unit, ''), 'Y'), p.gender
        FROM patients p
        WHERE {' AND '.join(where_clauses)}
        ORDER BY {order_clause}
        LIMIT 150
        ''',
        params
    ).fetchall()
    due_tickets = [
        {
            'id': row[0], 'ticket_no': row[1], 'patient_name': row[2],
            'phone': row[3] or '', 'patient_uhid': row[4],
            'doctor_name': row[5] or 'Not assigned', 'doctor_fee': float(row[6] or 0),
            'paid_amount': float(row[7] or 0), 'due_amount': float(row[8] or 0),
            'created_at': row[9], 'age': row[10], 'age_unit': row[11],
            'gender': row[12] or '-',
        }
        for row in rows
    ]
    summary_row = db.execute('''
        SELECT COUNT(*), COALESCE(SUM(doctor_due_amount), 0),
               COALESCE(SUM(CASE WHEN doctor_paid_amount > 0 THEN 1 ELSE 0 END), 0),
               MIN(created_at)
        FROM patients
        WHERE doctor_due_amount > 0 AND NOT EXISTS (SELECT 1 FROM patient_visit_returns r WHERE r.patient_id = patients.id)
    ''').fetchone()
    today_due = db.execute('''
        SELECT COALESCE(SUM(doctor_due_amount), 0)
        FROM patients
        WHERE doctor_due_amount > 0 AND NOT EXISTS (SELECT 1 FROM patient_visit_returns r WHERE r.patient_id = patients.id) AND date(created_at) = ?
    ''', (current_calendar_date_text(),)).fetchone()[0]
    summary = {
        'pending_count': int(summary_row[0] or 0),
        'total_due': float(summary_row[1] or 0),
        'partial_count': int(summary_row[2] or 0),
        'oldest_due_date': summary_row[3],
        'today_due': float(today_due or 0),
    }
    return render_template(
        'doctor_fee_due_collection.html', due_tickets=due_tickets, summary=summary,
        keyword=keyword, sort=sort, message=request.args.get('message')
    )


def collect_doctor_fee_due(patient_id):
    from .transaction_workspace import collect_due
    return collect_due('doctor', patient_id)


def discharge_bill():
    """Create a professional discharge bill from active admission records."""
    if not isadmin() and not isuser():
        return redirect(url_for('login'))

    selected_admission_id = request.args.get('admission_id', '').strip()
    active_admissions = db.execute('''
        SELECT
            a.id,
            p.name,
            p.phone,
            p.age,
            COALESCE(NULLIF(p.age_unit, ''), 'Y'),
            p.gender,
            p.address,
            a.admission_date,
            a.room_number,
            a.guardian_name,
            a.guardian_relation,
            COALESCE(d.name, 'Not assigned'),
            a.reason,
            a.status,
            COALESCE(p.source_patient_id, p.id)
        FROM admissions a
        JOIN patients p ON a.patient_id = p.id
        LEFT JOIN doctors d ON a.doctor_id = d.id
        WHERE a.status = 'Admitted'
        ORDER BY a.id DESC
    ''').fetchall()

    selected_admission = None
    if selected_admission_id.isdigit():
        selected_admission = db.execute('''
            SELECT
                a.id,
                p.id,
                COALESCE(p.source_patient_id, p.id),
                p.name,
                p.phone,
                p.age,
                COALESCE(NULLIF(p.age_unit, ''), 'Y'),
                p.gender,
                p.address,
                a.admission_date,
                a.room_number,
                a.guardian_name,
                a.guardian_relation,
                COALESCE(d.name, 'Not assigned'),
                a.reason,
                a.notes,
                a.created_at
            FROM admissions a
            JOIN patients p ON a.patient_id = p.id
            LEFT JOIN doctors d ON a.doctor_id = d.id
            WHERE a.id = ?
              AND a.status = 'Admitted'
        ''', (selected_admission_id,)).fetchone()

    if not selected_admission and active_admissions:
        first_admission_id = active_admissions[0][0]
        return redirect(url_for('discharge_bill', admission_id=first_admission_id))

    return render_template(
        'discharge_bill.html',
        admissions=active_admissions,
        selected_admission=selected_admission,
        today_date=current_calendar_date_text(),
        printed_by=get_current_actor()[2],
        message=request.args.get('message')
    )

@transaction.atomic
def discharge_bill_print(admission_id):
    """A5 printable discharge bill matching the pathology test bill style."""
    if not isadmin() and not isuser():
        return redirect(url_for('login'))

    from .models import Admission, DischargeBill
    Admission.objects.select_for_update().filter(pk=admission_id).first()
    saved = DischargeBill.objects.filter(admission_id=admission_id).first()
    if saved:
        return redirect(url_for('saved_discharge_bill_print', bill_id=saved.pk))

    admission = db.execute('''
        SELECT
            a.id,
            p.id,
            COALESCE(p.source_patient_id, p.id),
            p.name,
            p.phone,
            p.age,
            COALESCE(NULLIF(p.age_unit, ''), 'Y'),
            p.gender,
            p.address,
            a.admission_date,
            a.room_number,
            a.guardian_name,
            a.guardian_relation,
            COALESCE(d.name, 'Not assigned'),
            a.reason,
            a.notes,
            a.created_at
        FROM admissions a
        JOIN patients p ON a.patient_id = p.id
        LEFT JOIN doctors d ON a.doctor_id = d.id
        WHERE a.id = ?
    ''', (admission_id,)).fetchone()
    if not admission:
        return redirect(url_for('discharge_bill', message='Admission record not found.'))

    def query_float(name):
        try:
            value = float(request.args.get(name, 0) or 0)
            return max(0, value) if math.isfinite(value) else 0
        except (TypeError, ValueError):
            return 0

    discharge_date = request.args.get('discharge_date', '').strip() or current_calendar_date_text()
    try:
        stay_days = max(1, int(float(request.args.get('stay_days', 1) or 1)))
    except (TypeError, ValueError, OverflowError):
        stay_days = 1

    bed_rate = query_float('bed_charge')
    items = [
        {'name': 'Bed Charge', 'qty': stay_days, 'rate': bed_rate, 'amount': bed_rate * stay_days},
        {'name': 'Doctor Fee', 'qty': 1, 'rate': query_float('doctor_fee'), 'amount': query_float('doctor_fee')},
        {'name': 'Medicine Charge', 'qty': 1, 'rate': query_float('medicine_charge'), 'amount': query_float('medicine_charge')},
        {'name': 'Pathology Charge', 'qty': 1, 'rate': query_float('pathology_charge'), 'amount': query_float('pathology_charge')},
        {'name': 'Service Charge', 'qty': 1, 'rate': query_float('service_charge'), 'amount': query_float('service_charge')},
        {'name': 'Other Charge', 'qty': 1, 'rate': query_float('other_charge'), 'amount': query_float('other_charge')},
    ]

    total_amount = sum(item['amount'] for item in items)
    if total_amount <= 0:
        return redirect(url_for(
            'discharge_bill',
            admission_id=admission_id,
            message='Please enter at least one bill charge before printing the discharge bill.'
        ))

    discount = min(query_float('discount'), total_amount)
    gross_amount = max(0, total_amount - discount)
    paid_amount = min(query_float('paid'), gross_amount)
    due_amount = max(0, gross_amount - paid_amount)
    change_amount = max(0, query_float('paid') - gross_amount)
    printed_by = get_current_actor()[2]
    remarks = request.args.get('remarks', '').strip()
    bill_no = f'DB-{admission[0]}'

    existing_bill = db.execute(
        'SELECT id FROM discharge_bills WHERE admission_id = ?',
        (admission[0],)
    ).fetchone()
    bill_values = (
        admission[0], admission[1], admission[2], bill_no, admission[9], discharge_date,
        stay_days, bed_rate, items[1]['amount'], items[2]['amount'], items[3]['amount'],
        items[4]['amount'], items[5]['amount'], total_amount, discount, gross_amount,
        paid_amount, due_amount, change_amount, remarks, printed_by
    )
    if existing_bill:
        db.execute('''
            UPDATE discharge_bills
            SET
                patient_id = ?,
                patient_uhid = ?,
                bill_no = ?,
                admission_date = ?,
                discharge_date = ?,
                stay_days = ?,
                bed_charge = ?,
                doctor_fee = ?,
                medicine_charge = ?,
                pathology_charge = ?,
                service_charge = ?,
                other_charge = ?,
                total_amount = ?,
                discount = ?,
                gross_amount = ?,
                paid_amount = ?,
                due_amount = ?,
                change_amount = ?,
                remarks = ?,
                prepared_by = ?,
                updated_at = datetime('now', '+6 hours')
            WHERE admission_id = ?
        ''', bill_values[1:] + (admission[0],))
    else:
        db.execute('''
            INSERT INTO discharge_bills (
                admission_id, patient_id, patient_uhid, bill_no, admission_date,
                discharge_date, stay_days, bed_charge, doctor_fee, medicine_charge,
                pathology_charge, service_charge, other_charge, total_amount, discount,
                gross_amount, paid_amount, due_amount, change_amount, remarks, prepared_by,
                payment_method, created_at, updated_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?,
                    datetime('now', '+6 hours'), datetime('now', '+6 hours'))
        ''', bill_values + ('Cash',))

    discharge_cursor = db.execute('''
        UPDATE admissions
        SET status = 'Discharged',
            discharged_at = COALESCE(NULLIF(discharged_at, ''), datetime('now', '+6 hours'))
        WHERE id = ?
          AND status != 'Discharged'
    ''', (admission[0],))
    db.commit()
    if discharge_cursor.rowcount:
        add_log(admission[1], "Patient discharged after discharge bill print")

    return render_template(
        'discharge_bill_print.html',
        admission=admission,
        items=items,
        bill_no=bill_no,
        discharge_date=discharge_date,
        remarks=remarks,
        total_amount=total_amount,
        discount=discount,
        gross_amount=gross_amount,
        paid_amount=paid_amount,
        due_amount=due_amount,
        change_amount=change_amount,
        amount_in_words=amount_to_words(gross_amount),
        prepared_by=printed_by,
        printed_by=printed_by,
        payment_method='Cash'
    )


def saved_discharge_bill_print(bill_id):
    """Print a saved discharge bill without recalculating or overwriting its charges."""
    if not isadmin() and not isuser():
        return redirect(url_for('login'))

    bill = db.execute(
        '''
        SELECT id, admission_id, patient_id, patient_uhid, bill_no, admission_date,
               discharge_date, stay_days, bed_charge, doctor_fee, medicine_charge,
               pathology_charge, service_charge, other_charge, total_amount, discount,
               gross_amount, paid_amount, due_amount, change_amount, remarks, prepared_by,
               COALESCE(NULLIF(payment_method, ''), 'Cash')
        FROM discharge_bills
        WHERE id = ?
        ''',
        (bill_id,)
    ).fetchone()
    if not bill:
        return redirect(url_for('discharge_due_collection', message='Discharge bill not found.'))

    admission = db.execute(
        '''
        SELECT
            a.id, p.id, COALESCE(p.source_patient_id, p.id), p.name, p.phone,
            p.age, COALESCE(NULLIF(p.age_unit, ''), 'Y'), p.gender, p.address,
            a.admission_date, a.room_number, a.guardian_name, a.guardian_relation,
            COALESCE(d.name, 'Not assigned'), a.reason, a.notes, a.created_at
        FROM admissions a
        JOIN patients p ON a.patient_id = p.id
        LEFT JOIN doctors d ON a.doctor_id = d.id
        WHERE a.id = ?
        ''',
        (bill[1],)
    ).fetchone()
    if not admission:
        return redirect(url_for('discharge_due_collection', message='Admission record not found.'))

    stay_days = max(int(bill[7] or 1), 1)
    items = [
        {'name': 'Bed Charge', 'qty': stay_days, 'rate': float(bill[8] or 0), 'amount': float(bill[8] or 0) * stay_days},
        {'name': 'Doctor Fee', 'qty': 1, 'rate': float(bill[9] or 0), 'amount': float(bill[9] or 0)},
        {'name': 'Medicine Charge', 'qty': 1, 'rate': float(bill[10] or 0), 'amount': float(bill[10] or 0)},
        {'name': 'Pathology Charge', 'qty': 1, 'rate': float(bill[11] or 0), 'amount': float(bill[11] or 0)},
        {'name': 'Service Charge', 'qty': 1, 'rate': float(bill[12] or 0), 'amount': float(bill[12] or 0)},
        {'name': 'Other Charge', 'qty': 1, 'rate': float(bill[13] or 0), 'amount': float(bill[13] or 0)},
    ]
    return render_template(
        'discharge_bill_print.html',
        admission=admission,
        items=items,
        bill_no=bill[4],
        discharge_date=bill[6],
        remarks=bill[20] or '',
        total_amount=float(bill[14] or 0),
        discount=float(bill[15] or 0),
        gross_amount=float(bill[16] or 0),
        paid_amount=float(bill[17] or 0),
        due_amount=float(bill[18] or 0),
        change_amount=float(bill[19] or 0),
        amount_in_words=amount_to_words(float(bill[16] or 0)),
        prepared_by=bill[21] or 'Admin',
        printed_by=get_current_actor()[2],
        payment_method=bill[22],
        return_url=(
            url_for('discharge_patients_list')
            if request.args.get('return_to') == 'list'
            else url_for('patients_info')
            if request.args.get('return_to') == 'profile'
            else url_for('discharge_due_collection')
        )
    )


def discharge_due_details(bill_id):
    """Return complete discharge due information for the settlement modal."""
    if not isadmin() and not isuser():
        return jsonify({'success': False, 'error': 'Please sign in again.'}), 401

    bill = db.execute(
        '''
        SELECT dbill.id, dbill.bill_no, dbill.total_amount, dbill.discount,
               dbill.gross_amount, dbill.paid_amount, dbill.due_amount,
               COALESCE(NULLIF(dbill.payment_method, ''), 'Cash'), dbill.remarks,
               dbill.discharge_date, dbill.stay_days, dbill.bed_charge,
               dbill.doctor_fee, dbill.medicine_charge, dbill.pathology_charge,
               dbill.service_charge, dbill.other_charge, a.id, a.admission_date,
               a.room_number, a.guardian_name, a.guardian_relation, a.reason,
               COALESCE(d.name, 'Not assigned'), p.name, p.phone, p.age,
               COALESCE(NULLIF(p.age_unit, ''), 'Y'), p.gender,
               COALESCE(p.source_patient_id, p.id)
        FROM discharge_bills dbill
        JOIN admissions a ON a.id = dbill.admission_id
        JOIN patients p ON p.id = dbill.patient_id
        LEFT JOIN doctors d ON d.id = a.doctor_id
        WHERE dbill.id = ?
        ''',
        (bill_id,)
    ).fetchone()
    if not bill:
        return jsonify({'success': False, 'error': 'Discharge bill was not found.'}), 404
    if float(bill[6] or 0) <= 0:
        return jsonify({'success': False, 'error': 'This discharge bill has no pending due.'}), 409

    stay_days = max(int(bill[10] or 1), 1)
    bed_rate = float(bill[11] or 0)
    items = [
        {'name': 'Bed Charge', 'qty': stay_days, 'rate': bed_rate, 'amount': bed_rate * stay_days},
        {'name': 'Doctor Fee', 'qty': 1, 'rate': float(bill[12] or 0), 'amount': float(bill[12] or 0)},
        {'name': 'Medicine Charge', 'qty': 1, 'rate': float(bill[13] or 0), 'amount': float(bill[13] or 0)},
        {'name': 'Pathology Charge', 'qty': 1, 'rate': float(bill[14] or 0), 'amount': float(bill[14] or 0)},
        {'name': 'Service Charge', 'qty': 1, 'rate': float(bill[15] or 0), 'amount': float(bill[15] or 0)},
        {'name': 'Other Charge', 'qty': 1, 'rate': float(bill[16] or 0), 'amount': float(bill[16] or 0)},
    ]
    return jsonify({
        'success': True,
        'bill': {
            'id': bill[0], 'bill_no': bill[1], 'subtotal': float(bill[2] or 0),
            'discount': float(bill[3] or 0), 'total': float(bill[4] or 0),
            'received': float(bill[5] or 0), 'due': float(bill[6] or 0),
            'payment_method': bill[7], 'remarks': bill[8] or '',
            'discharge_date': format_date_display(bill[9]),
            'admission_id': bill[17], 'admission_date': format_date_display(bill[18]),
            'bed_number': bill[19] or '-', 'guardian_name': bill[20] or '-',
            'guardian_relation': bill[21] or '-', 'reason': bill[22] or '-',
            'doctor_name': bill[23], 'patient_name': bill[24], 'phone': bill[25] or '-',
            'age': bill[26], 'age_unit': bill[27], 'gender': bill[28] or '-',
            'patient_uhid': format_uhid(bill[29]),
            'collect_url': url_for('collect_discharge_due', bill_id=bill_id),
        },
        'items': items,
    })


def collect_discharge_due(bill_id):
    from .transaction_workspace import collect_due
    return collect_due('discharge', bill_id)


def discharge_due_collection():
    """Show and collect all pending discharge bill balances."""
    if not isadmin() and not isuser():
        return redirect(url_for('login'))

    keyword = request.args.get('keyword', '').strip()
    sort = request.args.get('sort', 'newest')
    sort_options = {
        'newest': 'datetime(dbill.created_at) DESC, dbill.id DESC',
        'oldest': 'datetime(dbill.created_at) ASC, dbill.id ASC',
        'highest': 'dbill.due_amount DESC, datetime(dbill.created_at) DESC',
        'patient': 'p.name COLLATE NOCASE ASC, datetime(dbill.created_at) DESC',
    }
    order_clause = sort_options.get(sort, sort_options['newest'])
    where_clauses = ['dbill.due_amount > 0']
    params = []
    normalized_keyword = normalize_uhid_search(keyword)
    if keyword.upper().startswith('AJH') and normalized_keyword.isdigit():
        where_clauses.append('COALESCE((SELECT master.uhid_number FROM patients master WHERE master.id = COALESCE(p.source_patient_id, p.id)), COALESCE(p.source_patient_id, p.id)) = ?')
        params.append(int(normalized_keyword))
    elif keyword:
        like_keyword = f'%{keyword}%'
        where_clauses.append(
            '''
            (dbill.bill_no LIKE ? OR p.name LIKE ? OR p.phone LIKE ?
             OR a.room_number LIKE ? OR CAST(a.id AS TEXT) LIKE ?)
            '''
        )
        params.extend([like_keyword] * 5)

    due_rows = db.execute(
        f'''
        SELECT dbill.id, dbill.bill_no, dbill.gross_amount, dbill.paid_amount,
               dbill.due_amount, dbill.discharge_date, dbill.created_at,
               p.name, p.phone, COALESCE(p.source_patient_id, p.id),
               a.id, a.room_number, COALESCE(NULLIF(dbill.payment_method, ''), 'Cash')
        FROM discharge_bills dbill
        JOIN patients p ON p.id = dbill.patient_id
        JOIN admissions a ON a.id = dbill.admission_id
        WHERE {' AND '.join(where_clauses)}
        ORDER BY {order_clause}
        LIMIT 120
        ''',
        params
    ).fetchall()
    due_bills = [
        {
            'id': row[0], 'bill_no': row[1], 'total_amount': float(row[2] or 0),
            'paid_amount': float(row[3] or 0), 'due_amount': float(row[4] or 0),
            'discharge_date': row[5], 'created_at': row[6], 'patient_name': row[7],
            'phone': row[8] or '', 'patient_uhid': row[9], 'admission_id': row[10],
            'bed_number': row[11] or '-', 'payment_method': row[12],
        }
        for row in due_rows
    ]
    summary_row = db.execute(
        '''
        SELECT COUNT(*), COALESCE(SUM(due_amount), 0), MIN(discharge_date)
        FROM discharge_bills
        WHERE due_amount > 0
        '''
    ).fetchone()
    today_due = db.execute(
        '''SELECT COALESCE(SUM(due_amount), 0) FROM discharge_bills
           WHERE due_amount > 0 AND date(discharge_date) = ?''',
        (current_calendar_date_text(),)
    ).fetchone()[0]
    summary = {
        'pending_count': int(summary_row[0] or 0),
        'total_due': float(summary_row[1] or 0),
        'oldest_due_date': summary_row[2],
        'today_due': float(today_due or 0),
    }
    return render_template(
        'discharge_due_collection.html', due_bills=due_bills, summary=summary,
        keyword=keyword, sort=sort, message=request.args.get('message')
    )

def discharge_patients_list():
    """Show discharged patients with admission details and saved discharge bill information."""
    if not isadmin() and not isuser():
        return redirect(url_for('login'))

    rows = db.execute('''
        SELECT
            a.id,
            p.id,
            COALESCE(p.source_patient_id, p.id) AS patient_uhid,
            p.name,
            p.phone,
            p.age,
            COALESCE(NULLIF(p.age_unit, ''), 'Y') AS age_unit,
            p.gender,
            p.address,
            a.admission_date,
            a.discharged_at,
            a.room_number,
            a.guardian_name,
            a.guardian_relation,
            COALESCE(d.name, 'Not assigned') AS doctor_name,
            a.reason,
            a.notes,
            dbill.bill_no,
            dbill.discharge_date,
            dbill.stay_days,
            dbill.bed_charge,
            dbill.doctor_fee,
            dbill.medicine_charge,
            dbill.pathology_charge,
            dbill.service_charge,
            dbill.other_charge,
            dbill.total_amount,
            dbill.discount,
            dbill.gross_amount,
            dbill.paid_amount,
            dbill.due_amount,
            dbill.change_amount,
            dbill.remarks,
            dbill.prepared_by,
            dbill.updated_at,
            dbill.id
        FROM admissions a
        JOIN patients p ON a.patient_id = p.id
        LEFT JOIN doctors d ON a.doctor_id = d.id
        LEFT JOIN discharge_bills dbill ON dbill.admission_id = a.id
        WHERE a.status = 'Discharged'
        ORDER BY datetime(COALESCE(a.discharged_at, a.created_at)) DESC, a.id DESC
    ''').fetchall()

    records = []
    for row in rows:
        print_url = None
        if row[17] and row[35]:
            print_url = url_for('saved_discharge_bill_print', bill_id=row[35], return_to='list')

        records.append({
            'admission_id': row[0],
            'patient_id': row[1],
            'patient_uhid': row[2], 'uhid_display': format_uhid(row[2]),
            'name': row[3],
            'phone': row[4],
            'age': row[5],
            'age_unit': row[6],
            'gender': row[7],
            'address': row[8],
            'admission_date': row[9],
            'discharged_at': row[10],
            'bed_no': row[11],
            'guardian_name': row[12],
            'guardian_relation': row[13],
            'doctor_name': row[14],
            'reason': row[15],
            'notes': row[16],
            'bill_no': row[17],
            'bill_discharge_date': row[18],
            'stay_days': row[19],
            'bed_charge': row[20] or 0,
            'doctor_fee': row[21] or 0,
            'medicine_charge': row[22] or 0,
            'pathology_charge': row[23] or 0,
            'service_charge': row[24] or 0,
            'other_charge': row[25] or 0,
            'total_amount': row[26] or 0,
            'discount': row[27] or 0,
            'gross_amount': row[28] or 0,
            'paid_amount': row[29] or 0,
            'due_amount': row[30] or 0,
            'change_amount': row[31] or 0,
            'remarks': row[32],
            'prepared_by': row[33],
            'bill_updated_at': row[34],
            'print_url': print_url,
        })

    summary = {
        'patient_count': len(records),
        'bill_count': sum(1 for record in records if record['bill_no']),
        'gross_total': sum(record['gross_amount'] for record in records),
        'paid_total': sum(record['paid_amount'] for record in records),
        'due_total': sum(record['due_amount'] for record in records),
    }

    return render_template(
        'discharge_patients_list.html',
        records=records,
        summary=summary
    )

def discharge_admission(admission_id):
    """Mark an active admission as discharged."""
    if not isadmin() and not isuser():
        return redirect(url_for('login'))

    admission = db.execute(
        "SELECT patient_id, status FROM admissions WHERE id = ?",
        (admission_id,)
    ).fetchone()
    if not admission:
        return redirect(url_for('admissions', message="Admission record not found."))

    if admission[1] == 'Discharged':
        return redirect(url_for('admissions', message="Patient is already discharged."))

    db.execute('''
        UPDATE admissions
        SET status = 'Discharged', discharged_at = datetime('now', '+6 hours')
        WHERE id = ?
    ''', (admission_id,))
    db.commit()
    add_log(admission[0], "Patient discharged")
    return redirect(url_for('admissions', success="Admission marked as discharged."))

def registered_users():
    """Page to display registered users - only accessible to admin."""
    if isadmin():
        # Explicit columns: templates read staff_role as user[4].
        user_list = db.execute('SELECT id, username, password, email, staff_role FROM users ORDER BY id').fetchall()
        admin_list = db.execute('SELECT * FROM admins').fetchall()
        user_permissions = {
            user[0]: set(get_user_page_keys(user[0]))
            for user in user_list
        }
        return render_template(
            "registered_users.html",
            users=user_list,
            admins=admin_list,
            page_options=PAGE_OPTIONS,
            permission_groups=PERMISSION_GROUPS,
            user_permissions=user_permissions,
            success=request.args.get('success'),
            delete_message=request.args.get('delete_message')
        )
    else:
        return redirect(url_for('login'))


def update_user_permissions():
    """Save an employee's exact grants and report errors beside their form."""
    if not isadmin():
        return redirect(url_for('login'))

    ajax = request.headers.get('X-Requested-With') == 'XMLHttpRequest'

    def fail(message):
        if ajax:
            return jsonify({'success': False, 'error': message}), 400
        return redirect(url_for('registered_users', delete_message=message))

    user_id = request.form.get('user_id', '')
    if not user_id.isdigit():
        return fail('Invalid employee selected.')
    user_row = db.execute('SELECT username FROM users WHERE id = ?', (user_id,)).fetchone()
    if not user_row:
        return fail('Employee not found.')
    try:
        page_keys = validate_staff_page_permissions(request.form.getlist('page_permissions'), allow_empty=True)
    except ValueError as error:
        return fail(str(error))

    with transaction.atomic():
        set_user_page_permissions(user_id, page_keys)
        add_system_log(f"Employee permissions updated: {user_row[0]}")
    if ajax:
        return jsonify({'success': True, 'message': 'Page permissions saved successfully.',
                        'page_permissions': page_keys})
    return redirect(url_for('registered_users', success='Employee permissions updated successfully.'))


def update_account():
    """Update PostgreSQL-backed administrator or employee credentials."""
    if not isadmin():
        return redirect(url_for('login'))
    if request.method != 'POST':
        return redirect(url_for('registered_users'))

    account_type = request.form.get('account_type', '').strip().lower()
    account_id = request.form.get('account_id', '').strip()
    username = request.form.get('username', '').strip()
    email = request.form.get('email', '').strip() or None
    new_password = request.form.get('new_password', '')
    confirm_password = request.form.get('confirm_password', '')

    if account_type not in ('admin', 'user') or not account_id.isdigit():
        return redirect(url_for('registered_users', delete_message="Invalid account selected."))
    if not username:
        return redirect(url_for('registered_users', delete_message="Username is required."))
    if new_password and len(new_password) < 8:
        return redirect(url_for('registered_users', delete_message="New password must contain at least 8 characters."))
    if new_password != confirm_password:
        return redirect(url_for('registered_users', delete_message="New password and confirmation do not match."))

    table = 'admins' if account_type == 'admin' else 'users'
    account = db.execute(
        f'SELECT id, username, email FROM {table} WHERE id = ?',
        (account_id,),
    ).fetchone()
    if not account:
        return redirect(url_for('registered_users', delete_message="Account not found."))

    if account_type == 'admin':
        duplicate_username = db.execute(
            'SELECT 1 FROM admins WHERE username = ? AND id <> ?',
            (username, account_id),
        ).fetchone() or db.execute(
            'SELECT 1 FROM users WHERE username = ?', (username,)
        ).fetchone()
    else:
        duplicate_username = db.execute(
            'SELECT 1 FROM users WHERE username = ? AND id <> ?',
            (username, account_id),
        ).fetchone() or db.execute(
            'SELECT 1 FROM admins WHERE username = ?', (username,)
        ).fetchone()
    if duplicate_username:
        return redirect(url_for('registered_users', delete_message="That username is already in use."))

    if email:
        if account_type == 'admin':
            duplicate_email = db.execute(
                'SELECT 1 FROM admins WHERE email = ? AND id <> ?',
                (email, account_id),
            ).fetchone() or db.execute(
                'SELECT 1 FROM users WHERE email = ?', (email,)
            ).fetchone()
        else:
            duplicate_email = db.execute(
                'SELECT 1 FROM users WHERE email = ? AND id <> ?',
                (email, account_id),
            ).fetchone() or db.execute(
                'SELECT 1 FROM admins WHERE email = ?', (email,)
            ).fetchone()
        if duplicate_email:
            return redirect(url_for('registered_users', delete_message="That email address is already in use."))

    staff_role = request.form.get('staff_role', '').strip()
    if account_type == 'user' and staff_role and staff_role not in STAFF_ROLE_LABELS:
        return redirect(url_for('registered_users', delete_message='Please choose a valid staff role.'))

    try:
        if new_password:
            db.execute(
                f'UPDATE {table} SET username = ?, email = ?, password = ? WHERE id = ?',
                (username, email, generate_password_hash(new_password), account_id),
            )
        else:
            db.execute(
                f'UPDATE {table} SET username = ?, email = ? WHERE id = ?',
                (username, email, account_id),
            )
        if account_type == 'user' and staff_role:
            db.execute('UPDATE users SET staff_role = ? WHERE id = ?', (staff_role, account_id))
        db.commit()
    except sqlite3.IntegrityError:
        return redirect(url_for('registered_users', delete_message="Username or email is already in use."))

    actor = get_current_actor()
    role_label = 'Administrator' if account_type == 'admin' else 'Employee'
    add_system_log(f"{role_label} account updated: {account[1]} -> {username}", actor=actor)
    return redirect(url_for('registered_users', success=f"{role_label} information updated successfully."))


def delete_user():
    if not isadmin():
        return redirect(url_for('login'))

    if request.method == 'POST':
        actor = get_current_actor()
        if request.form.get('delete_user'):
            user_id = request.form.get('delete_user')
            user_row = db.execute('SELECT username, email FROM users WHERE id = ?', (user_id,)).fetchone()
            db.execute('DELETE FROM user_permissions WHERE user_id = ?', (user_id,))
            db.execute('DELETE FROM users WHERE id = ?', (user_id,))
            db.commit()
            if user_row:
                add_system_log(f"Employee account deleted: {user_row[0]} ({user_row[1] or 'no email'})", actor=actor)
            return redirect(url_for('registered_users', delete_message="Employee deleted successfully."))

        elif request.form.get('delete_admin'):
                admin_id = request.form.get('delete_admin')
                if not admin_id or not admin_id.isdigit():
                    return redirect(url_for('registered_users', delete_message="Invalid administrator selected."))
                if int(admin_id) == session.get('user_id'):
                    return redirect(url_for('registered_users', delete_message="You cannot delete the administrator account currently signed in."))
                admin_count = db.execute('SELECT COUNT(*) FROM admins').fetchone()[0]
                if admin_count <= 1:
                    return redirect(url_for('registered_users', delete_message="The last administrator account cannot be deleted."))
                admin_row = db.execute('SELECT username, email FROM admins WHERE id = ?', (admin_id,)).fetchone()
                db.execute('DELETE FROM admins WHERE id = ?', (admin_id,))
                db.commit()
                if admin_row:
                    add_system_log(f"Admin account deleted: {admin_row[0]} ({admin_row[1] or 'no email'})", actor=actor)
                return redirect(url_for('registered_users', delete_message="Admin deleted successfully."))
    else:
        return redirect(url_for('login'))

def doctors():
    if not isuser() and not isadmin():
        return redirect(url_for('login'))
    """Page to display doctor information."""
    admin_varifier = isadmin()
    doctor_list = db.execute('''
        SELECT id, name, phone, email, specialization, designation,
               department, license_number, availability, experience, room_number,
               COALESCE(consultation_fee, 0)
        FROM doctors
        WHERE COALESCE(is_active, 1) = 1
        ORDER BY id ASC
    ''').fetchall()
    message = request.args.get('message') or request.args.get('success')
    # Patients registered today for each doctor (matched by name, as the patient record stores it).
    today_counts = {}
    try:
        from .models import Patient
        for name in Patient.objects.filter(created_at__startswith=current_calendar_date_text()).values_list('doctor_name', flat=True):
            key = ' '.join(str(name or '').split()).casefold()
            if key:
                today_counts[key] = today_counts.get(key, 0) + 1
    except Exception:
        today_counts = {}
    doctor_today = {row[0]: today_counts.get(' '.join(str(row[1] or '').split()).casefold(), 0) for row in doctor_list}
    fees = [float(row[11] or 0) for row in doctor_list]
    departments = sorted({' '.join(str(row[6]).split()) for row in doctor_list if str(row[6] or '').strip()}, key=str.casefold)
    return render_template("doctors.html", doctors=doctor_list, admin=admin_varifier, message=message,
                           doctor_today=doctor_today, patients_today=sum(doctor_today.values()),
                           departments=departments, average_fee=(sum(fees) / len(fees)) if fees else 0)


def doctor_prescription():
    """Professional prescription writing workspace for doctors."""
    if not isuser() and not isadmin():
        return redirect(url_for('login'))

    doctor_rows = db.execute('''
        SELECT id, name, COALESCE(designation, ''), COALESCE(specialization, ''),
               COALESCE(department, ''), COALESCE(license_number, ''), COALESCE(room_number, '')
        FROM doctors
        WHERE COALESCE(is_active, 1) = 1
        ORDER BY name ASC
    ''').fetchall()
    from .models import Patient
    from .prescription_records import patient_payload, payload_for_patient_id, person_stats
    today = current_calendar_date_text()
    today_visits = list(Patient.objects.filter(created_at__startswith=today, daily_patient_id__isnull=False)
                        .order_by('daily_patient_id', 'id'))
    visit_stats = person_stats(visit.source_patient_id or visit.id for visit in today_visits)
    from .service_test_catalog import available_test_rows
    test_rows = available_test_rows()
    from .prescription_medicines import catalog_options

    doctors = [
        {
            'id': row[0],
            'name': row[1],
            'designation': row[2],
            'specialization': row[3],
            'department': row[4],
            'license_number': row[5],
            'room_number': row[6],
        }
        for row in doctor_rows
    ]
    doctor_ids = {}
    for doctor in sorted(doctors, key=lambda item: item['id'], reverse=True):  # lowest id wins on duplicate names
        doctor_ids[doctor['name'].strip().lower()] = doctor['id']
    patients = [patient_payload(visit, today, doctor_ids, visit_stats.get(visit.source_patient_id or visit.id))
                for visit in today_visits]
    initial_patient_id = patients[0]['id'] if patients else None
    if patients and patients[0].get('doctor_id'):
        current_queue_patient = db.execute('''
            SELECT current_patient_id
            FROM patient_queue_state
            WHERE doctor_id = ? AND queue_date = ?
        ''', (patients[0]['doctor_id'], current_calendar_date_text())).fetchone()
        if current_queue_patient and current_queue_patient[0] is not None:
            current_patient_id = int(current_queue_patient[0])
            if any(patient['id'] == current_patient_id for patient in patients):
                initial_patient_id = current_patient_id
    requested_patient_id = request.args.get('patient_id', '').strip()
    if requested_patient_id.isdigit():
        # A profile link may point to an old visit; load that patient instead of ignoring it.
        if not any(patient['id'] == int(requested_patient_id) for patient in patients):
            requested = payload_for_patient_id(int(requested_patient_id), today)
            if requested:
                patients.append(requested)
        if any(patient['id'] == int(requested_patient_id) for patient in patients):
            initial_patient_id = int(requested_patient_id)
    tests = [
        {
            'id': row[0],
            'name': row[1],
            'price': row[2],
        }
        for row in test_rows
    ]
    medicines = catalog_options()

    overview_row = db.execute(
        '''
        SELECT COUNT(*),
               SUM(CASE WHEN UPPER(COALESCE(patient_status, '')) = 'NEW' THEN 1 ELSE 0 END),
               SUM(CASE WHEN UPPER(COALESCE(patient_status, '')) = 'OLD' THEN 1 ELSE 0 END),
               SUM(CASE WHEN LOWER(COALESCE(gender, '')) = 'female' THEN 1 ELSE 0 END),
               SUM(CASE WHEN LOWER(COALESCE(gender, '')) = 'male' THEN 1 ELSE 0 END),
               SUM(CASE WHEN COALESCE(doctor_fee, 0) > 0 THEN 1 ELSE 0 END)
        FROM patients
        WHERE date(created_at) = ?
        ''', (current_calendar_date_text(),)
    ).fetchone()
    daily_overview = {
        'patients': int(overview_row[0] or 0),
        'new_patients': int(overview_row[1] or 0),
        'returning_patients': int(overview_row[2] or 0),
        'female_patients': int(overview_row[3] or 0),
        'male_patients': int(overview_row[4] or 0),
        'doctor_visits': int(overview_row[5] or 0),
        'doctors': len(doctors),
        'tests': len(tests),
        'medicines': len(medicines),
    }

    # The real number is allocated by the server when the prescription is saved,
    # so two doctors working at once can never receive (and overwrite) the same number.
    return render_template(
        'doctor_prescription.html',
        doctors=doctors,
        patients=patients,
        tests=tests,
        medicines=medicines,
        today=today,
        prescription_no='Assigned on save',
        daily_overview=daily_overview,
        initial_patient_id=initial_patient_id,
    )


def build_patient_queue_snapshot(doctor_id=None):
    """Return today's live ticket position for one doctor or every doctor."""
    queue_date = current_calendar_date_text()
    doctor_params = []
    doctor_filter = 'WHERE COALESCE(is_active, 1) = 1'
    if doctor_id is not None:
        doctor_filter += ' AND id = ?'
        doctor_params.append(doctor_id)

    doctor_rows = db.execute(
        f'''
        SELECT id, name, COALESCE(designation, ''), COALESCE(specialization, ''),
               COALESCE(department, ''), COALESCE(room_number, '')
        FROM doctors
        {doctor_filter}
        ORDER BY name COLLATE NOCASE
        ''',
        doctor_params
    ).fetchall()

    queues = []
    for doctor in doctor_rows:
        state = db.execute('''
            SELECT current_patient_id, current_ticket_no, updated_at
            FROM patient_queue_state
            WHERE doctor_id = ? AND queue_date = ?
        ''', (doctor[0], queue_date)).fetchone()
        current_ticket = int(state[1]) if state and state[1] is not None else None
        current_patient_id = int(state[0]) if state and state[0] is not None else None

        queue_params = [queue_date, doctor[1]]
        ticket_position_filter = ''
        if current_ticket is not None:
            ticket_position_filter = 'AND p.daily_patient_id > ?'
            queue_params.append(current_ticket)

        upcoming_patients = db.execute(
            f'''
            SELECT p.id, p.daily_patient_id
            FROM patients p
            LEFT JOIN patient_visit_returns r ON r.patient_id = p.id
            WHERE date(p.created_at) = ?
              AND TRIM(p.doctor_name) = TRIM(?) COLLATE NOCASE
              AND p.daily_patient_id IS NOT NULL
              AND r.id IS NULL
              {ticket_position_filter}
            ORDER BY p.daily_patient_id ASC, p.id ASC
            LIMIT 3
            ''',
            queue_params
        ).fetchall()
        next_patient = upcoming_patients[0] if upcoming_patients else None

        count_params = [queue_date, doctor[1]]
        waiting_filter = ''
        if current_ticket is not None:
            waiting_filter = 'AND p.daily_patient_id > ?'
            count_params.append(current_ticket)
        waiting_count = db.execute(
            f'''
            SELECT COUNT(*)
            FROM patients p
            LEFT JOIN patient_visit_returns r ON r.patient_id = p.id
            WHERE date(p.created_at) = ?
              AND TRIM(p.doctor_name) = TRIM(?) COLLATE NOCASE
              AND p.daily_patient_id IS NOT NULL
              AND r.id IS NULL
              {waiting_filter}
            ''',
            count_params
        ).fetchone()[0]
        total_today = db.execute('''
            SELECT COUNT(*)
            FROM patients p
            LEFT JOIN patient_visit_returns r ON r.patient_id = p.id
            WHERE date(p.created_at) = ?
              AND TRIM(p.doctor_name) = TRIM(?) COLLATE NOCASE
              AND p.daily_patient_id IS NOT NULL
              AND r.id IS NULL
        ''', (queue_date, doctor[1])).fetchone()[0]

        queues.append({
            'doctor_id': doctor[0],
            'doctor_name': doctor[1],
            'designation': doctor[2],
            'specialization': doctor[3],
            'department': doctor[4],
            'room_number': doctor[5],
            'current_patient_id': current_patient_id,
            'current_ticket': current_ticket,
            'next_patient_id': int(next_patient[0]) if next_patient else None,
            'next_ticket': int(next_patient[1]) if next_patient else None,
            'upcoming_tickets': [int(patient[1]) for patient in upcoming_patients],
            'waiting_count': int(waiting_count or 0),
            'total_today': int(total_today or 0),
            'updated_at': state[2] if state else None,
        })

    return {'date': queue_date, 'server_time': current_timestamp_text(), 'queues': queues}


def patients_serial():
    """Reception TV display for one selected doctor's live serial."""
    if not isuser() and not isadmin():
        return redirect(url_for('login'))
    all_queue_data = build_patient_queue_snapshot()
    available_doctor_ids = {queue['doctor_id'] for queue in all_queue_data['queues']}
    selected_doctor_id = request.args.get('doctor_id', '').strip()
    if selected_doctor_id.isdigit() and int(selected_doctor_id) in available_doctor_ids:
        selected_doctor_id = int(selected_doctor_id)
    else:
        selected_doctor_id = all_queue_data['queues'][0]['doctor_id'] if all_queue_data['queues'] else None
    selected_queues = [
        queue for queue in all_queue_data['queues']
        if queue['doctor_id'] == selected_doctor_id
    ]
    queue_data = {**all_queue_data, 'queues': selected_queues}
    return render_template(
        'patients_serial.html',
        queue_data=queue_data,
        doctors=all_queue_data['queues'],
        selected_doctor_id=selected_doctor_id,
        display_date=current_calendar_date_text(),
        media_items=get_hospital_advertisements(),
    )


ADVERTISEMENT_DIR = str(settings.ADVERTISEMENT_ROOT)
ADVERTISEMENT_IMAGE_EXTENSIONS = {'.jpg', '.jpeg', '.png', '.webp', '.gif'}
ADVERTISEMENT_VIDEO_EXTENSIONS = {'.mp4', '.webm', '.ogg'}


def get_hospital_advertisements():
    os.makedirs(ADVERTISEMENT_DIR, exist_ok=True)
    media = []
    for filename in sorted(os.listdir(ADVERTISEMENT_DIR)):
        extension = os.path.splitext(filename)[1].lower()
        if extension not in ADVERTISEMENT_IMAGE_EXTENSIONS | ADVERTISEMENT_VIDEO_EXTENSIONS:
            continue
        media.append({
            'filename': filename,
            'url': url_for('assets', filename=f'advertisements/{filename}'),
            'type': 'video' if extension in ADVERTISEMENT_VIDEO_EXTENSIONS else 'image',
        })
    return media


def hospital_advertisement():
    """Full-screen reception display for hospital pictures and videos."""
    if not isuser() and not isadmin():
        return redirect(url_for('login'))
    return render_template(
        'hospital_advertisement.html',
        media_items=get_hospital_advertisements(),
        message=request.args.get('message', '').strip(),
        success=request.args.get('success', '').strip(),
    )


def upload_hospital_advertisement():
    """Upload one reception advertisement image or browser-compatible video."""
    if not isuser() and not isadmin():
        return redirect(url_for('login'))
    upload = request.files.get('media_file')
    if not upload or not upload.filename:
        return redirect(url_for('hospital_advertisement', message='Please choose an image or video.'))
    extension = os.path.splitext(upload.filename)[1].lower()
    allowed_extensions = ADVERTISEMENT_IMAGE_EXTENSIONS | ADVERTISEMENT_VIDEO_EXTENSIONS
    if extension not in allowed_extensions:
        return redirect(url_for(
            'hospital_advertisement',
            message='Supported files: JPG, PNG, WEBP, GIF, MP4, WEBM, and OGG.'
        ))
    if request.content_length and request.content_length > 150 * 1024 * 1024:
        return redirect(url_for('hospital_advertisement', message='Advertisement file must be smaller than 150 MB.'))

    os.makedirs(ADVERTISEMENT_DIR, exist_ok=True)
    clean_name = secure_filename(os.path.splitext(upload.filename)[0]) or 'hospital-media'
    filename = f"{current_app_datetime().strftime('%Y%m%d%H%M%S%f')}-{clean_name}{extension}"
    try:
        upload.save(os.path.join(ADVERTISEMENT_DIR, filename))
        add_system_log(f'Hospital advertisement uploaded: {filename}')
        return redirect(url_for('hospital_advertisement', success='Advertisement media uploaded successfully.'))
    except OSError:
        return redirect(url_for('hospital_advertisement', message='Could not save this advertisement file.'))


def patients_serial_status():
    """Polling API used by the TV display and prescription queue console."""
    if not isuser() and not isadmin():
        return jsonify({'success': False, 'error': 'Authentication required.'}), 401
    doctor_id = request.args.get('doctor_id', '').strip()
    if doctor_id and not doctor_id.isdigit():
        return jsonify({'success': False, 'error': 'Invalid doctor.'}), 400
    snapshot = build_patient_queue_snapshot(int(doctor_id) if doctor_id else None)
    snapshot['success'] = True
    return jsonify(snapshot)


def advance_patient_serial():
    """Call the next registered ticket for a doctor."""
    if not isuser() and not isadmin():
        return jsonify({'success': False, 'error': 'Authentication required.'}), 401
    payload = request.get_json(silent=True) or request.form
    doctor_id = str(payload.get('doctor_id', '')).strip()
    after_patient_id = str(payload.get('after_patient_id', '')).strip()
    if not doctor_id.isdigit():
        return jsonify({'success': False, 'error': 'Select a doctor before calling the next patient.'}), 400

    doctor = db.execute('SELECT id, name FROM doctors WHERE id = ? AND COALESCE(is_active, 1) = 1', (doctor_id,)).fetchone()
    if not doctor:
        return jsonify({'success': False, 'error': 'Doctor was not found.'}), 404

    queue_date = current_calendar_date_text()
    completed_patient = None
    if after_patient_id:
        if not after_patient_id.isdigit():
            return jsonify({'success': False, 'error': 'Invalid completed patient.'}), 400
        completed_patient = db.execute('''
            SELECT id, daily_patient_id
            FROM patients
            WHERE id = ?
              AND date(created_at) = ?
              AND TRIM(doctor_name) = TRIM(?) COLLATE NOCASE
              AND daily_patient_id IS NOT NULL
        ''', (after_patient_id, queue_date, doctor[1])).fetchone()
        if not completed_patient:
            return jsonify({
                'success': False,
                'error': 'The selected patient is not in this doctor\'s queue today.'
            }), 400
        current_ticket = int(completed_patient[1])
    else:
        state = db.execute('''
            SELECT current_ticket_no
            FROM patient_queue_state
            WHERE doctor_id = ? AND queue_date = ?
        ''', (doctor[0], queue_date)).fetchone()
        current_ticket = int(state[0]) if state and state[0] is not None else None
    params = [queue_date, doctor[1]]
    position_filter = ''
    if current_ticket is not None:
        position_filter = 'AND p.daily_patient_id > ?'
        params.append(current_ticket)
    next_patient = db.execute(
        f'''
        SELECT p.id, p.daily_patient_id
        FROM patients p
        LEFT JOIN patient_visit_returns r ON r.patient_id = p.id
        WHERE date(p.created_at) = ?
          AND TRIM(p.doctor_name) = TRIM(?) COLLATE NOCASE
          AND p.daily_patient_id IS NOT NULL
          AND r.id IS NULL
          {position_filter}
        ORDER BY p.daily_patient_id ASC, p.id ASC
        LIMIT 1
        ''',
        params
    ).fetchone()
    if not next_patient:
        if completed_patient:
            updated_at = current_timestamp_text()
            try:
                db.execute('''
                    INSERT INTO patient_queue_state (
                        doctor_id, queue_date, current_patient_id, current_ticket_no, updated_by, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?)
                    ON CONFLICT(doctor_id, queue_date) DO UPDATE SET
                        current_patient_id = excluded.current_patient_id,
                        current_ticket_no = excluded.current_ticket_no,
                        updated_by = excluded.updated_by,
                        updated_at = excluded.updated_at
                ''', (
                    doctor[0], queue_date, completed_patient[0], completed_patient[1],
                    get_current_actor()[2], updated_at
                ))
                db.commit()
            except sqlite3.Error:
                db.rollback()
                return jsonify({'success': False, 'error': 'Could not update the patient queue.'}), 500

            snapshot = build_patient_queue_snapshot(doctor[0])
            return jsonify({
                'success': True,
                'queue_complete': True,
                'message': f'Ticket {completed_patient[1]} completed. No more patients are waiting.',
                **snapshot,
            })

        snapshot = build_patient_queue_snapshot(doctor[0])
        return jsonify({
            'success': False,
            'queue_complete': True,
            'error': 'No more waiting patients for this doctor today.',
            **snapshot,
        }), 409

    updated_at = current_timestamp_text()
    try:
        db.execute('''
            INSERT INTO patient_queue_state (
                doctor_id, queue_date, current_patient_id, current_ticket_no, updated_by, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT(doctor_id, queue_date) DO UPDATE SET
                current_patient_id = excluded.current_patient_id,
                current_ticket_no = excluded.current_ticket_no,
                updated_by = excluded.updated_by,
                updated_at = excluded.updated_at
        ''', (
            doctor[0], queue_date, next_patient[0], next_patient[1],
            get_current_actor()[2], updated_at
        ))
        db.commit()
        add_system_log(f'Patient serial called: Ticket {next_patient[1]} for Dr. {doctor[1]}')
    except sqlite3.Error:
        db.rollback()
        return jsonify({'success': False, 'error': 'Could not advance the patient queue.'}), 500

    snapshot = build_patient_queue_snapshot(doctor[0])
    return jsonify({'success': True, 'message': f'Ticket {next_patient[1]} called.', **snapshot})


def doctor_prescription_print():
    """A4 print format for doctor prescriptions."""
    if not isuser() and not isadmin():
        return redirect(url_for('login'))

    doctor = {}
    patient = {}
    doctor_id = request.args.get('doctor_id', '').strip()
    patient_id = request.args.get('patient_id', '').strip()

    if doctor_id.isdigit():
        row = db.execute('''
            SELECT id, name, COALESCE(designation, ''), COALESCE(specialization, ''),
                   COALESCE(department, ''), COALESCE(license_number, ''), COALESCE(room_number, '')
            FROM doctors
            WHERE id = ?
        ''', (doctor_id,)).fetchone()
        if row:
            doctor = {
                'id': row[0],
                'name': row[1],
                'designation': row[2],
                'specialization': row[3],
                'department': row[4],
                'license_number': row[5],
                'room_number': row[6],
            }

    if patient_id.isdigit():
        row = db.execute('''
            SELECT COALESCE(source_patient_id, id), COALESCE(daily_patient_id, ''), name, age, COALESCE(age_unit, 'Y'),
                   gender, phone, COALESCE(address, ''), COALESCE(blood_group, '')
            FROM patients
            WHERE id = ?
        ''', (patient_id,)).fetchone()
        if row:
            patient = {
                'id': row[0],
                'daily_patient_id': row[1],
                'name': row[2],
                'age': row[3],
                'age_unit': row[4],
                'gender': row[5],
                'phone': row[6],
                'address': row[7],
                'blood_group': row[8],
            }

    vitals = {
        'bp': request.args.get('bp', '').strip(),
        'pulse': request.args.get('pulse', '').strip(),
        'temperature': request.args.get('temperature', '').strip(),
        'weight': request.args.get('weight', '').strip(),
    }
    clinical = {
        'complaints': request.args.get('complaints', '').strip(),
        'present_illness': request.args.get('present_illness', '').strip(),
        'obstetric_history': request.args.get('obstetric_history', '').strip(),
        'menstrual_history': request.args.get('menstrual_history', '').strip(),
        'visit_type': request.args.get('visit_type', '').strip(),
        'findings': request.args.get('findings', '').strip(),
        'diagnosis': request.args.get('diagnosis', '').strip(),
        'investigations': request.args.get('investigations', '').strip(),
        'advice': request.args.get('advice', '').strip(),
        'followup': request.args.get('followup', '').strip(),
    }
    medicine_names = request.args.getlist('medicine_name')
    medicine_doses = request.args.getlist('medicine_dose')
    medicine_durations = request.args.getlist('medicine_duration')
    medicine_instructions = request.args.getlist('medicine_instruction')
    medicines = []
    max_medicine_count = max(
        len(medicine_names),
        len(medicine_doses),
        len(medicine_durations),
        len(medicine_instructions),
        0,
    )
    for index in range(max_medicine_count):
        medicine = {
            'name': medicine_names[index].strip() if index < len(medicine_names) else '',
            'dose': medicine_doses[index].strip() if index < len(medicine_doses) else '',
            'duration': medicine_durations[index].strip() if index < len(medicine_durations) else '',
            'instruction': medicine_instructions[index].strip() if index < len(medicine_instructions) else '',
        }
        if any(medicine.values()):
            medicines.append(medicine)

    prescription_date = request.args.get('date', '').strip() or current_calendar_date_text()
    prescription_no = request.args.get('prescription_no', '').strip() or 'Not saved'
    # Read-only preview. Prescriptions are saved by POST save_doctor_prescription, which
    # allocates a unique number; a GET (refresh, shared link) must never write or overwrite.
    from .prescription_signatures import signature_for_doctor
    from .prescription_print import prescription_barcodes
    return render_template(
        'doctor_prescription_print.html',
        **prescription_barcodes(patient, prescription_no),
        signature_image=signature_for_doctor(doctor.get('id')),
        doctor=doctor,
        patient=patient,
        vitals=vitals,
        clinical=clinical,
        medicines=medicines,
        today=current_calendar_date_text(),
        prescription_date=prescription_date,
        prescription_no=prescription_no,
    )


def save_doctor_prescription_draft():
    if not isuser() and not isadmin():
        return jsonify({'success': False, 'error': 'Authentication required.'}), 401
    payload = request.get_json(silent=True) or {}
    from .prescription_discounts import test_discount_percent
    fields = payload.get('fields') if isinstance(payload.get('fields'), dict) else {}
    try:
        test_discount_percent(fields.get('testDiscountPercent'))
    except ValueError as error:
        return jsonify({'success': False, 'error': str(error)}), 400
    patient_id = str(payload.get('patient_id', '')).strip()
    doctor_id = str(payload.get('doctor_id', '')).strip()
    if not patient_id.isdigit():
        return jsonify({'success': False, 'error': 'Select a patient before saving the draft.'}), 400
    patient = db.execute('''
        SELECT p.id,
               (SELECT d.id
                FROM doctors d
                WHERE TRIM(d.name) = TRIM(p.doctor_name) COLLATE NOCASE
                  AND COALESCE(d.is_active, 1) = 1
                ORDER BY d.id ASC
                LIMIT 1)
        FROM patients p
        WHERE p.id = ?
    ''', (patient_id,)).fetchone()
    if not patient:
        return jsonify({'success': False, 'error': 'Patient not found.'}), 404
    assigned_doctor_id = patient[1]
    saved_doctor_id = assigned_doctor_id if assigned_doctor_id is not None else (int(doctor_id) if doctor_id.isdigit() else None)
    payload['doctor_id'] = str(saved_doctor_id or '')
    payload['unsynced'] = False
    from .models import Patient
    from .prescription_records import open_patient_draft
    existing = open_patient_draft(Patient.objects.get(pk=int(patient_id)))
    try:
        previous = json.loads(existing.draft_json) if existing else {}
    except (TypeError, ValueError):
        previous = {}
    payload['started_at'] = previous.get('started_at') or (previous.get('fields') or {}).get('prescriptionDate') or current_calendar_date_text()
    draft_patient_id = existing.patient_id if existing else int(patient_id)
    try:
        db.execute(
            '''INSERT INTO doctor_prescription_drafts (patient_id, doctor_id, draft_json, updated_by, updated_at)
               VALUES (?, ?, ?, ?, ?)
               ON CONFLICT(patient_id) DO UPDATE SET doctor_id=excluded.doctor_id,
                   draft_json=excluded.draft_json, updated_by=excluded.updated_by, updated_at=excluded.updated_at''',
            (draft_patient_id, saved_doctor_id,
             json.dumps(payload, ensure_ascii=False), get_current_actor()[2], current_timestamp_text())
        )
        db.commit()
        return jsonify({'success': True})
    except sqlite3.Error:
        db.rollback()
        return jsonify({'success': False, 'error': 'Could not save draft.'}), 500


def get_doctor_prescription_draft(patient_id):
    if not isuser() and not isadmin():
        return jsonify({'success': False, 'error': 'Authentication required.'}), 401
    from .models import Patient, DoctorPrescriptionDraft
    from .prescription_records import open_patient_draft
    from django.db.models import Q
    patient = Patient.objects.filter(pk=patient_id).first()
    if request.method == 'DELETE':
        if patient:
            uhid = patient.source_patient_id or patient.id
            DoctorPrescriptionDraft.objects.filter(Q(patient_id=uhid) | Q(patient__source_patient_id=uhid)).delete()
        return jsonify({'success': True})
    existing = open_patient_draft(patient) if patient else None
    try:
        draft = json.loads(existing.draft_json) if existing else None
    except (TypeError, ValueError):
        draft = None
    from .models import DoctorPrescription
    from .prescription_records import prescription_payload
    saved = (DoctorPrescription.objects.select_related('doctor').filter(
        patient_id=patient_id, prescription_date=current_calendar_date_text()).order_by('-id').first()) if not draft else None
    return jsonify({'success': True, 'draft': draft,
                    'saved_prescription': prescription_payload(saved) if saved else None})


def saved_doctor_prescription(prescription_id):
    """Open any previously printed prescription without changing the saved record."""
    if not isuser() and not isadmin():
        return redirect(url_for('login'))

    row = db.execute(
        '''
        SELECT dp.prescription_no, dp.prescription_date, dp.vitals_json,
               dp.clinical_json, dp.medicines_json,
               COALESCE(p.source_patient_id, p.id), p.daily_patient_id, p.name,
               p.age, COALESCE(NULLIF(p.age_unit, ''), 'Y'), p.gender, p.phone,
               d.id, d.name, COALESCE(d.designation, ''),
               COALESCE(d.specialization, ''), COALESCE(d.department, ''),
               COALESCE(d.license_number, ''), COALESCE(d.room_number, ''),
               COALESCE(p.address, ''), COALESCE(p.blood_group, '')
        FROM doctor_prescriptions dp
        JOIN patients p ON p.id = dp.patient_id
        JOIN doctors d ON d.id = dp.doctor_id
        WHERE dp.id = ?
        ''',
        (prescription_id,)
    ).fetchone()
    if not row:
        return redirect(url_for('doctor_prescription_list'))

    try:
        vitals = json.loads(row[2] or '{}')
        clinical = json.loads(row[3] or '{}')
        medicines = json.loads(row[4] or '[]')
    except (TypeError, ValueError):
        vitals, clinical, medicines = {}, {}, []

    patient = {
        'id': row[5], 'daily_patient_id': row[6], 'name': row[7],
        'age': row[8], 'age_unit': row[9], 'gender': row[10], 'phone': row[11],
        'address': row[19], 'blood_group': row[20],
    }
    doctor = {
        'id': row[12], 'name': row[13], 'designation': row[14],
        'specialization': row[15], 'department': row[16],
        'license_number': row[17], 'room_number': row[18],
    }
    from .prescription_signatures import signature_for_doctor
    from .prescription_print import prescription_barcodes
    return render_template(
        'doctor_prescription_print.html',
        **prescription_barcodes(patient, row[0]),
        signature_image=signature_for_doctor(doctor.get('id')),
        doctor=doctor,
        patient=patient,
        vitals=vitals,
        clinical=clinical,
        medicines=medicines,
        today=current_calendar_date_text(),
        prescription_date=row[1],
        prescription_no=row[0],
    )


def doctor_prescription_list():
    """Searchable history of all saved/printed doctor prescriptions."""
    if not isuser() and not isadmin():
        return redirect(url_for('login'))
    keyword = request.args.get('q', '').strip()
    selected_date = request.args.get('date', '').strip()
    where = []
    params = []
    if selected_date:
        where.append('dp.prescription_date = ?')
        params.append(selected_date)
    if keyword:
        like = f'%{keyword}%'
        where.append('(dp.prescription_no LIKE ? OR p.name LIKE ? OR p.phone LIKE ? OR CAST(COALESCE((SELECT master.uhid_number FROM patients master WHERE master.id = COALESCE(p.source_patient_id, p.id)), COALESCE(p.source_patient_id, p.id)) AS TEXT) LIKE ? OR d.name LIKE ?)')
        params.extend([like, like, like, f'%{normalize_uhid_search(keyword)}%', like])
    where_sql = ('WHERE ' + ' AND '.join(where)) if where else ''
    rows = db.execute(
        f'''
        SELECT dp.id, dp.prescription_no, dp.prescription_date, dp.created_at,
               p.name, p.phone, COALESCE(p.source_patient_id, p.id), p.daily_patient_id,
               d.name, COALESCE(d.designation, ''), dp.clinical_json, dp.medicines_json,
               dp.created_by, p.id, dp.vitals_json, p.age,
               COALESCE(NULLIF(p.age_unit, ''), 'Y'), p.gender,
               COALESCE(d.specialization, ''), COALESCE(d.department, ''),
               COALESCE(d.license_number, ''), COALESCE(d.room_number, '')
        FROM doctor_prescriptions dp
        JOIN patients p ON p.id = dp.patient_id
        JOIN doctors d ON d.id = dp.doctor_id
        {where_sql}
        ORDER BY datetime(dp.created_at) DESC, dp.id DESC
        ''', params
    ).fetchall()
    prescriptions = []
    for row in rows:
        try:
            clinical = json.loads(row[10] or '{}')
            medicines = json.loads(row[11] or '[]')
            vitals = json.loads(row[14] or '{}')
        except (TypeError, ValueError):
            clinical, medicines, vitals = {}, [], {}
        prescriptions.append({
            'id': row[0], 'prescription_no': row[1], 'date': row[2], 'created_at': row[3],
            'patient_name': row[4], 'phone': row[5], 'uhid': row[6], 'ticket': row[7],
            'doctor_name': row[8], 'designation': row[9],
            'diagnosis': clinical.get('diagnosis') or '-', 'medicine_count': len(medicines),
            'created_by': row[12] or '-',
            'patient_id': row[13],
            'vitals': vitals,
            'clinical': clinical,
            'medicines': medicines,
            'patient_age': row[15], 'patient_age_unit': row[16], 'patient_gender': row[17],
            'specialization': row[18], 'department': row[19],
            'license_number': row[20], 'room_number': row[21],
            'status': 'Printed',
        })
    draft_rows = db.execute(
        '''SELECT pd.id, pd.draft_json, pd.updated_by, pd.updated_at,
                  p.name, p.phone, COALESCE(p.source_patient_id, p.id), p.daily_patient_id,
                  COALESCE(d.name, 'Not selected'), COALESCE(d.designation, ''), p.id,
                  p.age, COALESCE(NULLIF(p.age_unit, ''), 'Y'), p.gender,
                  COALESCE(d.specialization, ''), COALESCE(d.department, ''),
                  COALESCE(d.license_number, ''), COALESCE(d.room_number, '')
           FROM doctor_prescription_drafts pd
           JOIN patients p ON p.id = pd.patient_id
           LEFT JOIN doctors d ON d.id = pd.doctor_id
           ORDER BY datetime(pd.updated_at) DESC'''
    ).fetchall()
    for row in draft_rows:
        try:
            draft = json.loads(row[1] or '{}')
        except (TypeError, ValueError):
            draft = {}
        fields = draft.get('fields') or {}
        medicines = draft.get('medicines') or []
        draft_date = str(fields.get('prescriptionDate') or row[3] or '')[:10]
        search_text = f"{row[4]} {row[5]} {format_uhid(row[6])} {row[7]} {row[8]} draft".lower()
        if selected_date and draft_date != selected_date:
            continue
        if keyword and keyword.lower() not in search_text:
            continue
        prescriptions.append({
            'id': f'draft-{row[0]}', 'prescription_no': 'DRAFT', 'date': draft_date,
            'created_at': row[3], 'patient_name': row[4], 'phone': row[5], 'uhid': row[6],
            'ticket': row[7], 'doctor_name': row[8], 'designation': row[9],
            'diagnosis': fields.get('diagnosis') or '-', 'medicine_count': len(medicines),
            'created_by': row[2] or '-', 'status': 'Draft',
            'patient_id': row[10],
            'vitals': {
                'bp': fields.get('bp') or '', 'pulse': fields.get('pulse') or '',
                'temperature': fields.get('temperature') or '', 'weight': fields.get('weight') or '',
            },
            'clinical': {
                'complaints': fields.get('complaints') or '', 'findings': fields.get('findings') or '',
                'diagnosis': fields.get('diagnosis') or '', 'investigations': fields.get('investigations') or '',
                'advice': fields.get('advice') or '', 'followup': fields.get('followup') or '',
            },
            'medicines': medicines,
            'patient_age': row[11], 'patient_age_unit': row[12], 'patient_gender': row[13],
            'specialization': row[14], 'department': row[15],
            'license_number': row[16], 'room_number': row[17],
        })
    prescription_count_rows = db.execute(
        '''
        SELECT COALESCE(p.source_patient_id, p.id) AS patient_uhid, COUNT(*)
        FROM doctor_prescriptions dp
        JOIN patients p ON p.id = dp.patient_id
        GROUP BY COALESCE(p.source_patient_id, p.id)
        '''
    ).fetchall()
    prescription_counts = {row[0]: int(row[1] or 0) for row in prescription_count_rows}
    today_visit_rows = db.execute(
        '''
        SELECT id, COALESCE(source_patient_id, id) AS patient_uhid, daily_patient_id
        FROM patients
        WHERE date(created_at) = ? AND daily_patient_id IS NOT NULL
        ORDER BY daily_patient_id ASC, id ASC
        ''',
        (current_calendar_date_text(),)
    ).fetchall()
    today_visits = {
        row[1]: {'patient_id': row[0], 'ticket': row[2]}
        for row in today_visit_rows
    }
    for item in prescriptions:
        today_visit = today_visits.get(item['uhid'])
        item['prescription_count'] = prescription_counts.get(item['uhid'], 0)
        item['today_patient_id'] = today_visit['patient_id'] if today_visit else None
        item['today_ticket'] = today_visit['ticket'] if today_visit else None
        item['view_url'] = url_for('saved_doctor_prescription', prescription_id=item['id']) if item['status'] == 'Printed' else None
        item['new_url'] = url_for('doctor_prescription', patient_id=today_visit['patient_id']) if today_visit else None
    prescriptions.sort(key=lambda item: item.get('created_at') or '', reverse=True)
    return render_template('doctor_prescription_list.html', prescriptions=prescriptions, keyword=keyword, selected_date=selected_date)


def duty_management():
    """Track doctor rounds and nurse duty completion."""
    if not isadmin() and not isuser():
        return redirect(url_for('login'))

    selected_date = request.args.get('date', '').strip() or current_calendar_date_text()

    if request.method == 'POST':
        staff_role = request.form.get('staff_role', '').strip().lower()
        doctor_id = request.form.get('doctor_id', '').strip()
        staff_name = request.form.get('staff_name', '').strip()
        duty_date = request.form.get('duty_date', '').strip() or current_calendar_date_text()
        shift = request.form.get('shift', '').strip()
        ward = request.form.get('ward', '').strip()
        round_completed = 1 if request.form.get('round_completed') == 'on' else 0
        notes = request.form.get('notes', '').strip()

        if staff_role not in ('doctor', 'nurse'):
            return redirect(url_for('duty_management', date=duty_date, message="Please choose Doctor or Nurse."))
        if not shift or not ward:
            return redirect(url_for('duty_management', date=duty_date, message="Please choose shift and ward/unit."))

        doctor_id_value = None
        if staff_role == 'doctor':
            if not doctor_id or not doctor_id.isdigit():
                return redirect(url_for('duty_management', date=duty_date, message="Please select a doctor."))
            doctor_row = db.execute('SELECT id, name FROM doctors WHERE id = ? AND COALESCE(is_active, 1) = 1', (doctor_id,)).fetchone()
            if not doctor_row:
                return redirect(url_for('duty_management', date=duty_date, message="Doctor not found."))
            doctor_id_value = doctor_row[0]
            staff_name = doctor_row[1]
        elif not staff_name:
            return redirect(url_for('duty_management', date=duty_date, message="Please write the nurse name."))

        db.execute(
            '''
            INSERT INTO duty_records (
                staff_role, doctor_id, staff_name, duty_date, shift, ward,
                round_completed, notes, created_by, created_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, datetime('now', '+6 hours'))
            ''',
            (
                staff_role, doctor_id_value, staff_name, duty_date, shift, ward,
                round_completed, notes, str(session.get('user_id'))
            )
        )
        db.commit()
        add_system_log(f"{staff_role.title()} duty record saved: {staff_name}")
        return redirect(url_for('duty_management', date=duty_date, success="Duty record saved successfully."))

    doctor_list = db.execute('''
        SELECT id, name, COALESCE(designation, ''), department
        FROM doctors
        WHERE COALESCE(is_active, 1) = 1
        ORDER BY name ASC
    ''').fetchall()
    duty_rows = db.execute(
        '''
        SELECT id, staff_role, staff_name, duty_date, shift, ward, round_completed, notes, created_by, created_at
        FROM duty_records
        WHERE date(duty_date) = ?
        ORDER BY created_at DESC, id DESC
        ''',
        (selected_date,)
    ).fetchall()

    duty_records = [
        {
            'id': row[0],
            'staff_role': row[1],
            'staff_name': row[2],
            'duty_date': row[3],
            'shift': row[4],
            'ward': row[5],
            'round_completed': bool(row[6]),
            'notes': row[7] or '',
            'created_by': row[8],
            'created_at': row[9],
        }
        for row in duty_rows
    ]
    total_records = len(duty_records)
    completed_records = sum(1 for row in duty_records if row['round_completed'])
    doctor_records = sum(1 for row in duty_records if row['staff_role'] == 'doctor')
    nurse_records = sum(1 for row in duty_records if row['staff_role'] == 'nurse')
    doctor_completed = sum(1 for row in duty_records if row['staff_role'] == 'doctor' and row['round_completed'])
    nurse_completed = sum(1 for row in duty_records if row['staff_role'] == 'nurse' and row['round_completed'])
    completion_rate = round((completed_records / total_records) * 100) if total_records else 0
    today_text = current_calendar_date_text()
    try:
        shown_day = datetime.strptime(selected_date[:10], '%Y-%m-%d').date()
        previous_date, next_date = str(shown_day - timedelta(days=1)), str(shown_day + timedelta(days=1))
    except ValueError:
        previous_date = next_date = today_text

    return render_template(
        'duty_management.html',
        doctors=doctor_list,
        duty_records=duty_records,
        selected_date=selected_date,
        total_records=total_records,
        completed_records=completed_records,
        pending_records=total_records - completed_records,
        doctor_records=doctor_records,
        nurse_records=nurse_records,
        doctor_completed=doctor_completed,
        nurse_completed=nurse_completed,
        completion_rate=completion_rate,
        today=today_text,
        previous_date=previous_date,
        next_date=next_date,
        admin=isadmin(),
        message=request.args.get('message'),
        success=request.args.get('success')
    )

def patients_registration():
    """Patient registration page from the dashboard sidebar."""
    if not isadmin() and not isuser():
        return redirect(url_for('login'))

    list_view = request.args.get('view', '').strip().lower()
    show_all_patients = list_view == 'all'
    selected_date = request.args.get('date', '').strip() or current_calendar_date_text()
    patient_query = '''
        SELECT
            id,
            daily_patient_id,
            name,
            age,
            COALESCE(NULLIF(age_unit, ''), 'Y') AS age_unit,
            gender,
            phone,
            address,
            source_patient_id,
            (
                SELECT return_no
                FROM patient_visit_returns pvr
                WHERE pvr.patient_id = patients.id
                LIMIT 1
            ) AS visit_return_no,
            COALESCE(NULLIF(served_by, ''), 'Admin') AS served_by
        FROM patients
    '''
    if show_all_patients:
        patient_query += '''
            WHERE source_patient_id IS NULL
            ORDER BY datetime(created_at) DESC, id DESC
        '''
        patient_list = db.execute(patient_query).fetchall()
        daily_patient_total = db.execute(
            'SELECT COUNT(*) FROM patients WHERE date(created_at) = ? AND daily_patient_id IS NOT NULL',
            (selected_date,)
        ).fetchone()[0]
    else:
        patient_query += '''
            WHERE date(created_at) = ? AND daily_patient_id IS NOT NULL
            ORDER BY COALESCE(daily_patient_id, id) ASC, id ASC
        '''
        patient_list = db.execute(patient_query, (selected_date,)).fetchall()
        daily_patient_total = len(patient_list)
    from care.patient_serials import next_desk_ticket
    next_daily_ticket_no = next_desk_ticket(current_calendar_date_text())
    due_patient_uhids = {row[0] for row in db.execute('''
        SELECT COALESCE(p.source_patient_id, p.id)
        FROM patients p
        WHERE p.doctor_due_amount > 0
          AND NOT EXISTS (SELECT 1 FROM patient_visit_returns r WHERE r.patient_id = p.id)
        UNION
        SELECT COALESCE(p.source_patient_id, p.id)
        FROM test_bills tb JOIN patients p ON p.id = tb.patient_id
        WHERE tb.due_amount > 0
          AND NOT EXISTS (SELECT 1 FROM test_bill_returns r WHERE r.test_bill_id = tb.id)
        UNION
        SELECT COALESCE(p.source_patient_id, p.id)
        FROM discharge_bills b JOIN patients p ON p.id = b.patient_id
        WHERE b.due_amount > 0
    ''').fetchall()}
    doctor_options = db.execute('''
        SELECT id, name, COALESCE(designation, '') AS designation,
               COALESCE(consultation_fee, 0) AS consultation_fee
        FROM doctors
        WHERE COALESCE(is_active, 1) = 1
        ORDER BY name ASC
    ''').fetchall()
    return render_template(
        'patients_registration.html',
        patients=patient_list,
        due_patient_uhids=due_patient_uhids,
        admin=isadmin(),
        show_all_patients=show_all_patients,
        selected_date=selected_date,
        daily_patient_total=daily_patient_total,
        next_daily_ticket_no=next_daily_ticket_no,
        doctor_options=doctor_options
    )


def patients_info():
    """Show all registered patient details with full service and bill history."""
    if not isadmin() and not isuser():
        return redirect(url_for('login'))

    keyword = request.args.get('keyword', '').strip()
    message = request.args.get('message', '').strip()
    patient_query = '''
        SELECT
            id,
            daily_patient_id,
            name,
            age,
            COALESCE(NULLIF(age_unit, ''), 'Y') AS age_unit,
            gender,
            phone,
            email,
            dob,
            blood_group,
            address,
            emergency_contact_name,
            emergency_contact_phone,
            medical_history,
            patient_status,
            doctor_name,
            doctor_designation,
            referer_name,
            doctor_fee,
            created_at
        FROM patients
        WHERE source_patient_id IS NULL
    '''
    patient_params = []
    if keyword.upper().startswith('AJH') and normalize_uhid_search(keyword).isdigit():
        patient_query += ' AND uhid_number = ?'
        patient_params.append(int(normalize_uhid_search(keyword)))
    elif keyword:
        patient_query += '''
            AND (
                CAST(uhid_number AS TEXT) LIKE ?
                OR CAST(COALESCE(daily_patient_id, '') AS TEXT) LIKE ?
                OR LOWER(name) LIKE LOWER(?)
                OR phone LIKE ?
                OR address LIKE ?
                OR EXISTS (
                    SELECT 1
                    FROM patients child
                    WHERE child.source_patient_id = patients.id
                      AND (
                          CAST(patients.uhid_number AS TEXT) LIKE ?
                          OR CAST(COALESCE(child.daily_patient_id, '') AS TEXT) LIKE ?
                          OR LOWER(child.name) LIKE LOWER(?)
                          OR child.phone LIKE ?
                      )
                )
            )
        '''
        like_keyword = f'%{normalize_uhid_search(keyword)}%'
        patient_params.extend([like_keyword] * 9)
    patient_query += ' ORDER BY datetime(created_at) DESC, id DESC'

    patient_rows = db.execute(patient_query, patient_params).fetchall()
    patient_records = []
    total_visit_count = 0
    grand_bill_total = 0

    for patient in patient_rows:
        patient_id = patient[0]
        visit_rows = db.execute(
            '''
            SELECT
                id,
                daily_patient_id,
                serial_no,
                patient_status,
                doctor_name,
                doctor_designation,
                referer_name,
                doctor_fee,
                created_at, doctor_paid_amount, doctor_due_amount, doctor_payment_method
            FROM patients
            WHERE id = ? OR source_patient_id = ?
            ORDER BY datetime(created_at) DESC, id DESC
            ''',
            (patient_id, patient_id)
        ).fetchall()
        visit_ids = [row[0] for row in visit_rows]
        total_visit_count += len(visit_rows)

        consultation_total = sum(float(row[7] or 0) for row in visit_rows)
        service_bills = []
        test_bills = []
        discharge_bills = []
        service_names = []

        if visit_ids:
            placeholders = ','.join('?' for _ in visit_ids)
            service_bill_rows = db.execute(
                f'''
                SELECT
                    b.id,
                    b.patient_id,
                    b.created_at,
                    COALESCE(SUM(COALESCE(bi.quantity, 1) * COALESCE(bi.price, 0)), b.total_amount, 0) AS calculated_total,
                    GROUP_CONCAT(s.name, ', ') AS service_names
                FROM bills b
                LEFT JOIN bill_items bi ON bi.bill_id = b.id
                LEFT JOIN services s ON s.id = bi.service_id
                WHERE b.patient_id IN ({placeholders})
                GROUP BY b.id
                ORDER BY datetime(b.created_at) DESC, b.id DESC
                ''',
                visit_ids
            ).fetchall()
            service_bills = [
                {
                    'id': row[0],
                    'patient_id': row[1],
                    'created_at': row[2],
                    'total': float(row[3] or 0),
                    'services': row[4] or 'Service bill',
                }
                for row in service_bill_rows
            ]

            test_bill_rows = db.execute(
                f'''
                SELECT
                    tb.id,
                    tb.patient_id,
                    tb.invoice_no,
                    tb.created_at,
                    tb.discount_amount,
                    tb.total_amount,
                    tb.received_amount,
                    tb.due_amount,
                    GROUP_CONCAT(tbi.test_name, ', ') AS test_names
                FROM test_bills tb
                LEFT JOIN test_bill_items tbi ON tbi.test_bill_id = tb.id
                WHERE tb.patient_id IN ({placeholders})
                GROUP BY tb.id
                ORDER BY datetime(tb.created_at) DESC, tb.id DESC
                ''',
                visit_ids
            ).fetchall()
            test_bills = [
                {
                    'id': row[0],
                    'patient_id': row[1],
                    'invoice_no': row[2],
                    'created_at': row[3],
                    'discount': float(row[4] or 0),
                    'total': float(row[5] or 0),
                    'received': float(row[6] or 0),
                    'due': float(row[7] or 0),
                    'tests': row[8] or 'Pathology bill',
                }
                for row in test_bill_rows
            ]

            discharge_bill_rows = db.execute(
                f'''
                SELECT
                    dbill.id,
                    dbill.admission_id,
                    dbill.bill_no,
                    dbill.admission_date,
                    dbill.discharge_date,
                    dbill.stay_days,
                    dbill.total_amount,
                    dbill.discount,
                    dbill.gross_amount,
                    dbill.paid_amount,
                    dbill.due_amount,
                    dbill.created_at,
                    COALESCE(d.name, 'Not assigned'),
                    a.room_number,
                    a.reason
                FROM discharge_bills dbill
                LEFT JOIN admissions a ON a.id = dbill.admission_id
                LEFT JOIN doctors d ON d.id = a.doctor_id
                WHERE dbill.patient_id IN ({placeholders})
                ORDER BY datetime(dbill.created_at) DESC, dbill.id DESC
                ''',
                visit_ids
            ).fetchall()
            discharge_bills = [
                {
                    'id': row[0],
                    'admission_id': row[1],
                    'bill_no': row[2] or f'DB-{row[1]}',
                    'admission_date': row[3] or '',
                    'discharge_date': row[4] or '',
                    'stay_days': int(row[5] or 1),
                    'total': float(row[6] or 0),
                    'discount': float(row[7] or 0),
                    'net': float(row[8] or 0),
                    'paid': float(row[9] or 0),
                    'due': float(row[10] or 0),
                    'created_at': row[11] or row[4] or '',
                    'doctor_name': row[12] or 'Not assigned',
                    'bed': row[13] or '',
                    'reason': row[14] or '',
                }
                for row in discharge_bill_rows
            ]

        for visit in visit_rows:
            if visit[4]:
                service_names.append(f"Doctor Consultation - {visit[4]}")
        for bill in service_bills:
            service_names.extend([name.strip() for name in bill['services'].split(',') if name.strip()])
        for bill in test_bills:
            service_names.extend([name.strip() for name in bill['tests'].split(',') if name.strip()])
        if discharge_bills:
            service_names.append('Inpatient Discharge')

        unique_services = []
        for service_name in service_names:
            if service_name and service_name not in unique_services:
                unique_services.append(service_name)

        patient_total = (
            consultation_total
            + sum(bill['total'] for bill in service_bills)
            + sum(bill['total'] for bill in test_bills)
            + sum(bill['net'] for bill in discharge_bills)
        )
        grand_bill_total += patient_total
        due_total = (
            sum(bill['due'] for bill in test_bills)
            + sum(float(row[10] or 0) for row in visit_rows)
            + sum(bill['due'] for bill in discharge_bills)
        )
        bill_count = (
            len(service_bills) + len(test_bills) + len(discharge_bills)
            + sum(float(row[7] or 0) > 0 for row in visit_rows)
        )
        last_visit_at = visit_rows[0][8] if visit_rows else patient[19]
        last_service_name = unique_services[0] if unique_services else 'No service yet'

        patient_records.append({
            'patient': {
                'id': patient[0],
                'daily_patient_id': patient[1],
                'name': patient[2],
                'age': patient[3],
                'age_unit': patient[4],
                'gender': patient[5],
                'phone': patient[6],
                'email': patient[7] or '',
                'dob': patient[8] or '',
                'blood_group': patient[9] or '',
                'address': patient[10] or '',
                'emergency_contact_name': patient[11] or '',
                'emergency_contact_phone': patient[12] or '',
                'medical_history': patient[13] or '',
                'patient_status': patient[14] or '',
                'doctor_name': patient[15] or '',
                'doctor_designation': patient[16] or '',
                'referer_name': patient[17] or '',
                'doctor_fee': float(patient[18] or 0),
                'created_at': patient[19],
            },
            'visits': [
                {
                    'id': row[0],
                    'daily_patient_id': row[1],
                    'serial_no': row[2] or '',
                    'patient_status': row[3] or '',
                    'doctor_name': row[4] or '',
                    'doctor_designation': row[5] or '',
                    'referer_name': row[6] or '',
                    'doctor_fee': float(row[7] or 0),
                    'created_at': row[8],
                    'paid_amount': float(row[9] or 0),
                    'due_amount': float(row[10] or 0),
                    'payment_method': row[11] or 'Cash',
                }
                for row in visit_rows
            ],
            'service_bills': service_bills,
            'test_bills': test_bills,
            'discharge_bills': discharge_bills,
            'service_names': unique_services,
            'consultation_total': consultation_total,
            'patient_total': patient_total,
            'due_total': due_total,
            'bill_count': bill_count,
            'last_visit_at': last_visit_at,
            'last_service_name': last_service_name,
        })

    from .patient_profile import enrich_patient_profiles
    enrich_patient_profiles(patient_records)

    summary = {
        'patient_count': len(patient_records),
        'visit_count': total_visit_count,
        'bill_total': grand_bill_total,
        'due_count': sum(record['due_total'] > 0 for record in patient_records),
        'billed_count': sum(record['bill_count'] > 0 for record in patient_records),
        'no_service_count': sum(not record['service_names'] for record in patient_records),
    }

    return render_template(
        'patients_info.html',
        patient_records=patient_records,
        summary=summary,
        keyword=keyword,
        message=message
    )


def edit_patient_profile(patient_id):
    """Update shared patient profile fields across the original patient and visits."""
    ajax = request.headers.get('X-Requested-With') == 'XMLHttpRequest'

    def profile_error(message):
        if ajax:
            return jsonify({'success': False, 'error': message}), 400
        return redirect(url_for('edit_patient_profile', patient_id=root_patient_id, keyword=keyword, message=message))

    if not isadmin() and not isuser():
        return redirect(url_for('login'))

    keyword = request.args.get('keyword', '').strip()
    message = request.args.get('message', '').strip()

    patient_row = db.execute(
        'SELECT id, source_patient_id FROM patients WHERE id = ?',
        (patient_id,)
    ).fetchone()
    if not patient_row:
        return redirect(url_for('patients_info', keyword=keyword, message='Patient not found.'))

    root_patient_id = patient_row[1] or patient_row[0]

    if request.method == 'GET':
        profile_row = db.execute(
            '''
            SELECT
                id,
                daily_patient_id,
                name,
                age,
                COALESCE(NULLIF(age_unit, ''), 'Y') AS age_unit,
                gender,
                phone,
                email,
                dob,
                blood_group,
                address,
                emergency_contact_name,
                emergency_contact_phone,
                medical_history,
                patient_status,
                created_at
            FROM patients
            WHERE id = ?
            ''',
            (root_patient_id,)
        ).fetchone()
        if not profile_row:
            return redirect(url_for('patients_info', keyword=keyword, message='Patient not found.'))

        patient = {
            'id': profile_row[0],
            'daily_patient_id': profile_row[1],
            'name': profile_row[2] or '',
            'age': profile_row[3] or '',
            'age_unit': profile_row[4] or 'Y',
            'gender': profile_row[5] or '',
            'phone': profile_row[6] or '',
            'email': profile_row[7] or '',
            'dob': profile_row[8] or '',
            'blood_group': profile_row[9] or '',
            'address': profile_row[10] or '',
            'emergency_contact_name': profile_row[11] or '',
            'emergency_contact_phone': profile_row[12] or '',
            'medical_history': profile_row[13] or '',
            'patient_status': profile_row[14] or '',
            'created_at': profile_row[15],
        }
        return render_template(
            'patient_profile_edit.html',
            patient=patient,
            keyword=keyword,
            message=message
        )

    name = (request.form.get('name') or '').strip()
    age = (request.form.get('age') or '').strip()
    age_unit = (request.form.get('age_unit') or 'Y').strip().upper()
    gender = (request.form.get('gender') or '').strip()
    phone = (request.form.get('phone') or '').strip()
    email = (request.form.get('email') or '').strip()
    dob = (request.form.get('dob') or '').strip()
    blood_group = (request.form.get('blood_group') or '').strip()
    address = (request.form.get('address') or '').strip()
    emergency_contact_name = (request.form.get('emergency_contact_name') or '').strip()
    emergency_contact_phone = (request.form.get('emergency_contact_phone') or '').strip()
    medical_history = (request.form.get('medical_history') or '').strip()
    patient_status = (request.form.get('patient_status') or '').strip()

    if not name or not age or not gender or not phone or not blood_group or not address or not patient_status:
        return profile_error('Please fill in all required profile fields.')
    if not age.isdigit() or int(age) < 0:
        return profile_error('Please enter a valid age.')
    if age_unit not in ('Y', 'M', 'D'):
        age_unit = 'Y'
    if not phone.isdigit() or len(phone) < 7:
        return profile_error('Please enter a valid phone number.')
    if emergency_contact_phone and (not emergency_contact_phone.isdigit() or len(emergency_contact_phone) < 7):
        return profile_error('Please enter a valid emergency contact number.')

    db.execute(
        '''
        UPDATE patients
        SET
            name = ?,
            age = ?,
            age_unit = ?,
            gender = ?,
            phone = ?,
            email = ?,
            dob = ?,
            blood_group = ?,
            address = ?,
            emergency_contact_name = ?,
            emergency_contact_phone = ?,
            medical_history = ?,
            patient_status = ?
        WHERE id = ? OR source_patient_id = ?
        ''',
        (
            name,
            int(age),
            age_unit,
            gender,
            phone,
            email,
            dob,
            blood_group,
            address,
            emergency_contact_name,
            emergency_contact_phone,
            medical_history,
            patient_status,
            root_patient_id,
            root_patient_id,
        )
    )
    db.commit()
    add_system_log(f"Patient profile updated: {name} ({phone})", root_patient_id)

    if ajax:
        return jsonify({'success': True, 'patient_id': root_patient_id})
    return redirect(url_for('patients_info', keyword=keyword, message='Patient profile updated successfully.'))


def get_patient_detail_record(patient_id):
    """Build one patient's complete visit and billing history for printable details."""
    patient_row = db.execute(
        '''
        SELECT
            id,
            daily_patient_id,
            name,
            age,
            COALESCE(NULLIF(age_unit, ''), 'Y') AS age_unit,
            gender,
            phone,
            email,
            blood_group,
            address,
            emergency_contact_phone,
            patient_status,
            doctor_name,
            doctor_designation,
            referer_name,
            doctor_fee,
            created_at,
            source_patient_id
        FROM patients
        WHERE id = ?
        ''',
        (patient_id,)
    ).fetchone()
    if not patient_row:
        return None

    master_patient_id = patient_row[17] or patient_row[0]
    if master_patient_id != patient_row[0]:
        master_row = db.execute(
            '''
            SELECT
                id,
                daily_patient_id,
                name,
                age,
                COALESCE(NULLIF(age_unit, ''), 'Y') AS age_unit,
                gender,
                phone,
                email,
                blood_group,
                address,
                emergency_contact_phone,
                patient_status,
                doctor_name,
                doctor_designation,
                referer_name,
                doctor_fee,
                created_at,
                source_patient_id
            FROM patients
            WHERE id = ?
            ''',
            (master_patient_id,)
        ).fetchone()
        if master_row:
            patient_row = master_row

    visit_rows = db.execute(
        '''
        SELECT
            id,
            daily_patient_id,
            serial_no,
            patient_status,
            doctor_name,
            doctor_designation,
            referer_name,
            doctor_fee,
            created_at
        FROM patients
        WHERE id = ? OR source_patient_id = ?
        ORDER BY datetime(created_at) DESC, id DESC
        ''',
        (master_patient_id, master_patient_id)
    ).fetchall()
    visit_ids = [row[0] for row in visit_rows]
    consultation_total = sum(float(row[7] or 0) for row in visit_rows)
    service_bills = []
    test_bills = []

    if visit_ids:
        placeholders = ','.join('?' for _ in visit_ids)
        service_bill_rows = db.execute(
            f'''
            SELECT
                b.id,
                b.patient_id,
                b.created_at,
                COALESCE(SUM(COALESCE(bi.quantity, 1) * COALESCE(bi.price, 0)), b.total_amount, 0) AS calculated_total,
                GROUP_CONCAT(s.name, ', ') AS service_names
            FROM bills b
            LEFT JOIN bill_items bi ON bi.bill_id = b.id
            LEFT JOIN services s ON s.id = bi.service_id
            WHERE b.patient_id IN ({placeholders})
            GROUP BY b.id
            ORDER BY datetime(b.created_at) DESC, b.id DESC
            ''',
            visit_ids
        ).fetchall()
        service_bills = [
            {
                'id': row[0],
                'patient_id': row[1],
                'created_at': row[2],
                'total': float(row[3] or 0),
                'services': row[4] or 'Service bill',
            }
            for row in service_bill_rows
        ]

        test_bill_rows = db.execute(
            f'''
            SELECT
                tb.id,
                tb.patient_id,
                tb.invoice_no,
                tb.created_at,
                tb.discount_amount,
                tb.total_amount,
                tb.received_amount,
                tb.due_amount,
                GROUP_CONCAT(tbi.test_name, ', ') AS test_names
            FROM test_bills tb
            LEFT JOIN test_bill_items tbi ON tbi.test_bill_id = tb.id
            WHERE tb.patient_id IN ({placeholders})
            GROUP BY tb.id
            ORDER BY datetime(tb.created_at) DESC, tb.id DESC
            ''',
            visit_ids
        ).fetchall()
        test_bills = [
            {
                'id': row[0],
                'patient_id': row[1],
                'invoice_no': row[2],
                'created_at': row[3],
                'discount': float(row[4] or 0),
                'total': float(row[5] or 0),
                'received': float(row[6] or 0),
                'due': float(row[7] or 0),
                'tests': row[8] or 'Pathology bill',
            }
            for row in test_bill_rows
        ]

    patient_total = consultation_total + sum(bill['total'] for bill in service_bills) + sum(bill['total'] for bill in test_bills)
    due_total = sum(bill['due'] for bill in test_bills)
    received_total = sum(bill['received'] for bill in test_bills)
    discount_total = sum(bill['discount'] for bill in test_bills)

    return {
        'patient': {
            'id': patient_row[0],
            'daily_patient_id': patient_row[1],
            'name': patient_row[2],
            'age': patient_row[3],
            'age_unit': patient_row[4],
            'gender': patient_row[5],
            'phone': patient_row[6],
            'email': patient_row[7] or '',
            'blood_group': patient_row[8] or '',
            'address': patient_row[9] or '',
            'emergency_contact_phone': patient_row[10] or '',
            'patient_status': patient_row[11] or '',
            'doctor_name': patient_row[12] or '',
            'doctor_designation': patient_row[13] or '',
            'referer_name': patient_row[14] or '',
            'doctor_fee': float(patient_row[15] or 0),
            'created_at': patient_row[16],
        },
        'visits': [
            {
                'id': row[0],
                'daily_patient_id': row[1],
                'serial_no': row[2] or '',
                'patient_status': row[3] or '',
                'doctor_name': row[4] or '',
                'doctor_designation': row[5] or '',
                'referer_name': row[6] or '',
                'doctor_fee': float(row[7] or 0),
                'created_at': row[8],
            }
            for row in visit_rows
        ],
        'service_bills': service_bills,
        'test_bills': test_bills,
        'consultation_total': consultation_total,
        'service_total': sum(bill['total'] for bill in service_bills),
        'test_total': sum(bill['total'] for bill in test_bills),
        'received_total': received_total,
        'discount_total': discount_total,
        'due_total': due_total,
        'patient_total': patient_total,
        'bill_count': len(service_bills) + len(test_bills),
    }


def patient_details_bill(patient_id):
    """Printable all-details bill for one registered patient."""
    if not isadmin() and not isuser():
        return redirect(url_for('login'))

    record = get_patient_detail_record(patient_id)
    if not record:
        return redirect(url_for('patients_info', keyword='', message='Patient not found.'))

    printed_by = get_current_actor()[2]
    return render_template(
        'patient_details_bill.html',
        record=record,
        patient=record['patient'],
        amount_in_words=amount_to_words(record['patient_total']),
        printed_by=printed_by
    )


def patient_visits_print(patient_id):
    """Printable all registration visits for one registered patient."""
    if not isadmin() and not isuser():
        return redirect(url_for('login'))

    record = get_patient_detail_record(patient_id)
    if not record:
        return redirect(url_for('patients_info', keyword='', message='Patient not found.'))

    printed_by = get_current_actor()[2]
    return render_template(
        'patient_visits_print.html',
        record=record,
        patient=record['patient'],
        printed_by=printed_by,
        amount_in_words=amount_to_words(record['consultation_total'])
    )


def patient_pathology_print(patient_id):
    """Printable all pathology bills for one registered patient."""
    if not isadmin() and not isuser():
        return redirect(url_for('login'))

    record = get_patient_detail_record(patient_id)
    if not record:
        return redirect(url_for('patients_info', keyword='', message='Patient not found.'))

    printed_by = get_current_actor()[2]
    return render_template(
        'patient_pathology_print.html',
        record=record,
        patient=record['patient'],
        printed_by=printed_by,
        amount_in_words=amount_to_words(record['test_total'])
    )


def search_registered_patient():
    """Find existing master patients so a new daily bill can be created without duplicating All Patients."""
    if not isadmin() and not isuser():
        return jsonify({'success': False, 'patients': []}), 401

    keyword = request.args.get('keyword', '').strip()
    if len(keyword) < 2 and not keyword.isdigit():
        return jsonify({'success': True, 'patients': []})

    search_keyword = normalize_uhid_search(keyword)
    # Prefixed numbers identify a UHID; short plain numbers also match tickets.
    is_exact_uhid_search = search_keyword.isdigit() and (
        keyword.upper().startswith('AJH') or len(search_keyword) <= 6
    )
    if is_exact_uhid_search:
        from .patient_identity import patient_id_from_uhid
        matched_id = patient_id_from_uhid(keyword) or 0
        if keyword.upper().startswith('AJH'):
            search_condition = 'id = ?'
            search_params = (matched_id,)
            search_order = 'id DESC'
        else:
            search_condition = '(id = ? OR daily_patient_id = ?)'
            search_params = (matched_id, int(keyword), matched_id)
            search_order = 'CASE WHEN id = ? THEN 0 ELSE 1 END, id DESC'
    else:
        search_condition = '''
            (
                CAST(id AS TEXT) LIKE ?
                OR CAST(COALESCE(daily_patient_id, '') AS TEXT) LIKE ?
                OR LOWER(name) LIKE LOWER(?)
                OR phone LIKE ?
            )
        '''
        like_search = f'%{search_keyword}%'
        search_params = (like_search, like_search, like_search, like_search, search_keyword)
        search_order = '''
            CASE WHEN phone = ? THEN 0 ELSE 1 END,
            datetime(created_at) DESC,
            id DESC
        '''

    rows = db.execute(
        f'''
        SELECT
            id,
            daily_patient_id,
            name,
            age,
            COALESCE(NULLIF(age_unit, ''), 'Y') AS age_unit,
            gender,
            phone,
            email,
            dob,
            blood_group,
            address,
            emergency_contact_name,
            emergency_contact_phone,
            medical_history,
            patient_status,
            doctor_name,
            doctor_designation,
            referer_name,
            doctor_fee,
            created_at
        FROM patients
        WHERE source_patient_id IS NULL
          AND {search_condition}
        ORDER BY {search_order}
        LIMIT 12
        ''',
        search_params
    ).fetchall()

    patients = [
        {
            'id': row[0],
            'uhid_display': format_uhid(row[0]),
            'daily_patient_id': row[1],
            'name': row[2],
            'age': row[3],
            'age_unit': row[4],
            'gender': row[5],
            'phone': row[6],
            'email': row[7] or '',
            'dob': row[8] or '',
            'blood_group': row[9] or '',
            'address': row[10] or '',
            'emergency_contact_name': row[11] or '',
            'emergency_contact_phone': row[12] or '',
            'medical_history': row[13] or '',
            'patient_status': row[14] or 'OLD',
            'doctor_name': row[15] or '',
            'doctor_designation': row[16] or '',
            'referer_name': row[17] or '',
            'doctor_fee': row[18] or '',
            'created_at': format_date_display(row[19]),
        }
        for row in rows
    ]
    return jsonify({'success': True, 'patients': patients})


def ticket_print(patient_id):
    """Printable doctor ticket invoice for a registered patient."""
    if not isadmin() and not isuser():
        return redirect(url_for('login'))

    ticket = db.execute('''
        SELECT
            id,
            daily_patient_id,
            serial_no,
            name,
            age,
            COALESCE(NULLIF(age_unit, ''), 'Y') AS age_unit,
            gender,
            phone,
            blood_group,
            address,
            emergency_contact_phone,
            patient_status,
            doctor_name,
            doctor_designation,
            referer_name,
            doctor_fee,
            doctor_paid_amount,
            doctor_due_amount,
            created_at,
            source_patient_id,
            doctor_payment_method
        FROM patients
        WHERE id = ?
    ''', (patient_id,)).fetchone()

    if not ticket:
        return redirect(url_for('patients_registration', message="Patient ticket not found."))

    doctor_fee = ticket[15] or 0
    doctor_paid_amount = float(ticket[16] or 0)
    doctor_due_amount = float(ticket[17] or 0)
    doctor_settlement = db.execute('''
        SELECT COALESCE(SUM(discount_amount), 0),
               COALESCE((
                   SELECT payment_method
                   FROM doctor_fee_due_collections latest
                   WHERE latest.patient_id = ?
                   ORDER BY latest.id DESC
                   LIMIT 1
               ), ?)
        FROM doctor_fee_due_collections
        WHERE patient_id = ?
    ''', (patient_id, ticket[20] or 'Cash', patient_id)).fetchone()
    doctor_discount_amount = float(doctor_settlement[0] or 0) if doctor_settlement else 0.0
    doctor_payment_method = doctor_settlement[1] if doctor_settlement else ticket[20] or 'Cash'
    source_patient_id = ticket[19]
    ticket_info = {
        'uhid': source_patient_id or ticket[0],
        'visit_id': ticket[0],
        'ticket_no': ticket[1],
        'serial_no': ticket[2],
        'name': ticket[3],
        'age': ticket[4],
        'age_unit': ticket[5],
        'gender': ticket[6],
        'phone': ticket[7],
        'blood_group': ticket[8],
        'address': ticket[9],
        'emergency_contact_phone': ticket[10],
        'patient_status': ticket[11],
        'doctor_name': ticket[12],
        'doctor_designation': ticket[13],
        'referer_name': ticket[14],
        'doctor_fee': doctor_fee,
        'original_doctor_fee': float(doctor_fee or 0) + doctor_discount_amount,
        'discount_amount': doctor_discount_amount,
        'paid_amount': doctor_paid_amount,
        'due_amount': doctor_due_amount,
        'payment_method': doctor_payment_method,
        'created_at': ticket[18],
        'bill_no': ticket[1] or ticket[0],
        'barcode': ticket[1] or ticket[0]
    }

    prepared_log = db.execute('''
        SELECT actor_name
        FROM logs
        WHERE patient_id = ?
          AND action LIKE 'Patient created:%'
        ORDER BY timestamp ASC, id ASC
        LIMIT 1
    ''', (patient_id,)).fetchone()
    prepared_by = prepared_log[0] if prepared_log and prepared_log[0] else 'Unknown user'
    printed_by = get_current_actor()[2]
    ticket_created_date = str(ticket[18]).split(' ')[0] if ticket[18] else None
    if request.args.get('return_to') == 'doctor_due':
        return_url = url_for('doctor_fee_due_collection')
    else:
        return_url = url_for('patients_registration', view='list', date=ticket_created_date) if ticket_created_date else url_for('patients_registration', view='list')

    return render_template(
        'ticket_print.html',
        print_format='thermal' if request.args.get('print_format', '').lower() == 'thermal' else 'a5',
        ticket=ticket_info,
        amount_in_words=amount_to_words(doctor_fee),
        prepared_by=prepared_by,
        printed_by=printed_by,
        return_url=return_url
    )

def tickets():
    return redirect(url_for('patients_registration'))

def add_doctor():
    """Add a doctor when Add Doctor permission is granted."""
    if isadmin() or isuser():
        if request.method == 'POST':
            name = request.form.get('name')
            phone = request.form.get('phone')
            email = request.form.get('email')
            specialization = request.form.get('specialization')
            designation = request.form.get('designation')
            department = request.form.get('department')
            license_number = request.form.get('license_number')
            availability = request.form.get('availability')
            experience = request.form.get('experience')
            room_number = request.form.get('room_number')
            consultation_fee = request.form.get('consultation_fee', '').strip()

            if not name or not phone or not email or not specialization or not designation or not department or not license_number or not availability or not experience or not room_number or consultation_fee == '':
                return render_template("add_doctor.html", error="Please fill in all required fields.")
            if not phone.isdigit() or len(phone) < 7:
                return render_template("add_doctor.html", error="Please enter a valid phone number.")
            if not experience.isdigit() or int(experience) < 0:
                return render_template("add_doctor.html", error="Please enter a valid number of years of experience.")
            try:
                consultation_fee_value = float(consultation_fee)
                if not math.isfinite(consultation_fee_value) or consultation_fee_value < 0:
                    raise ValueError
            except (TypeError, ValueError):
                return render_template("add_doctor.html", error="Please enter a valid consultation fee.")
            
            db.execute('''INSERT INTO doctors (name, phone, email, specialization, designation, department, license_number, availability, experience, room_number, consultation_fee, is_active)
                          VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1)''',
                      (name, phone, email, specialization, designation, department, license_number, availability, experience, room_number, consultation_fee_value))
            db.commit()
            return redirect(url_for('doctors', success="Doctor added successfully."))
        return render_template("add_doctor.html", error=request.args.get('error', '').strip())
    else:
        return redirect(url_for('login'))

def edit_doctor(doctor_id):
    """Edit doctor information when Edit Doctor permission is granted."""
    if not (isadmin() or isuser()):
        return redirect(url_for('login'))

    doctor = db.execute('''
        SELECT id, name, phone, email, specialization, designation,
               department, license_number, availability, experience, room_number,
               COALESCE(consultation_fee, 0)
        FROM doctors
        WHERE id = ? AND COALESCE(is_active, 1) = 1
    ''', (doctor_id,)).fetchone()
    if not doctor:
        return redirect(url_for('doctors', message="Doctor not found."))

    if request.method == 'POST':
        name = request.form.get('name')
        phone = request.form.get('phone')
        email = request.form.get('email')
        specialization = request.form.get('specialization')
        designation = request.form.get('designation')
        department = request.form.get('department')
        license_number = request.form.get('license_number')
        availability = request.form.get('availability')
        experience = request.form.get('experience')
        room_number = request.form.get('room_number')
        consultation_fee = request.form.get('consultation_fee', '').strip()

        if not name or not phone or not email or not specialization or not designation or not department or not license_number or not availability or not experience or not room_number or consultation_fee == '':
            return render_template("add_doctor.html", error="Please fill in all required fields.", doctor=doctor, mode="edit")
        if not phone.isdigit() or len(phone) < 7:
            return render_template("add_doctor.html", error="Please enter a valid phone number.", doctor=doctor, mode="edit")
        if not experience.isdigit() or int(experience) < 0:
            return render_template("add_doctor.html", error="Please enter a valid number of years of experience.", doctor=doctor, mode="edit")
        try:
            consultation_fee_value = float(consultation_fee)
            if not math.isfinite(consultation_fee_value) or consultation_fee_value < 0:
                raise ValueError
        except (TypeError, ValueError):
            return render_template("add_doctor.html", error="Please enter a valid consultation fee.", doctor=doctor, mode="edit")

        db.execute('''
            UPDATE doctors
            SET name = ?, phone = ?, email = ?, specialization = ?, designation = ?,
                department = ?, license_number = ?, availability = ?, experience = ?, room_number = ?,
                consultation_fee = ?
            WHERE id = ?
        ''', (name, phone, email, specialization, designation, department, license_number, availability, experience, room_number, consultation_fee_value, doctor_id))
        db.commit()
        return redirect(url_for('doctors', success="Doctor information updated successfully."))

    return render_template("add_doctor.html", doctor=doctor, mode="edit")


def delete_doctor(doctor_id):
    """Remove a doctor from active use while preserving linked clinical history."""
    if not isadmin() and not isuser():
        return redirect(url_for('login'))

    doctor = db.execute('SELECT id, name FROM doctors WHERE id = ? AND COALESCE(is_active, 1) = 1', (doctor_id,)).fetchone()
    if not doctor:
        return redirect(url_for('doctors', message='Doctor not found.'))

    linked_sources = (
        ('admissions', 'admission record'),
        ('doctor_prescriptions', 'prescription'),
        ('doctor_prescription_drafts', 'prescription draft'),
        ('duty_records', 'duty record'),
        ('patient_queue_state', 'patient queue record'),
    )
    linked_counts = []
    for table_name, label in linked_sources:
        if not db.table_exists(table_name):
            continue
        count = db.execute(
            f'SELECT COUNT(*) FROM "{table_name}" WHERE doctor_id = ?',
            (doctor_id,)
        ).fetchone()[0]
        if count:
            linked_counts.append(f'{count} {label}{"s" if count != 1 else ""}')

    if linked_counts:
        db.execute('UPDATE doctors SET is_active = 0 WHERE id = ?', (doctor_id,))
        db.commit()
        add_system_log(
            f'Doctor removed from active list: {doctor[1]} (ID {doctor_id}); preserved {", ".join(linked_counts)}'
        )
        return redirect(url_for(
            'doctors',
            success=f'Dr. {doctor[1]} deleted from the active Doctors list. Historical records were preserved.'
        ))

    try:
        db.execute('DELETE FROM doctors WHERE id = ?', (doctor_id,))
        db.commit()
        add_system_log(f'Doctor deleted: {doctor[1]} (ID {doctor_id})')
        return redirect(url_for('doctors', success=f'Dr. {doctor[1]} deleted successfully.'))
    except sqlite3.IntegrityError:
        db.rollback()
        db.execute('UPDATE doctors SET is_active = 0 WHERE id = ?', (doctor_id,))
        db.commit()
        add_system_log(f'Doctor removed from active list: {doctor[1]} (ID {doctor_id})')
        return redirect(url_for(
            'doctors',
            success=f'Dr. {doctor[1]} deleted from the active Doctors list. Historical records were preserved.'
        ))
    
def services():
    if not isadmin() and not isuser():
        return redirect(url_for('login'))

    service_list = db.execute('''
        SELECT id, name, type, price, sample_type, test_category, unit, reference_ranges
        FROM services
        WHERE COALESCE(is_active, 1) = 1
        ORDER BY type, name
    ''').fetchall()

    is_admin = isadmin()
    message = request.args.get('message') or request.args.get('success')
    test_rows = [row for row in service_list if row[2] == 'test']

    return render_template(
        "services.html", services=service_list, admin=is_admin, message=message,
        test_count=len(test_rows), doctor_count=len(service_list) - len(test_rows),
        # Tests that still miss a sample type, category, unit or reference range.
        incomplete_count=sum(1 for row in test_rows if not all(str(row[i] or '').strip() for i in (4, 5, 6, 7))),
        categories=_service_categories(test_rows, 5),
    )


def _service_categories(rows, index):
    """Distinct test categories in A-Z order, ignoring case and stray spaces."""
    found = {}
    for row in rows:
        label = str(row[index] or '').strip()
        if label:
            found.setdefault(label.lower(), label)
    return [found[key] for key in sorted(found)]
    
def _render_service_form(template_name, **context):
    """Add / Edit Service page with existing test metadata as suggestions."""
    rows = db.execute('''
        SELECT sample_type, test_category, unit
        FROM services
        WHERE type = 'test' AND COALESCE(is_active, 1) = 1
    ''').fetchall()
    return render_template(
        template_name,
        sample_options=_service_categories(rows, 0),
        category_options=_service_categories(rows, 1),
        unit_options=_service_categories(rows, 2),
        **context,
    )


def add_service():
    if not (isadmin() or isuser()):
        return redirect(url_for('login'))

    if request.method == 'POST':
        name = request.form.get('name', '').strip()
        service_type = request.form.get('type')  # 'doctor' or 'test'
        price = request.form.get('price')
        sample_type = request.form.get('sample_type', '').strip()
        test_category = request.form.get('test_category', '').strip()
        unit = request.form.get('unit', '').strip()
        reference_ranges = request.form.get('reference_ranges', '').strip()

        # Validation
        if not name or not service_type or not price:
            return _render_service_form("add_new_service.html", error="All fields are required.")

        if service_type not in ['doctor', 'test']:
            return _render_service_form("add_new_service.html", error="Invalid service type.")

        if service_type == 'test' and not all((sample_type, test_category, unit, reference_ranges)):
            return _render_service_form("add_new_service.html", error="Test Name, Sample Type, Test Category, Unit, and Reference Ranges are required.")

        try:
            price = float(price)
            if not math.isfinite(price) or price < 0:
                return _render_service_form("add_new_service.html", error="Price must be positive.")
        except (TypeError, ValueError, OverflowError):
            return _render_service_form("add_new_service.html", error="Invalid price format.")

        #  Insert into DB
        db.execute('''
            INSERT INTO services (name, type, price, sample_type, test_category, unit, reference_ranges, is_active)
            VALUES (?, ?, ?, ?, ?, ?, ?, 1)
        ''', (
            name, service_type, price,
            sample_type if service_type == 'test' else None,
            test_category if service_type == 'test' else None,
            unit if service_type == 'test' else None,
            reference_ranges if service_type == 'test' else None,
        ))
        db.commit()

        return redirect(url_for('services', success="Service added successfully."))

    return _render_service_form("add_new_service.html")

def edit_service(service_id):
    if not (isadmin() or isuser()):
        return redirect(url_for('login'))

    service = db.execute(
        'SELECT id, name, type, price, sample_type, test_category, unit, reference_ranges FROM services WHERE id = ?',
        (service_id,)
    ).fetchone()

    if not service:
        return redirect(url_for('services', message="Service not found."))

    if request.method == 'POST':
        name = request.form.get('name', '').strip()
        service_type = request.form.get('type')
        price = request.form.get('price')
        sample_type = request.form.get('sample_type', '').strip()
        test_category = request.form.get('test_category', '').strip()
        unit = request.form.get('unit', '').strip()
        reference_ranges = request.form.get('reference_ranges', '').strip()

        if not name or not service_type or not price:
            return _render_service_form("edit_service.html", service=service, error="All fields are required.")

        if service_type not in ['doctor', 'test']:
            return _render_service_form("edit_service.html", service=service, error="Invalid service type.")

        if service_type == 'test' and not all((sample_type, test_category, unit, reference_ranges)):
            return _render_service_form("edit_service.html", service=service, error="All test information fields are required.")

        try:
            price = float(price)
            if not math.isfinite(price) or price < 0:
                return _render_service_form("edit_service.html", service=service, error="Price must be positive.")
        except ValueError:
            return _render_service_form("edit_service.html", service=service, error="Invalid price format.")

        db.execute(
            '''UPDATE services
               SET name = ?, type = ?, price = ?, sample_type = ?, test_category = ?, unit = ?, reference_ranges = ?
               WHERE id = ?''',
            (
                name, service_type, price,
                sample_type if service_type == 'test' else None,
                test_category if service_type == 'test' else None,
                unit if service_type == 'test' else None,
                reference_ranges if service_type == 'test' else None,
                service_id,
            )
        )
        db.commit()
        return redirect(url_for('services', message="Service updated successfully."))

    return _render_service_form("edit_service.html", service=service)

def delete_service(service_id):
    # Only admin can delete services
    if not isadmin():
        return redirect(url_for('dashboard'))

    service = db.execute('SELECT id, name FROM services WHERE id = ?', (service_id,)).fetchone()
    if not service:
        return redirect(url_for('services', message="Service not found."))

    try:
        db.execute('UPDATE services SET is_active = 0 WHERE id = ?', (service_id,))
        db.commit()
        return redirect(url_for('services', message=f'"{service[1]}" deleted successfully.'))
    except sqlite3.Error:
        db.rollback()
        return redirect(url_for('services', message="Could not delete the service. Please try again."))


def _to_positive_float(value, default=0):
    try:
        amount = float(value or default)
        return amount if math.isfinite(amount) and amount > 0 else 0
    except (TypeError, ValueError):
        return default


def next_daily_return_no(table, prefix):
    """Next PREFIX-<date>-NNN for a return table, serialized like test invoices.

    COUNT(*)+1 let two returns saved together compute the same unique number.
    """
    today_prefix = f"{prefix}-{current_invoice_date_code()}-"
    if connection.vendor == 'postgresql':
        with connection.cursor() as cursor:
            cursor.execute(f'LOCK TABLE {table} IN SHARE ROW EXCLUSIVE MODE')
    numbers = db.execute(f"SELECT return_no FROM {table} WHERE return_no LIKE ?", (today_prefix + '%',)).fetchall()
    sequence = max((int(row[0][len(today_prefix):]) for row in numbers
                    if row[0][len(today_prefix):].isdigit()), default=0) + 1
    return f"{today_prefix}{sequence:03d}"


def generate_test_invoice_no():
    today_prefix = f"TB-{current_invoice_date_code()}"
    if connection.vendor == 'postgresql':
        with connection.cursor() as cursor:
            cursor.execute('LOCK TABLE test_bills IN SHARE ROW EXCLUSIVE MODE')
    invoices = db.execute(
        "SELECT invoice_no FROM test_bills WHERE invoice_no LIKE ?",
        (f"{today_prefix}-%",)
    ).fetchall()
    sequence = max((int(row[0][len(today_prefix) + 1:]) for row in invoices
                    if row[0][len(today_prefix) + 1:].isdigit()), default=0) + 1
    return f"{today_prefix}-{sequence:03d}"


def get_recent_test_bills(bill_date, keyword=''):
    recent_query = '''
        SELECT tb.id, tb.invoice_no, p.name, p.phone, tb.total_amount, tb.due_amount, tb.created_at,
               COALESCE(p.source_patient_id, p.id) AS patient_uhid,
               (
                   SELECT COUNT(*)
                   FROM test_bills earlier_tb
                   WHERE date(earlier_tb.created_at) = date(tb.created_at)
                     AND (
                         datetime(earlier_tb.created_at) < datetime(tb.created_at)
                         OR (
                             datetime(earlier_tb.created_at) = datetime(tb.created_at)
                             AND earlier_tb.id <= tb.id
                         )
                     )
               ) AS daily_serial,
               tbr.return_no,
               CASE
                   WHEN tb.created_by = 'root_admin' THEN 'admin'
                   ELSE COALESCE(
                       (SELECT username FROM users WHERE CAST(users.id AS TEXT) = CAST(tb.created_by AS TEXT)),
                       (SELECT username FROM admins WHERE CAST(admins.id AS TEXT) = CAST(tb.created_by AS TEXT)),
                       NULLIF(tb.created_by, ''),
                       'Admin'
                   )
               END AS served_by,
               (SELECT original.invoice_no FROM test_bills original WHERE original.id = tb.parent_bill_id) AS parent_invoice_no
        FROM test_bills tb
        JOIN patients p ON p.id = tb.patient_id
        LEFT JOIN test_bill_returns tbr ON tbr.test_bill_id = tb.id
        WHERE date(tb.created_at) = ?
    '''
    recent_params = [bill_date]

    if keyword:
        recent_query += '''
            AND (
                tb.invoice_no LIKE ?
                OR p.name LIKE ?
                OR p.phone LIKE ?
                OR tb.doctor_name LIKE ?
                OR CAST(COALESCE((SELECT master.uhid_number FROM patients master WHERE master.id = COALESCE(p.source_patient_id, p.id)), COALESCE(p.source_patient_id, p.id)) AS TEXT) LIKE ?
                OR CAST(COALESCE(p.daily_patient_id, '') AS TEXT) LIKE ?
            )
        '''
        recent_params.extend([f'%{keyword}%', f'%{keyword}%', f'%{keyword}%', f'%{keyword}%', f'%{keyword}%', f'%{keyword}%'])

    recent_query += '''
        ORDER BY daily_serial ASC, datetime(tb.created_at) ASC, tb.id ASC
    '''

    return db.execute(recent_query, recent_params).fetchall()


@transaction.atomic
def test_billing():
    """Create hospital test bills for registered patients."""
    if not isadmin() and not isuser():
        return redirect(url_for('login'))

    add_to_bill = (request.form.get('add_to_bill') if request.method == 'POST'
                   else request.args.get('add_to_bill'))
    if add_to_bill is not None:
        from .additional_tests import additional_test_billing
        return additional_test_billing(add_to_bill)

    if request.method == 'POST':
        amounts = [request.form.get(key, '') for key in (
            'flat_discount_amount', 'percentage_discount_amount', 'received_amount')]
        amounts.extend(request.form.getlist('custom_test_price[]'))
        try:
            if any(not math.isfinite(float(value)) for value in amounts if value):
                raise ValueError
        except (TypeError, ValueError, OverflowError):
            return redirect(url_for('test_billing', message='Please enter valid finite amounts.'))
        patient_id = request.form.get('patient_id', '').strip()
        if not patient_id.isdigit():
            return redirect(url_for('test_billing', message='Please select a registered patient.'))

        patient = db.execute(
            'SELECT id, name FROM patients WHERE id = ?',
            (patient_id,)
        ).fetchone()
        if not patient:
            return redirect(url_for('test_billing', message='Selected patient was not found.'))

        referred_by = request.form.get('referred_by', '').strip()
        if not referred_by or len(referred_by) > 200:
            return redirect(url_for('test_billing', patient_id=patient_id,
                                    message='Reference is required. Please enter a reference name of up to 200 characters.'))

        selected_test_ids = []
        for test_id in request.form.getlist('test_ids'):
            if str(test_id).isdigit() and int(test_id) not in selected_test_ids:
                selected_test_ids.append(int(test_id))

        bill_items = []
        if selected_test_ids:
            placeholders = ','.join('?' for _ in selected_test_ids)
            service_rows = db.execute(
                f"SELECT id, name, price FROM services WHERE LOWER(type) = 'test' AND COALESCE(is_active, 1) = 1 AND id IN ({placeholders})",
                selected_test_ids
            ).fetchall()
            service_by_id = {row[0]: row for row in service_rows}
            for test_id in selected_test_ids:
                service = service_by_id.get(test_id)
                if service:
                    bill_items.append({
                        'service_id': service[0],
                        'test_name': service[1],
                        'price': float(service[2] or 0),
                    })

        custom_names = request.form.getlist('custom_test_name[]')
        custom_prices = request.form.getlist('custom_test_price[]')
        for name, price in zip(custom_names, custom_prices):
            clean_name = (name or '').strip()
            clean_price = _to_positive_float(price)
            if clean_name and clean_price:
                bill_items.append({
                    'service_id': None,
                    'test_name': clean_name,
                    'price': clean_price,
                })

        if not bill_items:
            return redirect(url_for('test_billing', message='Please select or add at least one test.'))

        subtotal = sum(item['price'] for item in bill_items)
        flat_discount_amount = _to_positive_float(request.form.get('flat_discount_amount'))
        percentage_discount_amount = min(_to_positive_float(request.form.get('percentage_discount_amount')), 100)
        discount_source = request.form.get('discount_source')
        if discount_source == 'percentage':
            discount_amount = subtotal * (percentage_discount_amount / 100)
        else:
            discount_amount = flat_discount_amount
        discount_amount = min(discount_amount, subtotal)
        total_amount = max(subtotal - discount_amount, 0)
        received_amount = _to_positive_float(request.form.get('received_amount'))
        due_amount = max(total_amount - received_amount, 0)
        change_amount = max(received_amount - total_amount, 0)

        invoice_no = generate_test_invoice_no()
        doctor_name = request.form.get('doctor_name', '').strip()
        sample_status = request.form.get('sample_status', '').strip() or 'Pending'
        delivery_time = request.form.get('delivery_time', '').strip()
        payment_method = request.form.get('payment_method', '').strip() or 'Cash'
        remarks = request.form.get('remarks', '').strip()

        try:
            bill_cursor = db.execute(
                '''
                INSERT INTO test_bills (
                    invoice_no, patient_id, doctor_name, referred_by, sample_status, delivery_time,
                    subtotal, discount_amount, total_amount, received_amount, due_amount, change_amount,
                    payment_method, remarks, created_by, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, datetime('now', '+6 hours'))
                ''',
                (
                    invoice_no, int(patient_id), doctor_name, referred_by, sample_status, delivery_time,
                    subtotal, discount_amount, total_amount, received_amount, due_amount, change_amount,
                    payment_method, remarks, get_current_actor()[2]
                )
            )
            test_bill_id = bill_cursor.lastrowid

            for item in bill_items:
                db.execute(
                    '''
                    INSERT INTO test_bill_items (test_bill_id, service_id, test_name, price)
                    VALUES (?, ?, ?, ?)
                    ''',
                    (test_bill_id, item['service_id'], item['test_name'], item['price'])
                )
                if item['service_id']:
                    db.execute(
                        '''
                        INSERT INTO test_orders (patient_id, service_id, test_date)
                        VALUES (?, ?, datetime('now', '+6 hours'))
                        ''',
                        (int(patient_id), item['service_id'])
                    )

            db.commit()
            add_log(int(patient_id), f"Test bill created: {invoice_no}")
            return redirect(url_for('test_bill_print', test_bill_id=test_bill_id))
        except sqlite3.Error:
            transaction.set_rollback(True)
            return redirect(url_for('test_billing', message='Test bill could not be saved. Please try again.'))

    keyword = request.args.get('keyword', '').strip()
    today_text = current_calendar_date_text()
    bill_date = request.args.get('bill_date', '').strip() or today_text
    try:
        datetime.strptime(bill_date, '%Y-%m-%d')
    except ValueError:
        bill_date = today_text

    recent_bills = get_recent_test_bills(bill_date, keyword)

    if request.args.get('partial') == 'day_bills':
        return render_template(
            'day_wise_pathology_bills.html',
            recent_bills=recent_bills,
            keyword=keyword,
            bill_date=bill_date,
            bill_date_label=format_date_display(bill_date),
            today_bill_date=today_text
        )

    patient_rows = db.execute(
        '''
        SELECT id, daily_patient_id, name, age, COALESCE(NULLIF(age_unit, ''), 'Y'),
               gender, phone, address, doctor_name, doctor_designation, referer_name,
               created_at, COALESCE(source_patient_id, id) AS patient_uhid,
               CASE WHEN date(created_at) = ? AND daily_patient_id IS NOT NULL
                    THEN 1 ELSE 0 END AS is_daily
        FROM patients
        ORDER BY is_daily DESC, datetime(created_at) DESC, id DESC
        ''',
        (bill_date,)
    ).fetchall()
    billed_patient_counts = dict(db.execute('''
        SELECT tb.patient_id, COUNT(*)
        FROM test_bills tb
        WHERE date(tb.created_at) = ?
          AND NOT EXISTS (SELECT 1 FROM test_bill_returns r WHERE r.test_bill_id = tb.id)
        GROUP BY tb.patient_id
    ''', (bill_date,)).fetchall())
    patient_due_amounts = dict(db.execute('''
        SELECT tb.patient_id, SUM(tb.due_amount)
        FROM test_bills tb
        WHERE tb.due_amount > 0
          AND NOT EXISTS (SELECT 1 FROM test_bill_returns r WHERE r.test_bill_id = tb.id)
        GROUP BY tb.patient_id
    ''').fetchall())
    selected_patient_id = request.args.get('patient_id', '').strip()
    patients = [
        {
            'id': row[0],
            'daily_patient_id': row[1],
            'name': row[2],
            'age': row[3],
            'age_unit': row[4],
            'gender': row[5],
            'phone': row[6],
            'address': row[7],
            'doctor_name': row[8] or '',
            'doctor_designation': row[9] or '',
            'referer_name': row[10] or '',
            'created_at': row[11],
            'patient_uhid': row[12],
            'is_daily': bool(row[13]),
            'bill_count': billed_patient_counts.get(row[0], 0),
            'due_amount': float(patient_due_amounts.get(row[0], 0)),
        }
        for row in patient_rows
    ]

    test_rows = db.execute(
        '''
        SELECT id, name, price
        FROM services
        WHERE LOWER(type) = 'test' AND COALESCE(is_active, 1) = 1
        ORDER BY name ASC
        '''
    ).fetchall()
    tests = [{'id': row[0], 'name': row[1], 'price': float(row[2] or 0)} for row in test_rows]
    from .prescription_billing import PRESCRIPTION_BILLING_REFERENCE
    billing_reference_presets = ['Self', PRESCRIPTION_BILLING_REFERENCE, 'MD', 'Sabuj']
    billing_references = set(billing_reference_presets)
    billing_references.update(patient['referer_name'].strip() for patient in patients if patient['referer_name'].strip())
    billing_references.update(
        row[0].strip() for row in db.execute(
            "SELECT DISTINCT referred_by FROM test_bills WHERE referred_by IS NOT NULL AND TRIM(referred_by) <> ''"
        ).fetchall()
    )

    return render_template(
        'test_billing.html',
        patients=patients,
        tests=tests,
        billing_references=sorted(billing_references, key=str.casefold),
        billing_reference_presets=billing_reference_presets,
        recent_bills=recent_bills,
        keyword=keyword,
        bill_date=bill_date,
        bill_date_label=format_date_display(bill_date),
        today_bill_date=today_text,
        selected_patient_id=selected_patient_id,
        message=request.args.get('message')
    )


def patient_prescribed_tests(patient_id):
    """Load doctor-ordered tests from drafts or saved prescriptions across visits."""
    if not isadmin() and not isuser():
        return jsonify({'success': False, 'error': 'Please sign in again.'}), 401
    from .models import Patient
    from .prescription_billing import prescribed_tests_for_patient
    patient = Patient.objects.filter(pk=patient_id).first()
    if not patient:
        return jsonify({'success': False, 'error': 'Patient was not found.'}), 404
    return jsonify(prescribed_tests_for_patient(patient))


def test_bill_details(test_bill_id):
    """Return patient, selected tests, and prices for the pathology bill modal."""
    if not isadmin() and not isuser():
        return jsonify({'success': False, 'error': 'Please sign in again.'}), 401

    bill = db.execute(
        '''
        SELECT
            tb.id, tb.invoice_no, tb.created_at, tb.doctor_name, tb.referred_by,
            tb.sample_status, tb.subtotal, tb.discount_amount, tb.total_amount,
            tb.received_amount, tb.due_amount, tb.payment_method, tb.remarks,
            p.name, p.phone, p.age, COALESCE(NULLIF(p.age_unit, ''), 'Y'), p.gender,
            COALESCE(p.source_patient_id, p.id) AS patient_uhid,
            CASE
                WHEN tb.created_by = 'root_admin' THEN 'admin'
                ELSE COALESCE(
                    (SELECT username FROM users WHERE CAST(users.id AS TEXT) = CAST(tb.created_by AS TEXT)),
                    (SELECT username FROM admins WHERE CAST(admins.id AS TEXT) = CAST(tb.created_by AS TEXT)),
                    NULLIF(tb.created_by, ''),
                    'Admin'
                )
            END AS served_by,
               (SELECT original.invoice_no FROM test_bills original WHERE original.id = tb.parent_bill_id) AS parent_invoice_no
        FROM test_bills tb
        JOIN patients p ON p.id = tb.patient_id
        WHERE tb.id = ?
        ''',
        (test_bill_id,)
    ).fetchone()
    if not bill:
        return jsonify({'success': False, 'error': 'Pathology bill was not found.'}), 404

    item_rows = db.execute(
        '''
        SELECT test_name, price
        FROM test_bill_items
        WHERE test_bill_id = ?
        ORDER BY id ASC
        ''',
        (test_bill_id,)
    ).fetchall()

    return jsonify({
        'success': True,
        'bill': {
            'id': bill[0],
            'invoice_no': bill[1],
            'created_at': bill[2],
            'bill_date': format_date_display(bill[2]),
            'doctor_name': bill[3] or 'Not assigned',
            'referred_by': bill[4] or 'Self',
            'sample_status': bill[5] or 'Pending',
            'subtotal': float(bill[6] or 0),
            'discount': float(bill[7] or 0),
            'total': float(bill[8] or 0),
            'received': float(bill[9] or 0),
            'due': float(bill[10] or 0),
            'payment_method': bill[11] or 'Cash',
            'remarks': bill[12] or '',
            'patient_name': bill[13],
            'phone': bill[14] or '-',
            'age': bill[15],
            'age_unit': bill[16],
            'gender': bill[17] or '-',
            'patient_uhid': bill[18], 'uhid_display': format_uhid(bill[18]),
            'served_by': bill[19] or 'Admin',
            'parent_invoice_no': bill[20],
        },
        'items': [
            {'name': row[0], 'price': float(row[1] or 0)}
            for row in item_rows
        ]
    })


def test_bill_print(test_bill_id):
    """Print one professional test bill invoice."""
    if not isadmin() and not isuser():
        return redirect(url_for('login'))

    bill = db.execute(
        '''
        SELECT tb.id, tb.invoice_no, tb.doctor_name, tb.referred_by, tb.sample_status,
               tb.delivery_time, tb.subtotal, tb.discount_amount, tb.total_amount,
               tb.received_amount, tb.due_amount, tb.change_amount, tb.payment_method,
               tb.remarks, tb.created_at,
               p.name, p.age, COALESCE(NULLIF(p.age_unit, ''), 'Y'), p.gender, p.phone,
               p.address, p.daily_patient_id, COALESCE(p.source_patient_id, p.id) AS patient_uhid,
               CASE
                   WHEN tb.created_by = 'root_admin' THEN 'admin'
                   ELSE COALESCE(
                       (SELECT username FROM users WHERE CAST(users.id AS TEXT) = CAST(tb.created_by AS TEXT)),
                       (SELECT username FROM admins WHERE CAST(admins.id AS TEXT) = CAST(tb.created_by AS TEXT)),
                       NULLIF(tb.created_by, ''),
                       'Admin'
                   )
               END AS served_by
        FROM test_bills tb
        JOIN patients p ON p.id = tb.patient_id
        WHERE tb.id = ?
        ''',
        (test_bill_id,)
    ).fetchone()
    if not bill:
        return redirect(url_for('test_billing', message='Test bill not found.'))

    items = db.execute(
        '''
        SELECT test_name, price
        FROM test_bill_items
        WHERE test_bill_id = ?
        ORDER BY id ASC
        ''',
        (test_bill_id,)
    ).fetchall()

    settlement_receipt = None
    if request.args.get('return_to') == 'due' or request.args.get('settlement_id'):
        from .models import DueSettlement
        from .transaction_workspace import money
        from django.db.models import Sum

        settlements = DueSettlement.objects.filter(source='pathology', source_id=test_bill_id)
        settlement_id = request.args.get('settlement_id', '')
        if settlement_id:
            try:
                settlement = settlements.filter(pk=int(settlement_id)).first()
            except (ValueError, OverflowError):
                settlement = None
        else:
            settlement = settlements.order_by('-pk').first()
        if not settlement:
            return redirect(url_for('test_due_collection', message='Due collection receipt not found.'))

        # Roll back later settlements when reprinting a particular collection.
        later = settlements.filter(pk__gt=settlement.pk).aggregate(
            collected=Sum('collection_amount'), discount=Sum('discount_amount'))
        total_paid = money(bill[9]) - money(later['collected'])
        settlement_receipt = {
            'total_amount': money(bill[6]),
            'discount': money(bill[7]) - money(later['discount']),
            'net_amount': money(bill[8]) + money(later['discount']),
            'previous_paid': total_paid - settlement.collection_amount,
            'previous_due': settlement.previous_due,
            'due_discount': settlement.discount_amount,
            'collected': settlement.collection_amount,
            'total_paid': total_paid,
            'remaining_due': settlement.remaining_due,
            'payment_method': settlement.payment_method,
        }

    from .models import TestBill
    from .additional_tests import active_family
    saved_bill = TestBill.objects.select_related('parent_bill').get(pk=test_bill_id)
    linked_bills = list(active_family(saved_bill.parent_bill_id or saved_bill.pk).order_by('id'))
    return render_template(
        'test_bill_print.html',
        parent_invoice=saved_bill.parent_bill.invoice_no if saved_bill.parent_bill_id else None,
        linked_bills=linked_bills,
        combined_due=sum(item.due_amount for item in linked_bills),
        can_add_tests=any(item.pk == saved_bill.pk for item in linked_bills),
        settlement_receipt=settlement_receipt,
        bill=bill,
        items=items,
        patient_uhid=bill[22] or bill[0],
        total_in_words=amount_to_words(settlement_receipt['net_amount'] if settlement_receipt else bill[8]),
        prepared_by=bill[23],
        return_url=(
            url_for('test_due_collection')
            if settlement_receipt
            else url_for('test_billing')
        )
    )


@transaction.atomic
def test_return():
    """Return a pathology bill and keep an auditable refund record."""
    if not (isadmin() or isuser()):
        return redirect(url_for('login'))

    query = request.args.get('q', '').strip()
    selected_bill_id = request.args.get('bill_id', '').strip()
    message = request.args.get('message', '').strip()
    success = request.args.get('success', '').strip()

    if request.method == 'POST':
        test_bill_id = request.form.get('test_bill_id', '').strip()
        reason = request.form.get('reason', '').strip()
        try:
            test_bill_id_value = int(test_bill_id)
            refund_amount = float(request.form.get('refund_amount') or 0)
            if not math.isfinite(refund_amount) or refund_amount < 0:
                raise ValueError
        except (TypeError, ValueError):
            return redirect(url_for('test_return', message='Please select a valid pathology bill and refund amount.'))

        from .models import TestBill
        TestBill.objects.select_for_update().filter(pk=test_bill_id_value).first()

        bill = db.execute(
            '''
            SELECT
                tb.id,
                tb.invoice_no,
                tb.patient_id,
                tb.subtotal,
                tb.discount_amount,
                tb.total_amount,
                tb.received_amount,
                tb.due_amount,
                p.name,
                p.phone,
                COALESCE(p.source_patient_id, p.id) AS patient_uhid,
                p.daily_patient_id
            FROM test_bills tb
            JOIN patients p ON p.id = tb.patient_id
            WHERE tb.id = ?
            ''',
            (test_bill_id_value,)
        ).fetchone()
        if not bill:
            return redirect(url_for('test_return', message='Pathology bill not found.'))

        existing_return = db.execute(
            'SELECT return_no FROM test_bill_returns WHERE test_bill_id = ?',
            (test_bill_id_value,)
        ).fetchone()
        if existing_return:
            return redirect(url_for(
                'test_return',
                bill_id=test_bill_id_value,
                message=f'This pathology bill is already returned on {existing_return[0]}.'
            ))

        paid_amount = min(float(bill[6] or 0), float(bill[5] or 0))
        refund_amount = min(refund_amount, paid_amount)
        return_date = current_calendar_date_text()
        created_at = current_timestamp_text()
        return_no = next_daily_return_no('test_bill_returns', 'TR')

        try:
            db.execute(
                '''
                INSERT INTO test_bill_returns (
                    return_no, test_bill_id, invoice_no, patient_id, patient_uhid,
                    ticket_no, patient_name, phone, original_subtotal,
                    original_discount_amount, original_total_amount, original_received_amount,
                    original_due_amount, refund_amount, reason, return_date, created_by, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ''',
                (
                    return_no,
                    bill[0],
                    bill[1],
                    bill[2],
                    bill[10],
                    bill[11],
                    bill[8],
                    bill[9],
                    float(bill[3] or 0),
                    float(bill[4] or 0),
                    float(bill[5] or 0),
                    float(bill[6] or 0),
                    float(bill[7] or 0),
                    refund_amount,
                    reason,
                    return_date,
                    str(session.get('user_id')),
                    created_at,
                )
            )
            db.execute(
                '''
                UPDATE test_bills
                SET subtotal = 0,
                    discount_amount = 0,
                    total_amount = 0,
                    received_amount = 0,
                    due_amount = 0,
                    change_amount = 0,
                    sample_status = 'Returned',
                    remarks = CASE
                        WHEN remarks IS NULL OR remarks = '' THEN ?
                        ELSE remarks || ' | ' || ?
                    END
                WHERE id = ?
                ''',
                (f'Returned on {return_no}', f'Returned on {return_no}', test_bill_id_value)
            )
            db.commit()
            add_log(int(bill[2]), f"Pathology bill returned: {bill[1]} ({return_no})")
            return redirect(url_for('test_return', bill_id=test_bill_id_value, success=f'{return_no} saved successfully.'))
        except sqlite3.IntegrityError:
            transaction.set_rollback(True)
            return redirect(url_for('test_return', bill_id=test_bill_id_value, message='This pathology bill return is already saved.'))
        except sqlite3.Error:
            transaction.set_rollback(True)
            return redirect(url_for('test_return', bill_id=test_bill_id_value, message='Could not save this pathology return. Please try again.'))

    selected_bill = None
    selected_items = []
    if selected_bill_id.isdigit() or query:
        if selected_bill_id.isdigit():
            bill_where = 'tb.id = ?'
            bill_params = [int(selected_bill_id)]
        else:
            bill_where = '''
                tb.invoice_no = ?
                OR CAST(tb.id AS TEXT) = ?
                OR p.phone = ?
                OR p.name LIKE ?
                OR CAST(COALESCE((SELECT master.uhid_number FROM patients master WHERE master.id = COALESCE(p.source_patient_id, p.id)), COALESCE(p.source_patient_id, p.id)) AS TEXT) = ?
                OR CAST(COALESCE(p.daily_patient_id, '') AS TEXT) = ?
            '''
            bill_params = [query, query, query, f'%{query}%', query, query]

        selected_bill = db.execute(
            f'''
            SELECT
                tb.id,
                tb.invoice_no,
                tb.patient_id,
                tb.subtotal,
                tb.discount_amount,
                tb.total_amount,
                tb.received_amount,
                tb.due_amount,
                tb.sample_status,
                tb.created_at,
                p.name,
                p.phone,
                p.address,
                COALESCE(p.source_patient_id, p.id) AS patient_uhid,
                p.daily_patient_id,
                tbr.return_no,
                tbr.refund_amount,
                tbr.reason,
                tbr.created_at,
                tbr.original_total_amount,
                tbr.original_due_amount,
                tbr.original_received_amount
            FROM test_bills tb
            JOIN patients p ON p.id = tb.patient_id
            LEFT JOIN test_bill_returns tbr ON tbr.test_bill_id = tb.id
            WHERE {bill_where}
            ORDER BY datetime(tb.created_at) DESC, tb.id DESC
            LIMIT 1
            ''',
            bill_params
        ).fetchone()

        if selected_bill:
            selected_items = db.execute(
                '''
                SELECT test_name, price
                FROM test_bill_items
                WHERE test_bill_id = ?
                ORDER BY id ASC
                ''',
                (selected_bill[0],)
            ).fetchall()
        else:
            message = message or 'No pathology bill found.'

    recent_returns = db.execute(
        '''
        SELECT return_no, invoice_no, patient_name, refund_amount, return_date, created_at
        FROM test_bill_returns
        ORDER BY datetime(created_at) DESC, id DESC
        LIMIT 12
        '''
    ).fetchall()

    return render_template(
        'test_return.html',
        query=query,
        selected_bill=selected_bill,
        selected_items=selected_items,
        recent_returns=recent_returns,
        message=message,
        success=success,
        admin=isadmin(),
    )


def test_due_details(test_bill_id):
    """Return complete pathology due information for the collection modal."""
    if not isadmin() and not isuser():
        return jsonify({'success': False, 'error': 'Please sign in again.'}), 401

    bill = db.execute(
        '''
        SELECT tb.id, tb.invoice_no, tb.subtotal, tb.discount_amount, tb.total_amount,
               tb.received_amount, tb.due_amount, tb.payment_method, tb.created_at,
               tb.doctor_name, tb.referred_by, tb.remarks, p.name, p.phone, p.age,
               COALESCE(NULLIF(p.age_unit, ''), 'Y'), p.gender,
               COALESCE(p.source_patient_id, p.id) AS patient_uhid,
               p.daily_patient_id
        FROM test_bills tb
        JOIN patients p ON p.id = tb.patient_id
        WHERE tb.id = ?
        ''',
        (test_bill_id,)
    ).fetchone()
    if not bill:
        return jsonify({'success': False, 'error': 'Pathology bill was not found.'}), 404
    if float(bill[6] or 0) <= 0:
        return jsonify({'success': False, 'error': 'This pathology bill has no pending due.'}), 409

    item_rows = db.execute(
        '''SELECT test_name, price FROM test_bill_items
           WHERE test_bill_id = ? ORDER BY id ASC''',
        (test_bill_id,)
    ).fetchall()
    return jsonify({
        'success': True,
        'bill': {
            'id': bill[0],
            'invoice_no': bill[1],
            'subtotal': float(bill[2] or 0),
            'discount': float(bill[3] or 0),
            'total': float(bill[4] or 0),
            'received': float(bill[5] or 0),
            'due': float(bill[6] or 0),
            'payment_method': bill[7] or 'Cash',
            'bill_date': format_date_display(bill[8]),
            'doctor_name': bill[9] or 'Not assigned',
            'referred_by': bill[10] or 'Self',
            'remarks': bill[11] or '',
            'patient_name': bill[12],
            'phone': bill[13] or '-',
            'age': bill[14],
            'age_unit': bill[15],
            'gender': bill[16] or '-',
            'patient_uhid': format_uhid(bill[17]),
            'ticket_no': bill[18] or '-',
            'collect_url': url_for('collect_test_due', test_bill_id=test_bill_id),
        },
        'items': [{'name': row[0], 'price': float(row[1] or 0)} for row in item_rows],
    })


def collect_test_due(test_bill_id):
    from .transaction_workspace import collect_due
    return collect_due('pathology', test_bill_id)


def test_due_collection():
    """Focused pathology due collection desk."""
    if not isadmin() and not isuser():
        return redirect(url_for('login'))

    keyword = request.args.get('keyword', '').strip()
    sort = request.args.get('sort', 'newest')
    sort_options = {
        'newest': 'datetime(tb.created_at) DESC, tb.id DESC',
        'oldest': 'datetime(tb.created_at) ASC, tb.id ASC',
        'highest': 'tb.due_amount DESC, datetime(tb.created_at) DESC',
        'patient': 'p.name COLLATE NOCASE ASC, datetime(tb.created_at) DESC',
    }
    order_clause = sort_options.get(sort, sort_options['newest'])

    where_clauses = ['tb.due_amount > 0']
    params = []
    if keyword:
        like_keyword = f'%{keyword}%'
        where_clauses.append(
            '''
            (
                tb.invoice_no LIKE ?
                OR p.name LIKE ?
                OR p.phone LIKE ?
                OR tb.doctor_name LIKE ?
                OR EXISTS (
                    SELECT 1
                    FROM test_bill_items tbi_search
                    WHERE tbi_search.test_bill_id = tb.id
                      AND tbi_search.test_name LIKE ?
                )
            )
            '''
        )
        params.extend([like_keyword, like_keyword, like_keyword, like_keyword, like_keyword])

    where_sql = ' AND '.join(where_clauses)
    due_rows = db.execute(
        f'''
        SELECT
            tb.id,
            tb.invoice_no,
            tb.total_amount,
            tb.received_amount,
            tb.due_amount,
            tb.payment_method,
            tb.created_at,
            p.name,
            p.phone,
            COALESCE(p.source_patient_id, p.id) AS patient_uhid,
            p.daily_patient_id,
            tb.doctor_name,
            GROUP_CONCAT(tbi.test_name, ', ') AS test_names
        FROM test_bills tb
        JOIN patients p ON p.id = tb.patient_id
        LEFT JOIN test_bill_items tbi ON tbi.test_bill_id = tb.id
        WHERE {where_sql}
        GROUP BY tb.id, p.id
        ORDER BY {order_clause}
        LIMIT 120
        ''',
        params
    ).fetchall()

    due_bills = [
        {
            'id': row[0],
            'invoice_no': row[1],
            'total_amount': float(row[2] or 0),
            'received_amount': float(row[3] or 0),
            'due_amount': float(row[4] or 0),
            'payment_method': row[5] or 'Cash',
            'created_at': row[6],
            'patient_name': row[7],
            'phone': row[8],
            'patient_uhid': row[9],
            'daily_patient_id': row[10],
            'doctor_name': row[11] or 'Not assigned',
            'test_names': row[12] or 'No test items found',
        }
        for row in due_rows
    ]

    summary_row = db.execute(
        '''
        SELECT
            COUNT(*),
            COALESCE(SUM(due_amount), 0),
            COALESCE(SUM(CASE WHEN received_amount > 0 THEN 1 ELSE 0 END), 0),
            MIN(created_at)
        FROM test_bills
        WHERE due_amount > 0
        '''
    ).fetchone()
    today_due = db.execute(
        '''
        SELECT COALESCE(SUM(due_amount), 0)
        FROM test_bills
        WHERE due_amount > 0
          AND date(created_at) = ?
        ''',
        (current_calendar_date_text(),)
    ).fetchone()[0]

    summary = {
        'pending_count': int(summary_row[0] or 0),
        'total_due': float(summary_row[1] or 0),
        'partial_count': int(summary_row[2] or 0),
        'oldest_due_date': summary_row[3],
        'today_due': float(today_due or 0),
    }

    return render_template(
        'test_due_collection.html',
        due_bills=due_bills,
        summary=summary,
        keyword=keyword,
        sort=sort,
        message=request.args.get('message')
    )


def tests():
    # Only logged-in users (admin or user)
    if not isadmin() and not isuser():
        return redirect(url_for('login'))

    from .service_test_catalog import available_test_rows
    test_list = available_test_rows()

    is_admin = isadmin()
    prices = [float(row[2] or 0) for row in test_list]

    return render_template(
        "tests.html", tests=test_list, admin=is_admin,
        categories=_service_categories(test_list, 4),
        average_price=sum(prices) / len(prices) if prices else 0,
        lowest_price=min(prices) if prices else 0,
        highest_price=max(prices) if prices else 0,
    )
