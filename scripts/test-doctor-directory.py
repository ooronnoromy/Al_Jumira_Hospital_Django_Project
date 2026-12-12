"""Exercise doctor comparison in Chrome using synthetic data in an in-memory DB."""
import base64
import json
import mimetypes
import os
from pathlib import Path
import socket
import subprocess
import sys
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread
from urllib.parse import urlsplit
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'pulse_hms.settings')
os.environ['NO_PROXY'] = '127.0.0.1,localhost'
from django.conf import settings
settings.DATABASES = {'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}}
settings.ALLOWED_HOSTS = ['testserver', 'localhost', '127.0.0.1']
settings.SECURE_SSL_REDIRECT = False
settings.STORAGES = {
    'default': {'BACKEND': 'django.core.files.storage.FileSystemStorage'},
    'staticfiles': {'BACKEND': 'django.contrib.staticfiles.storage.StaticFilesStorage'},
}
import django
django.setup()
from django.contrib.staticfiles import finders
from django.test import Client
from django.test.utils import setup_databases, teardown_databases
from care.models import Account, Doctor
from care.tests import seed_defaults
from chrome_audit_client import ChromeAuditClient


def main():
    browser = Path(r'C:\Program Files\Google\Chrome\Application\chrome.exe')
    if not browser.exists():
        raise SystemExit('Chrome is required.')
    database = setup_databases(verbosity=0, interactive=False)
    try:
        seed_defaults()
        for index in range(4):
            account = Account.objects.create(name=f'Dr Comparison {index + 1}', role='doctor',
                email=f'comparison-{index}@example.test', password_hash='unused')
            Doctor.objects.create(user=account, specialty='Obstetrics', qualification='MBBS', fee=800 + 200 * index)
        response = Client().get('/find-doctor')
        assert response.status_code == 200
        html = response.content
        csp = response['Content-Security-Policy']
    finally:
        teardown_databases(database, verbosity=0)

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_args):
            pass

        def do_GET(self):
            path = urlsplit(self.path).path
            if path == '/find-doctor':
                data, mime = html, 'text/html; charset=utf-8'
            elif path.startswith('/static/'):
                filename = finders.find(path[len('/static/'):])
                if not filename:
                    self.send_error(404)
                    return
                data = Path(filename).read_bytes()
                mime = mimetypes.guess_type(filename)[0] or 'application/octet-stream'
            else:
                self.send_error(404)
                return
            self.send_response(200)
            self.send_header('Content-Type', mime)
            self.send_header('Content-Security-Policy', csp)
            self.end_headers()
            self.wfile.write(data)

    server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
    Thread(target=server.serve_forever, daemon=True).start()
    with socket.socket() as port_socket:
        port_socket.bind(('127.0.0.1', 0))
        debug_port = port_socket.getsockname()[1]
    output = ROOT / '.tmp' / 'doctor-directory-browser'
    output.mkdir(parents=True, exist_ok=True)
    process = subprocess.Popen([str(browser), '--headless', '--disable-gpu', '--no-first-run',
        '--no-default-browser-check', '--disable-background-networking', '--no-sandbox',
        '--disable-extensions', '--renderer-process-limit=2', f'--remote-debugging-port={debug_port}',
        f'--user-data-dir={output / ("profile-" + uuid4().hex)}', 'about:blank'],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    chrome = None
    try:
        chrome = ChromeAuditClient(debug_port)
        target = f'http://127.0.0.1:{server.server_port}/find-doctor'

        def load():
            chrome.command('Page.navigate', url=target)
            deadline = time.monotonic() + 15
            while time.monotonic() < deadline:
                if chrome.evaluate("document.readyState === 'complete' && !!document.querySelector('[data-compare-toggle]:not([hidden])')"):
                    return
                time.sleep(.1)
            raise RuntimeError('Doctor comparison did not initialize.')

        count = "document.querySelectorAll('[data-compare-cards] article').length"
        load()
        chrome.evaluate("document.querySelectorAll('[data-compare-toggle]').forEach(button => button.click())")
        assert chrome.evaluate(count) == 3, 'Comparison must stop at three doctors.'
        assert chrome.evaluate("document.querySelector('[data-compare-status]').textContent.includes('up to 3')")
        load()
        assert chrome.evaluate(count) == 3, 'Shortlist must survive reload.'
        chrome.evaluate("document.querySelector('[data-compare-cards] button').click()")
        assert chrome.evaluate(count) == 2, 'Removing a doctor must update comparison.'
        assert chrome.evaluate("document.querySelectorAll('[data-compare-toggle][aria-pressed=true]').length") == 2
        chrome.command('Emulation.setDeviceMetricsOverride', width=390, height=844, deviceScaleFactor=1, mobile=True)
        assert chrome.evaluate('document.documentElement.scrollWidth <= innerWidth'), 'Mobile comparison overflows.'
        screenshot = chrome.command('Page.captureScreenshot', format='png', captureBeyondViewport=True)
        (output / 'comparison-mobile.png').write_bytes(base64.b64decode(screenshot['data']))
        chrome.evaluate("document.querySelector('[data-compare-clear]').click()")
        assert chrome.evaluate(count) == 0
        assert chrome.evaluate("document.querySelector('[data-compare-panel]').hidden")
        chrome.evaluate("localStorage.setItem('al-jumira:doctor-comparison:v1', '{broken')")
        load()
        assert chrome.evaluate(count) == 0, 'Corrupt storage must not break the page.'
        chrome.evaluate("localStorage.setItem('al-jumira:doctor-comparison:v1', JSON.stringify([{id:'1',name:'Bad',specialty:'X',qualification:'X',fee:1,url:'javascript:alert(1)'}]))")
        load()
        assert chrome.evaluate(count) == 0, 'Unsafe stored links must be discarded.'
        chrome.command('Page.addScriptToEvaluateOnNewDocument', source="Object.defineProperty(window, 'localStorage', {get(){throw new Error('blocked')}})")
        load()
        chrome.evaluate("document.querySelector('[data-compare-toggle]').click()")
        assert chrome.evaluate(count) == 1, 'Comparison must work when storage is blocked.'
        print('PASS: comparison limit, persistence, remove/clear, mobile width, corrupt/unsafe data and blocked storage.')
        print(f'Screenshot: {output / "comparison-mobile.png"}')
    finally:
        if chrome:
            chrome.close()
        process.terminate()
        process.wait(timeout=10)
        server.shutdown()
        server.server_close()


if __name__ == '__main__':
    main()
