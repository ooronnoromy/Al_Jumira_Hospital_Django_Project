"""Canonical hospital navigation and active parent pages."""

SIDEBAR_ITEMS = (
    ('dashboard', 'dashboard', 'Dashboard', 'fa-house'),
    ('patients_registration', 'patients_registration', 'Register Patient', 'fa-user-plus'),
    ('accounts', 'due_collection_hub', 'Accounts & Receivables', 'fa-circle-dollar-to-slot'),
    ('patient_reports', 'patient_reports', 'Reports', 'fa-chart-column'),
    ('duty_management', 'duty_management', 'Doctor & Nurse Duty', 'fa-user-nurse'),
    ('admissions', 'admissions', 'Admission', 'fa-bed'),
    ('doctor_prescription', 'doctor_prescription', 'Prescription', 'fa-prescription-bottle-medical'),
    ('pathology_dashboard', 'pathology_dashboard', 'Pathology', 'fa-microscope'),
    ('sample_collect', 'sample_collect', 'Sample Collect', 'fa-vial'),
    ('test_billing', 'test_billing', 'Test', 'fa-flask'),
    ('doctors', 'doctors', 'Doctors', 'fa-user-doctor'),
    ('inpatient_dashboard', 'inpatient_dashboard', 'Admitted Patients', 'fa-hospital-user'),
    ('patients_serial', 'patients_serial', 'Patients Serial', 'fa-tv'),
    ('medicine_sales', 'medicine_sales', 'Medicine Sales', 'fa-pills'),
    ('medicine_stock_dashboard', 'medicine_stock_dashboard', 'Medicine Stock', 'fa-boxes-stacked'),
    ('tests', 'tests', 'View Tests', 'fa-vials'),
)

PARENT_PAGES = {
    'patients_info': 'patients_registration',
    'edit_patient_profile': 'patients_registration',
    'discharge_bill': 'admissions',
    'discharge_patients_list': 'admissions',
    'discharge_due_collection': 'due_collection_hub',
    'doctor_fee_due_collection': 'due_collection_hub',
    'test_due_collection': 'due_collection_hub',
    'test_return': 'test_billing',
    'doctor_prescription_list': 'doctor_prescription',
    'saved_doctor_prescription': 'doctor_prescription',
    'add_doctor': 'doctors',
    'edit_doctor': 'doctors',
    'medicine_return': 'medicine_sales',
    'medicine_sales_list': 'medicine_sales',
    'medicine_stock_movements': 'medicine_stock_dashboard',
    'medicine_monthly_report': 'medicine_stock_dashboard',
    'inpatient_patient_workspace': 'inpatient_dashboard',
    'duty_management_dashboard': 'duty_management',
}


def active_endpoint():
    from .compat import request
    return PARENT_PAGES.get(request.endpoint, request.endpoint)


def patient_area():
    from .compat import request
    return request.endpoint in ('patients_registration', 'patients_info', 'edit_patient_profile')


def accounts_area():
    from .compat import request
    return request.endpoint in (
        'accounts_dashboard', 'collection_history', 'due_collection_hub',
        'doctor_fee_due_collection', 'discharge_due_collection',
        'test_due_collection', 'due', 'daily_expenses', 'all_transation', 'hr_reports',
    )


def embedded_content():
    from .compat import get_current_request
    request = get_current_request()
    return request.GET.get('_workspace') == 'content' or request.headers.get('Sec-Fetch-Dest') == 'iframe'
