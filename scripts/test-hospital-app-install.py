"""Browser installation checks with synthetic data; does not install an OS app."""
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
os.environ['NO_PROXY'] = '127.0.0.1,localhost'
from django.conf import settings
settings.DATABASES = {'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}}
import django
django.setup()
from django.contrib.staticfiles import finders
from django.test import override_settings
from django.test.runner import DiscoverRunner
from django.urls import reverse
from hospital.patient_report_pdf import _chromium_executable
from hospital.test_administration_dashboard import AdministrationDashboardTests
from chrome_audit_client import ChromeAuditClient


@override_settings(ROOT_URLCONF='pulse_hms.urls')
class AppInstallBrowserTest(AdministrationDashboardTests):
    def runTest(self):
        url = reverse('admin_portal')
        shell = self.client.get(url, HTTP_SEC_FETCH_DEST='document').content
        content = self.client.get(url, {'_workspace': 'content'}).content
        manifest = self.client.get(reverse('app_manifest')).content
        worker = (ROOT / 'static/hospital-app-worker.js').read_bytes()

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                parsed = urlsplit(self.path)
                query = parse_qs(parsed.query)
                path = parsed.path
                if path.startswith('/static/'):
                    found = finders.find(path[8:])
                    body, kind = (Path(found).read_bytes(), mimetypes.guess_type(found)[0]) if found else (b'', 'text/plain')
                elif path.endswith('app.webmanifest'):
                    body, kind = manifest, 'application/manifest+json'
                elif path.endswith('app-worker.js'):
                    body, kind = worker, 'text/javascript'
                elif path.startswith('/hospital/assets/'):
                    body, kind = (ROOT / 'assets/logo.png').read_bytes(), 'image/png'
                else:
                    body, kind = (content if query.get('_workspace') == ['content'] else shell), 'text/html'
                self.send_response(200)
                self.send_header('Content-Type', kind or 'application/octet-stream')
                self.send_header('Cache-Control', 'no-store')
                self.end_headers()
                self.wfile.write(body)

        server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        Thread(target=server.serve_forever, daemon=True).start()
        origin = f'http://127.0.0.1:{server.server_port}'
        with socket.socket() as free:
            free.bind(('127.0.0.1', 0))
            port = free.getsockname()[1]
        with tempfile.TemporaryDirectory(prefix='hospital-install-') as profile:
            process = subprocess.Popen([
                _chromium_executable(), '--headless', '--disable-gpu', '--no-first-run',
                '--disable-background-networking', '--no-sandbox', '--no-default-browser-check',
                f'--user-data-dir={profile}', f'--remote-debugging-port={port}', 'about:blank',
            ], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                creationflags=subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0)
            browser = None
            try:
                browser = ChromeAuditClient(port)
                browser.command('Page.enable')
                browser.command('Network.enable')
                browser.command('Emulation.setDeviceMetricsOverride', width=1366, height=900, deviceScaleFactor=1, mobile=False)
                # Intercept trusted browser prompts; exercise the UI with synthetic
                # prompt events instead of installing software on the test machine.
                browser.command('Page.addScriptToEvaluateOnNewDocument', source='window.installErrors=[];window.addEventListener("error",e=>installErrors.push(e.message));window.addEventListener("beforeinstallprompt",e=>{if(e.isTrusted){e.preventDefault();e.stopImmediatePropagation()}});')

                def wait(expression):
                    deadline = time.monotonic() + 10
                    while not browser.evaluate(expression):
                        if time.monotonic() > deadline:
                            raise AssertionError(expression)
                        time.sleep(.05)

                browser.command('Page.navigate', url=origin + url)
                wait('!!document.querySelector("iframe[data-workspace-content]")?.contentDocument?.getElementById("installHospitalApp")')
                browser.evaluate('window.adminDoc=()=>document.querySelector("iframe[data-workspace-content]").contentDocument; window.installButton=()=>adminDoc().getElementById("installHospitalApp");')
                wait('!!navigator.serviceWorker.controller')
                self.assertTrue(browser.evaluate('!!window.hospitalAppInstall && !document.querySelector("iframe[data-workspace-content]").contentWindow.hospitalAppInstall'))
                manifest_result = browser.command('Page.getAppManifest')
                self.assertEqual(manifest_result.get('errors'), [])
                self.assertEqual(json.loads(manifest_result['data'])['scope'], '/hospital/')
                self.assertEqual(browser.command('Page.getInstallabilityErrors').get('installabilityErrors'), [])
                browser.evaluate('installButton().click()')
                wait('adminDoc().getElementById("appInstallHelp").open')
                browser.evaluate('adminDoc().getElementById("appInstallHelp").close()')
                output = ROOT / '.tmp' / 'app-install'
                output.mkdir(parents=True, exist_ok=True)
                (output / 'desktop.png').write_bytes(base64.b64decode(browser.command('Page.captureScreenshot', format='png')['data']))

                for outcome in ('dismissed', 'accepted'):
                    browser.evaluate('window.promptCalls=0;window.dispatchEvent(Object.assign(new Event("beforeinstallprompt",{cancelable:true}),{prompt:async()=>{window.promptCalls++},userChoice:Promise.resolve({outcome:' + json.dumps(outcome) + '})}));')
                    self.assertTrue(browser.evaluate('window.hospitalAppInstall.available'))
                    browser.evaluate('installButton().click()')
                    wait('window.promptCalls===1 && !window.hospitalAppInstall.busy')
                    self.assertFalse(browser.evaluate('window.hospitalAppInstall.available'))
                    self.assertFalse(browser.evaluate('adminDoc().getElementById("appInstallHelp").open'))

                browser.command('Emulation.setDeviceMetricsOverride', width=390, height=844, deviceScaleFactor=1, mobile=False)
                wait('document.getElementById("ws-sidebar").getBoundingClientRect().right <= 1')
                browser.evaluate('installButton().click()')
                wait('adminDoc().getElementById("appInstallHelp").open')
                self.assertTrue(browser.evaluate('adminDoc().getElementById("appInstallHelp").scrollWidth <= adminDoc().getElementById("appInstallHelp").clientWidth'))
                (output / 'mobile.png').write_bytes(base64.b64decode(browser.command('Page.captureScreenshot', format='png')['data']))
                browser.evaluate('adminDoc().getElementById("appInstallHelp").close();window.dispatchEvent(new Event("appinstalled"));')
                self.assertTrue(browser.evaluate('installButton().disabled && installButton().textContent.includes("App Installed")'))
                self.assertEqual(browser.evaluate('installErrors.concat(document.querySelector("iframe[data-workspace-content]").contentWindow.installErrors)'), [])
                # Confirm that failed navigation returns only the generic offline
                # page, without introducing a Cache Storage database.
                cache_state = browser.command('Runtime.evaluate', expression='caches.keys()', awaitPromise=True, returnByValue=True)
                self.assertEqual(cache_state['result']['value'], [])
                # Stop the fixture server so the worker's own network request
                # fails too (page-target emulation does not cover worker fetches).
                server.shutdown()
                server.server_close()
                browser.command('Page.navigate', url=origin + url + '?offline=1')
                wait('document.title.includes("Connection needed")')
                print('PASS: browser installability, shell-to-iframe prompt, accepted/dismissed states, desktop/mobile layout, installed state, network-only offline page.')
            finally:
                if browser:
                    browser.close()
                process.terminate()
                process.wait(timeout=10)
                server.shutdown()
                server.server_close()


if __name__ == '__main__':
    raise SystemExit(DiscoverRunner(verbosity=1, interactive=False).run_tests(['__main__.AppInstallBrowserTest.runTest']))
