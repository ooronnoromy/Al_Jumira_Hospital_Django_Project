"""Headless popup checks using synthetic fixtures and an in-memory database."""
import base64
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import mimetypes
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
from threading import Thread
import time
from urllib.parse import parse_qs, urlsplit

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'pulse_hms.settings')
# Local fixture traffic must bypass any machine-level HTTP proxy.
os.environ['NO_PROXY'] = '127.0.0.1,localhost'
from django.conf import settings
settings.DATABASES = {'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}}
import django
django.setup()
from django.contrib.staticfiles import finders
from django.test.runner import DiscoverRunner
from django.urls import reverse
from hospital.models import TestBillItem
from hospital.patient_report_pdf import _chromium_executable
from hospital.test_pathology_result_design import PathologyResultDesignTests
from chrome_audit_client import ChromeAuditClient


class SemenPopupBrowserTest(PathologyResultDesignTests):
    def runTest(self):
        payload = self.semen_payload()
        other = TestBillItem.objects.create(test_bill=self.bill, test_name='ABO', price=100)
        url = reverse('pathology_dashboard') + '?date=2026-10-30&_workspace=content'
        html = self.client.get(url).content
        self.client.post(reverse('save_pathology_result', args=[self.item.pk]), payload)
        saved_html = self.client.get(url).content
        posts = []

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                path = urlsplit(self.path).path
                if path.startswith('/static/'):
                    found = finders.find(path[8:])
                    body = Path(found).read_bytes() if found else b''
                    kind = mimetypes.guess_type(found)[0] if found else 'text/plain'
                else:
                    body, kind = (saved_html if path == '/saved' else html), 'text/html'
                self.send_response(200)
                self.send_header('Content-Type', kind or 'application/octet-stream')
                self.end_headers()
                self.wfile.write(body)

            def do_POST(self):
                posts.append(parse_qs(self.rfile.read(int(self.headers['Content-Length'])).decode()))
                self.send_response(200)
                self.send_header('Content-Type', 'text/html')
                self.end_headers()
                self.wfile.write(b'<title>Saved</title>Saved')

        server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        Thread(target=server.serve_forever, daemon=True).start()
        origin = f'http://127.0.0.1:{server.server_port}'
        with socket.socket() as free:
            free.bind(('127.0.0.1', 0))
            port = free.getsockname()[1]
        with tempfile.TemporaryDirectory(prefix='semen-popup-') as profile:
            process = subprocess.Popen([
                _chromium_executable(), '--headless', '--disable-gpu', '--no-first-run',
                '--disable-background-networking', '--no-sandbox',
                '--no-default-browser-check', f'--user-data-dir={profile}',
                f'--remote-debugging-port={port}', 'about:blank',
            ], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                creationflags=subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0)
            browser = None
            try:
                browser = ChromeAuditClient(port)
                browser.command('Page.enable')
                browser.command('Emulation.setDeviceMetricsOverride', width=1366, height=768, deviceScaleFactor=1, mobile=False)
                browser.command('Page.addScriptToEvaluateOnNewDocument', source='window.popupErrors=[];window.addEventListener("error",e=>popupErrors.push(e.message));')

                def wait(expression):
                    deadline = time.monotonic() + 8
                    while not browser.evaluate(expression):
                        if time.monotonic() > deadline:
                            raise AssertionError(expression)
                        time.sleep(.05)

                def navigate(path):
                    browser.command('Page.navigate', url=origin + path)
                    wait('document.readyState === "complete" && !!document.getElementById("openSemenDialog")')

                click_test = f'document.querySelector(\'.test-pick[data-item-id="{self.item.pk}"]\').click()'
                navigate(url)
                browser.evaluate(click_test)
                self.assertTrue(browser.evaluate('semenDialog.open'))
                wait('Math.abs(semenDialog.getBoundingClientRect().right - document.documentElement.clientWidth) < 1')
                self.assertEqual(browser.evaluate('semenDialog.getBoundingClientRect().top'), 0)
                self.assertLessEqual(browser.evaluate('semenDialog.getBoundingClientRect().width'), 780)
                self.assertLessEqual(browser.evaluate('semenDialog.getBoundingClientRect().height'), 768)
                self.assertTrue(browser.evaluate('semenDialog.querySelector("#resultNote") === null && clinicalNoteField.hidden'))
                self.assertTrue(browser.evaluate('document.activeElement.id === "semen_method"'))
                self.assertTrue(browser.evaluate('document.querySelector(".semen-dialog-body").scrollHeight <= document.querySelector(".semen-dialog-body").clientHeight + 1'))
                browser.evaluate('semenSaveBtn.click()')
                self.assertFalse(posts)
                browser.evaluate('semen_method.value="Observed method";semen_method.dispatchEvent(new Event("input",{bubbles:true}))')
                browser.command('Input.dispatchKeyEvent', type='keyDown', key='Escape', code='Escape', windowsVirtualKeyCode=27)
                browser.command('Input.dispatchKeyEvent', type='keyUp', key='Escape', code='Escape', windowsVirtualKeyCode=27)
                wait('!semenDialog.open')
                browser.evaluate('openSemenDialog.click()')
                self.assertEqual(browser.evaluate('semen_method.value'), 'Observed method')
                browser.evaluate('document.dispatchEvent(new CustomEvent("pathology-live-response",{detail:document.cloneNode(true)}))')
                self.assertTrue(browser.evaluate('semenDialog.open && semen_method.value === "Observed method"'))
                browser.evaluate('for(const [key,value] of Object.entries(' + json.dumps(payload) + ')){const input=document.getElementById(key);if(input){input.value=value;input.dispatchEvent(new Event("input",{bubbles:true}))}}')
                self.assertTrue(browser.evaluate('resultForm.checkValidity()'))
                self.assertEqual(browser.evaluate('window.popupErrors'), [])
                browser.evaluate('resultNote.value="Reviewed in popup"')
                output = ROOT / '.tmp' / 'semen-popup'
                output.mkdir(parents=True, exist_ok=True)
                wait('semenDialog.getAnimations().every(animation => animation.playState === "finished")')
                shot = browser.command('Page.captureScreenshot', format='png')
                (output / 'desktop.png').write_bytes(base64.b64decode(shot['data']))
                browser.command('Emulation.setDeviceMetricsOverride', width=390, height=844, deviceScaleFactor=1, mobile=False)
                self.assertTrue(browser.evaluate('semenDialog.getBoundingClientRect().left >= 0 && semenDialog.getBoundingClientRect().right <= document.documentElement.clientWidth + 1'))
                self.assertTrue(browser.evaluate('semenDialog.scrollWidth <= semenDialog.clientWidth + 1'))
                self.assertTrue(browser.evaluate('document.querySelector(".semen-dialog-foot").getBoundingClientRect().bottom <= innerHeight'))
                shot = browser.command('Page.captureScreenshot', format='png')
                (output / 'mobile.png').write_bytes(base64.b64decode(shot['data']))
                browser.evaluate('semenSaveBtn.click()')
                wait('document.title === "Saved"')
                self.assertEqual(posts[0]['semen_count'], ['55'])
                self.assertEqual(posts[0]['result_note'], ['Reviewed in popup'])
                self.assertEqual(posts[0]['result_action'], ['save'])
                navigate('/saved')
                browser.evaluate(click_test)
                self.assertTrue(browser.evaluate('semenDialog.open && semen_count.disabled && !semenPrintBtn.hidden && semenSaveBtn.hidden'))
                browser.evaluate('semenDialog.close()')
                browser.evaluate(f'document.querySelector(\'.test-pick[data-item-id="{other.pk}"]\').click()')
                self.assertTrue(browser.evaluate('!semenDialog.open && !clinicalNoteField.hidden && !aboResultValue.hidden'))
                self.assertEqual(browser.evaluate('window.popupErrors'), [])
                print('PASS: popup, desktop fit, mobile layout, validation, drafts, live updates, form submission, saved review and ABO switching.')
            finally:
                if browser:
                    browser.close()
                process.terminate()
                process.wait(timeout=10)
                server.shutdown()
                server.server_close()


if __name__ == '__main__':
    raise SystemExit(DiscoverRunner(verbosity=1, interactive=False).run_tests(['__main__.SemenPopupBrowserTest.runTest']))
