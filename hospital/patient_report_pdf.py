"""Render the hospital's original pathology template for patient views and PDFs."""
import base64
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
from urllib.parse import urlencode

from django.conf import settings
from django.contrib.staticfiles.storage import staticfiles_storage
from django.template import engines
from django.urls import reverse
from django.utils import timezone

from .pathology_print_settings import pathology_signatories
from .report_barcodes import laboratory_barcode


def _data_uri(path, mime):
    return f'data:{mime};base64,' + base64.b64encode(Path(path).read_bytes()).decode('ascii')


def report_html(patient, item, *, for_pdf=False):
    """Only call after patient ownership, result availability and payment checks."""
    from .legacy_views import doctor_designation_for, format_date_display

    def resource_url(endpoint, **values):
        filename = values.pop('filename')
        if endpoint == 'assets':
            if for_pdf:
                return _data_uri(settings.BASE_DIR / 'assets' / filename, 'image/png')
            return reverse('assets', kwargs={'filename': filename})
        if endpoint != 'static':
            raise ValueError('Unexpected pathology report resource.')
        if for_pdf:
            css = (settings.BASE_DIR / 'static' / filename).read_text(encoding='utf-8')
            font = _data_uri(settings.BASE_DIR / 'static/fonts/patient-reports/NotoSansBengali-Regular.ttf', 'font/ttf')
            css = css.replace('../fonts/patient-reports/NotoSansBengali-Regular.ttf', font)
            return 'data:text/css;base64,' + base64.b64encode(css.encode('utf-8')).decode('ascii')
        url = staticfiles_storage.url(filename)
        return url + ('?' + urlencode(values) if values else '')

    bill, service = item.test_bill, item.service
    from .semen_analysis import report_groups
    from .urine_analysis import report_groups as urine_report_groups
    visit = bill.patient
    result_date = item.result_updated_at or bill.created_at
    context = {
        'url_for': resource_url,
        'format_date_display': format_date_display,
        'format_uhid': lambda value: f'AJH{int(value):06d}',
        'report': (bill.pk, bill.invoice_no, bill.created_at, bill.doctor_name,
                   bill.referred_by, bill.sample_status, bill.delivery_time,
                   visit.name, visit.age, visit.age_unit or 'Y', visit.gender,
                   visit.phone, patient.uhid_number),
        'referred_designation': doctor_designation_for(bill.referred_by or bill.doctor_name),
        'items': [{
            'test_name': item.test_name, 'result': item.result_value,
            'semen_groups': report_groups(item.test_name, item.result_value),
            'urine_groups': urine_report_groups(item.test_name, item.result_value),
            'methodology': item.result_note or '-',
            'updated_at': item.result_updated_at or '',
            'updated_by': item.result_updated_by or '',
            'sample_type': (service.sample_type if service else '') or 'Not specified',
            'category': (service.test_category if service else '') or 'Laboratory Investigation',
            'unit': (service.unit if service else '') or '-',
            'reference_ranges': (service.reference_ranges if service else '') or '-',
        }],
        'laboratory_barcode': laboratory_barcode(bill.invoice_no),
        'pathology_signatories': pathology_signatories(),
        'latest_result_at': result_date,
        'verified_by': item.result_updated_by or '-',
        'printed_by': 'Patient portal',
        'portal_printed_at': timezone.localtime().strftime('%d/%m/%Y, %H:%M:%S'),
        'preview_only': True,
        'patient_portal_mode': True,
        'pathology_return_url': reverse('patient_portal:reports'),
        'portal_download_url': reverse('patient_portal:report', args=[item.pk]) + '?download=1',
    }
    html = engines['jinja2'].get_template('pathology_result_print.html').render(context)
    if for_pdf:
        # A self-contained document: never fetch network resources or execute
        # scripts when converting private report data to a PDF.
        html = re.sub(r'<script\b[^>]*>.*?</script>', '', html, flags=re.DOTALL | re.IGNORECASE)
        policy = "default-src 'none'; img-src data:; style-src data: 'unsafe-inline'; font-src data:"
        html = html.replace('<head>', '<head><meta http-equiv="Content-Security-Policy" content="' + policy + '">', 1)
    return html


def _chromium_executable():
    configured = os.environ.get('CHROMIUM_EXECUTABLE', '')
    if configured:
        return configured
    for name in ('chromium', 'chromium-browser', 'google-chrome', 'msedge'):
        executable = shutil.which(name)
        if executable:
            return executable
    if os.name == 'nt':
        for root in (os.environ.get('PROGRAMFILES', ''), os.environ.get('PROGRAMFILES(X86)', ''),
                     os.environ.get('LOCALAPPDATA', '')):
            for suffix in ('Google/Chrome/Application/chrome.exe', 'Microsoft/Edge/Application/msedge.exe'):
                candidate = Path(root) / suffix
                if candidate.is_file():
                    return str(candidate)
    raise RuntimeError('Chromium is required for pathology PDF downloads. Install Chromium or set CHROMIUM_EXECUTABLE.')


def report_pdf(patient, item):
    html = report_html(patient, item, for_pdf=True)
    with tempfile.TemporaryDirectory(prefix='ajh-report-') as folder:
        directory = Path(folder)
        source, target = directory / 'report.html', directory / 'report.pdf'
        source.write_text(html, encoding='utf-8')
        command = [
            _chromium_executable(), '--headless', '--disable-gpu', '--disable-extensions',
            '--disable-background-networking', '--no-first-run', '--no-default-browser-check',
            '--disable-dev-shm-usage', '--no-pdf-header-footer', '--run-all-compositor-stages-before-draw',
            '--virtual-time-budget=1500', '--allow-file-access-from-files',
            f'--user-data-dir={directory / "browser-profile"}',
            f'--print-to-pdf={target}', source.as_uri(),
        ]
        if os.name != 'nt' and hasattr(os, 'geteuid') and os.geteuid() == 0:
            command.insert(1, '--no-sandbox')
        subprocess.run(command, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                       timeout=60, check=True,
                       creationflags=subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0)
        data = target.read_bytes()
        if not data.startswith(b'%PDF-'):
            raise RuntimeError('Pathology report PDF generation failed.')
        return data
