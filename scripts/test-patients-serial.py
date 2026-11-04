"""Browser regression check. Requires Python Playwright and installed Chrome.
Run: .venv/Scripts/python.exe scripts/test-patients-serial.py
Uses an isolated Django test database and intercepted HTTP responses.
"""
import mimetypes
import os
import sys
import tempfile
from pathlib import Path
from urllib.parse import urlparse, parse_qs

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'pulse_hms.settings')
os.environ.setdefault('USE_SQLITE', '1')
import django
django.setup()
from django.contrib.staticfiles import finders
from django.test.runner import DiscoverRunner
from django.urls import reverse
from hospital.models import Doctor
from hospital.test_patients_serial import PatientsSerialTests
from playwright.sync_api import sync_playwright


class SerialBrowserTest(PatientsSerialTests):
    def runTest(self):
        other = Doctor.objects.create(name='Dr Z Other', experience=2, room_number='101')
        dashboard = self.client.get(reverse('dashboard')).content
        html = self.client.get(reverse('patients_serial'), {'doctor_id': self.doctor.pk}).content
        status = self.client.get(reverse('patients_serial_status'), {'doctor_id': self.doctor.pk}).json()
        other_status = self.client.get(reverse('patients_serial_status'), {'doctor_id': other.pk}).json()
        state = {'offline': False}
        errors = []
        with sync_playwright() as pw:
            browser = pw.chromium.launch(channel='chrome', headless=True)
            page = browser.new_page(viewport={'width': 1672, 'height': 941})
            # Chrome may report its own aborted document animation during the
            # first navigation; collect application errors on the display.

            def route(request_route):
                url = urlparse(request_route.request.url)
                if url.path.startswith('/static/'):
                    filename = finders.find(url.path[8:])
                    if filename:
                        request_route.fulfill(body=Path(filename).read_bytes(), content_type=mimetypes.guess_type(filename)[0] or 'application/octet-stream')
                    else:
                        request_route.fulfill(status=404)
                elif url.path.endswith('/assets/logo.png'):
                    request_route.fulfill(body=Path('assets/logo.png').read_bytes(), content_type='image/png')
                elif url.path.endswith('/patients-serial/status'):
                    if state['offline']:
                        request_route.fulfill(status=503)
                    else:
                        data = other_status if parse_qs(url.query).get('doctor_id') == [str(other.pk)] else status
                        request_route.fulfill(json=data)
                elif url.path.endswith('/patients-serial'):
                    request_route.fulfill(body=html, content_type='text/html')
                else:
                    request_route.fulfill(body=dashboard, content_type='text/html')

            page.route('http://serial.test/**', route)
            page.goto('http://serial.test' + reverse('dashboard'))
            page.locator('#ws-sidebar a', has_text='Patients Serial').click()
            page.wait_for_selector('.serving-panel')
            page.on('pageerror', lambda error: errors.append(str(error)))
            assert len(page.frames) == 1, 'Display must open directly on first click'
            assert page.locator('#currentTicket').inner_text() == '001'
            assert page.locator('#nextTicket').inner_text() == '003'
            page.evaluate('document.fonts.ready')
            page.screenshot(path=str(Path(tempfile.gettempdir()) / 'patients-serial-desktop.png'), full_page=True)
            print('Desktop size:', page.evaluate('({width:innerWidth,scrollWidth:document.documentElement.scrollWidth,height:innerHeight,scrollHeight:document.documentElement.scrollHeight})'))
            assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
            assert page.evaluate('document.documentElement.scrollHeight <= innerHeight'), 'Reference display should fit the viewport'
            status['queues'][0].update(current_ticket=3, current_patient_id=2, next_ticket=5,
                upcoming_tickets=[5, 8, 10], waiting_count=3, updated_at='2026-11-03 10:10:00')
            page.wait_for_function("document.getElementById('currentTicket').textContent === '003'")
            page.locator('#displayDoctorSelect').select_option(str(other.pk))
            page.wait_for_function("document.getElementById('doctorName').textContent === 'Dr Z Other' && document.getElementById('doctorRoom').textContent === '101'")
            assert page.locator('#totalToday').inner_text() == '0'
            page.locator('#soundToggle').click()
            assert page.locator('#soundToggle').get_attribute('aria-pressed') == 'false'
            state['offline'] = True
            page.wait_for_function("document.getElementById('connectionLabel').textContent === 'RECONNECTING'")
            state['offline'] = False
            page.wait_for_function("document.getElementById('connectionLabel').textContent === 'LIVE'")
            for width, height in [(1366, 768), (390, 844)]:
                page.set_viewport_size({'width': width, 'height': height})
                assert page.evaluate('document.documentElement.scrollWidth <= innerWidth'), f'Overflow at {width}'
                if width == 390:
                    page.screenshot(path=str(Path(tempfile.gettempdir()) / 'patients-serial-phone.png'), full_page=True)
            assert not errors, errors
            print('Browser checks passed: first click, live updates, doctor selection, sound, reconnection, responsive widths.')
            browser.close()


if __name__ == '__main__':
    raise SystemExit(DiscoverRunner(verbosity=1, interactive=False).run_tests(['__main__.SerialBrowserTest.runTest']))
