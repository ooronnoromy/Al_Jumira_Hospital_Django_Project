"""Canonical hospital navigation and active parent pages."""
import re
from functools import lru_cache

from django.urls import NoReverseMatch, reverse

SIDEBAR_ITEMS = (
    ('dashboard', 'dashboard', 'Dashboard', 'fa-house'),
    ('patients_registration', 'patients_registration', 'Register Patient', 'fa-user-plus'),
    ('test_billing', 'test_billing', 'Pathology Test', 'fa-flask'),
    ('patient_reports', 'patient_reports', 'Pathology Reports', 'fa-chart-column'),
    ('admissions', 'admissions', 'Admission', 'fa-bed'),
    ('accounts', 'due_collection_hub', 'Accounts & Receivables', 'fa-circle-dollar-to-slot'),
    ('duty_management', 'duty_management', 'Doctor & Nurse Duty', 'fa-user-nurse'),
    ('doctor_prescription', 'prescription_dashboard', 'Prescription', 'fa-prescription-bottle-medical'),
    ('pathology_dashboard', 'pathology_dashboard', 'Pathology', 'fa-microscope'),
    ('sample_collect', 'sample_collect', 'Sample Collect', 'fa-vial'),
    ('doctors', 'doctors', 'Doctors', 'fa-user-doctor'),
    ('inpatient_dashboard', 'inpatient_dashboard', 'Admitted Patients', 'fa-hospital-user'),
    ('bed_board', 'bed_board', 'Bed Board', 'fa-bed'),
    ('patients_serial', 'patients_serial', 'Patients Serial', 'fa-tv'),
    ('medicine', 'medicine_dashboard', 'Medicine sales', 'fa-pills'),
    ('tests', 'tests', 'View Tests', 'fa-vials'),
    ('certificates', 'certificates', 'Certifictes', 'fa-file-signature'),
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
