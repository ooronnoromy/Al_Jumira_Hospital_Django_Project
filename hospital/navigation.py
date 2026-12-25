"""Canonical hospital navigation and active parent pages."""
import re
from functools import lru_cache

from django.urls import NoReverseMatch, reverse

# (category name, page categories of extra staff pages shown under it, links: key, endpoint, label, icon)
SIDEBAR_GROUPS = (
    ('Main', ('General',), (
        ('dashboard', 'dashboard', 'Dashboard', 'fa-house'),
    )),
    ('Patients', ('Patients',), (
        ('patients_registration', 'patients_registration', 'Register Patient', 'fa-user-plus'),
        ('patients_serial', 'patients_serial', 'Patients Serial', 'fa-tv'),
    )),
    ('Pathology', ('Pathology & Tests',), (
        ('test_billing', 'test_billing', 'Pathology Test', 'fa-flask'),
        ('sample_collect', 'sample_collect', 'Sample Collect', 'fa-vial'),
        ('pathology_dashboard', 'pathology_dashboard', 'Pathology', 'fa-microscope'),
        ('patient_reports', 'patient_reports', 'Pathology Reports', 'fa-chart-column'),
        ('tests', 'tests', 'View Tests', 'fa-vials'),
    )),
    ('Admission', ('Admission',), (
        ('admissions', 'admissions', 'Admission', 'fa-bed'),
        ('inpatient_dashboard', 'inpatient_dashboard', 'Admitted Patients', 'fa-hospital-user'),
        ('bed_board', 'bed_board', 'Bed Board', 'fa-bed'),
    )),
    ('Doctors & Care', ('Doctors & Duty',), (
        ('doctor_prescription', 'prescription_dashboard', 'Prescription', 'fa-prescription-bottle-medical'),
        ('doctors', 'doctors', 'Doctors', 'fa-user-doctor'),
        ('duty_management', 'duty_management', 'Doctor & Nurse Duty', 'fa-user-nurse'),
        ('certificates', 'certificates', 'Certificates', 'fa-file-signature'),
    )),
    ('Medicine & Accounts', ('Medicine', 'Accounts'), (
        ('medicine', 'medicine_dashboard', 'Medicine sales', 'fa-pills'),
        ('accounts', 'due_collection_hub', 'Accounts & Receivables', 'fa-circle-dollar-to-slot'),
    )),
    ('HR & Payroll', ('HR & Payroll',), ()),
    ('System', ('Services',), ()),
)

# Administrators only, so no grant is checked here. Each link carries ?workspace=administration.
ADMINISTRATION_GROUPS = (
    ('Reports & Money', (
        ('owner_dashboard', 'Owner Dashboard', 'fa-chart-line'),
        ('daily_closing', 'Daily Closing', 'fa-cash-register'),
        ('refund_approvals', 'Refund Approvals', 'fa-hand-holding-dollar'),
        ('service_usage_report', 'Service Usage', 'fa-chart-column'),
    )),
    ('Staff & Access', (
        ('registered_users', 'Accounts & Permissions', 'fa-users-gear'),
        ('register', 'Add Account', 'fa-user-plus'),
        ('logs', 'Activity Logs', 'fa-clock-rotate-left'),
    )),
    ('HR & Payroll', (
        ('hr_dashboard', 'HR Dashboard', 'fa-people-group'),
        ('employee_details', 'Employee Details', 'fa-id-card'),
        ('hr_attendance', 'Attendance', 'fa-user-check'),
        ('hr_device_dashboard', 'Device Dashboard', 'fa-gauge-high'),
        ('hr_devices', 'Attendance Devices', 'fa-fingerprint'),
        ('hr_roster', 'Shift Roster', 'fa-calendar-week'),
        ('hr_leave', 'Leave', 'fa-calendar-minus'),
        ('hr_payroll', 'Payroll', 'fa-money-check-dollar'),
        ('hr_loans', 'Loans & Advances', 'fa-hand-holding-dollar'),
        ('hr_provident_fund', 'Provident Fund', 'fa-piggy-bank'),
        ('hr_settlements', 'Final Settlement', 'fa-handshake'),
        ('hr_pay_reports', 'Payroll Reports', 'fa-file-lines'),
        ('hr_salaries', 'Salary Setup', 'fa-money-bill-wave'),
        ('hr_documents', 'Staff Documents', 'fa-folder-open'),
        ('hr_setup', 'Shifts & Leave Rules', 'fa-sliders'),
    )),
    ('Doctors & Services', (
        ('doctors', 'Manage Doctors', 'fa-user-doctor'),
        ('duty_management_dashboard', 'Duty Management', 'fa-calendar-check'),
        ('services', 'Hospital Services', 'fa-stethoscope'),
        ('add_service', 'Add Service', 'fa-circle-plus'),
    )),
    ('Patients & Display', (
        ('follow_up_dashboard', 'Patient Follow Up', 'fa-clipboard-check'),
        ('hospital_advertisement', 'Hospital Advertisements', 'fa-images'),
    )),
    ('Settings', (
        ('notification_settings', 'Notification Settings', 'fa-bell'),
        ('pathology_print_settings', 'Pathology Print Settings', 'fa-file-signature'),
    )),
)

PARENT_PAGES = {
    'certificate_detail': 'certificates',
    'certificate_demo': 'certificates',
    'certificate_print': 'certificates',
    'pathology_print_settings': 'admin_portal',
    'notification_settings': 'admin_portal',
    'refund_approvals': 'admin_portal',
    'service_usage_report': 'admin_portal',
    'owner_dashboard': 'admin_portal',
    'daily_closing': 'admin_portal',
    'ui_kit': 'admin_portal',
    'bed_setup': 'bed_board',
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


def sidebar_groups():
    """The hospital sidebar for this account: [(category, links)], without empty categories."""
    from .compat import request, session
    from .legacy_views import PAGE_OPTIONS, can_access_page
    current, primary_active = active_endpoint(), False
    primary_keys = {item[0] for _, _, items in SIDEBAR_GROUPS for item in items}
    groups = []
    for name, categories, items in SIDEBAR_GROUPS:
        links = []
        for key, endpoint, label, icon in items:
            if not can_access_page(key):
                continue
            if key == 'accounts' and not can_access_page('due_collection'):
                endpoint = 'accounts_dashboard'
            primary_active = primary_active or current == endpoint
            links.append({'endpoint': endpoint, 'label': label, 'icon': f'fas {icon}', 'active': current == endpoint, 'top': False})
        groups.append((name, categories, links))
    if session.get('role') == 'user':
        # Granted pages without a sidebar link of their own, under the category of their grant.
        for page in PAGE_OPTIONS:
            if (page['key'] in primary_keys or page['key'] in ('daily_expenses', 'due_collection') or not page['endpoint']
                    or not page.get('nav', True) or page.get('admin_only', False) or not can_access_page(page['key'])):
                continue
            links = next((links for _, categories, links in groups if page.get('category') in categories), groups[-1][2])
            links.append({'endpoint': page['endpoint'], 'label': page['label'], 'icon': page['icon'],
                          'active': not primary_active and request.endpoint == page['endpoint'], 'top': False})
    if session.get('role') == 'admin':
        groups[-1][2].append({'endpoint': 'admin_portal', 'label': 'Administration', 'icon': 'fas fa-sliders',
                              'active': current == 'admin_portal', 'top': True})
    return [(name, links) for name, _, links in groups if links]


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


MEDICINE_ITEMS = (
    ('medicine_stock_dashboard', 'medicine_stock_dashboard', 'Stock', 'fa-boxes-stacked', 'Manage medicine stock and review inventory movements.'),
    ('medicine_sales', 'medicine_sales', 'Sales', 'fa-cash-register', 'Create a medicine sale and print the customer invoice.'),
    ('medicine_sales_list', 'medicine_sales_list', 'Sales List', 'fa-calendar-days', 'Find daily sales and open saved invoices.'),
    ('medicine_monthly_report', 'medicine_monthly_report', 'Monthly Report', 'fa-chart-column', 'Review monthly sales, collections, and outstanding balances.'),
    ('medicine_return', 'medicine_return', 'Medi Return', 'fa-rotate-left', 'Return sold medicines and review customer refunds.'),
    ('medicine_payments', 'medicine_payments', 'Payments', 'fa-money-check-dollar', 'Manage medicine supplier accounts and payments.'),
)


def medicine_area():
    from .compat import request
    return request.endpoint in ('medicine_dashboard', 'medicine_stock_movements', 'medicine_supplier_statement') or any(
        request.endpoint == item[1] for item in MEDICINE_ITEMS
    )


def embedded_content():
    from .compat import get_current_request
    request = get_current_request()
    return request.GET.get('_workspace') == 'content' or request.headers.get('Sec-Fetch-Dest') == 'iframe'


# ---------------------------------------------------------------------------
# Workspace shell for direct loads and reloads
#
# Sidebar links open pages inside the shell's content frame (workspace-sidebar.js).
# A reload used to render the same page standalone at full window width, so its
# responsive layout and top bar changed. For a browser's top-level GET we now send
# the same shell, which then loads the page in its frame, exactly like a sidebar click.
# These rules mirror `accepts()` / `isDashboard()` in static/workspace-sidebar.js.
# ---------------------------------------------------------------------------
_SHELL_DASHBOARD = re.compile(r'(?:^|/)dashboard/?$')
_SHELL_DISPLAYS = re.compile(r'(?:^|/)(?:patients-serial|hospital-advertisement)/?$')
# Full-window pages draw their own app bar instead of the sidebar (ownsWindow() in the JS).
_SHELL_FULL_WINDOW = re.compile(r'(?:^|/)patients-info/?$')
_SHELL_SYSTEM = re.compile(r'(?:^|/)(?:assets|static|login|logout|register|healthz)(?:/|$)')
_SHELL_ACTIONS = re.compile(r'print|download|delete|cancel|remove', re.IGNORECASE)
_SHELL_MARKUP = re.compile(r'{%-?\s*(extends|include)\s+["\']([^"\']+)["\']')
SHELL_TEMPLATE = 'workspace_shell.html'


def _template_has_shell(template_name, seen=()):
    """True when the template (or the base it extends) includes the workspace shell."""
    if template_name in seen:
        return False
    from django.template import engines
    environment = engines['jinja2'].env
    try:
        source = environment.loader.get_source(environment, template_name)[0]
    except Exception:
        return False
    for kind, name in _SHELL_MARKUP.findall(source):
        if name == 'workspace_start.html':
            return True
        if kind == 'extends' and _template_has_shell(name, (*seen, template_name)):
            return True
    return False


_cached_template_has_shell = lru_cache(maxsize=512)(_template_has_shell)


def wants_workspace_shell(request, template_name):
    """Should this response be the frame shell instead of the standalone page?"""
    if request is None or request.method != 'GET' or template_name == SHELL_TEMPLATE:
        return False
    # Fetch Metadata is absent on plain HTTP LAN connections. Browser HTML
    # navigations still need the same content viewport as sidebar navigation.
    destination = request.headers.get('Sec-Fetch-Dest')
    html_navigation = (not destination and 'text/html' in request.headers.get('Accept', '')
                       and request.headers.get('X-Requested-With') != 'XMLHttpRequest')
    if (destination != 'document' and not html_navigation) or request.GET.get('_workspace'):
        return False
    path = request.path
    try:
        dashboard = reverse('dashboard')
    except NoReverseMatch:
        return False
    base = dashboard[:dashboard.rfind('/') + 1]
    if (not path.startswith(base) or _SHELL_DASHBOARD.search(path) or _SHELL_DISPLAYS.search(path)
            or _SHELL_FULL_WINDOW.search(path) or _SHELL_SYSTEM.search(path) or _SHELL_ACTIONS.search(path)):
        return False
    from django.conf import settings
    has_shell = _template_has_shell if settings.DEBUG else _cached_template_has_shell
    return has_shell(template_name)
