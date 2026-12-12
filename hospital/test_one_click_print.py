"""One-click printing: print links print in place, and print pages wait until they are ready.

static/print-ready.js (every print document) and static/one-click-print.js (every workspace
page). The browser behaviour itself is exercised with headless Chrome during development.
"""
import re
from pathlib import Path

from django.conf import settings
from django.test import SimpleTestCase

TEMPLATES = Path(settings.BASE_DIR) / 'templates'
STATIC = Path(settings.BASE_DIR) / 'static'
PRINT_DOCUMENTS = (
    'admission_form_print', 'all_transation_print', 'certificate_print', 'concern_paper', 'daily_expenses_print',
    'discharge_bill_print', 'doctor_prescription_print', 'medicine_sales_list_print', 'medicine_sales_print',
    'pathology_result_print', 'patient_pathology_print', 'patient_reports_print', 'patient_visits_print',
    'test_bill_print', 'ticket_print', 'sample_stickers_print',
)


def source(path):
    return path.read_text(encoding='utf-8')


class OneClickPrintTests(SimpleTestCase):
    def test_every_print_document_loads_print_ready_in_head(self):
        for name in PRINT_DOCUMENTS:
            with self.subTest(name=name):
                html = source(TEMPLATES / f'{name}.html')
                head = html[:html.index('</head>')]
                self.assertIn("filename='print-ready.js'", head)

    def test_print_documents_never_print_on_a_fixed_timer(self):
        # A fixed delay printed before the logo, fonts and barcode loaded: the first preview
        # was incomplete and staff had to print a second time.
        fixed_timer = re.compile(r'setTimeout\(\s*(?:printBill|printReport|\(\)\s*=>\s*window\.print\(\)|function\s*\(\)\s*\{\s*(?:printBill\(\)|window\.print\(\));?\s*\})', re.S)
        for name in PRINT_DOCUMENTS:
            with self.subTest(name=name):
                self.assertIsNone(fixed_timer.search(source(TEMPLATES / f'{name}.html')))

    def test_every_workspace_page_and_the_dashboard_load_one_click_print(self):
        for name in ('workspace_theme', 'dashboard'):
            with self.subTest(name=name):
                self.assertIn("filename='one-click-print.js'", source(TEMPLATES / f'{name}.html'))

    def test_save_and_print_flows_do_not_open_extra_tabs(self):
        registration = source(TEMPLATES / 'patients_registration.html')
        prescription = source(TEMPLATES / 'doctor_prescription.html')
        sales_list = source(TEMPLATES / 'medicine_sales_list.html')
        self.assertNotIn('window.open', registration)
        self.assertIn('HMSOneClickPrint.print(receiptUrl)', registration)
        self.assertNotIn('window.open', prescription)
        self.assertIn('HMSOneClickPrint.print(result.print_url)', prescription)
        self.assertNotIn('openSalesListPrint', sales_list)

    def test_helper_recognises_every_print_route_and_skips_previews(self):
        script = source(STATIC / 'one-click-print.js')
        for marker in ('test-bill', 'admission-form', 'pathology\\/report', 'discharge-bill\\/saved', 'concern-paper',
                       "get('preview') === '1'", "get('auto_print') === '1'", 'print-settings', 'download'):
            with self.subTest(marker=marker):
                self.assertIn(marker, script)

    def test_framed_print_suppresses_return_navigation(self):
        script = source(STATIC / 'print-ready.js')
        self.assertIn("hasAttribute('data-hms-print-frame')", script)
        self.assertIn('stopImmediatePropagation', script)
        self.assertIn("'afterprint'", script)

    def test_next_print_never_waits_for_an_afterprint_signal(self):
        # Browsers do not reliably send "afterprint" to the framed page: the second bill used to
        # be ignored until a 2-minute timeout. A print now ends when print() returns, and a new
        # click replaces any earlier job instead of being ignored.
        helper = source(STATIC / 'one-click-print.js')
        ready = source(STATIC / 'print-ready.js')
        self.assertIn('if (active) finish(active, true);', helper)
        self.assertNotIn('if (active && !active.finished) return false;', helper)
        self.assertIn('win.print(); finish(job);', helper)
        self.assertIn('Promise.resolve(printFn()).then(done, done)', ready)
