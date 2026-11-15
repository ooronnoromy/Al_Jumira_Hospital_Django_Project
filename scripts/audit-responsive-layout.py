"""Render representative screens with synthetic data and audit headless Chrome.

Run with .venv/Scripts/python.exe scripts/audit-responsive-layout.py.
Uses an isolated in-memory test database; never reads hospital patient records.
Artifacts are written under .tmp/responsive-audit.
"""
import argparse
import base64
import json
import mimetypes
import os
from pathlib import Path
import subprocess
import socket
import sys
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread
from urllib.parse import parse_qsl, urlsplit

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'pulse_hms.settings')
from django.conf import settings
settings.DATABASES = {'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}}
settings.ALLOWED_HOSTS = ['testserver', '127.0.0.1', 'localhost']
settings.SECURE_SSL_REDIRECT = False
import django
django.setup()
from django.contrib.staticfiles import finders
from django.test import Client
from django.test.utils import setup_databases, teardown_databases
from django.urls import reverse
from hospital.models import Admin, Patient, Service, TestBill, TestBillItem
from hospital.legacy_views import current_calendar_date_text
from care.models import Account, Doctor
from chrome_audit_client import ChromeAuditClient

REPORT = r"""<script>
window.addEventListener('load',()=>setTimeout(()=>{
 const docs=[document];
 for(const f of document.querySelectorAll('iframe[data-workspace-content]')) {
   try {if(f.contentDocument) docs.push(f.contentDocument);}catch(_){}
 }
 const result=docs.map(d=>{
   const w=d.documentElement.clientWidth;
   const escaped=[...d.querySelectorAll('main,section,form,header,aside,input,select,button')]
     .filter(e=>{const r=e.getBoundingClientRect(),s=d.defaultView.getComputedStyle(e);
       if(!r.width||!r.height||s.visibility==='hidden'||e.closest('[hidden],dialog:not([open]),template'))return false;
       if(e.closest('.table-wrap,.records-table,.table-container,.cart-table-wrap,.ws-navigation,.sidebar-menu'))return false;
       for(let p=e.parentElement;p && p!==d.body;p=p.parentElement) {
         const s=d.defaultView.getComputedStyle(p);
         if(['hidden','clip','auto','scroll'].includes(s.overflowX) && p.getBoundingClientRect().right<=w+2)return false;
       }
       if(e.closest('.ws-sidebar') && !d.body.classList.contains('ws-navigation-open') && w<=760
         && !d.querySelector('[data-workspace-group="pathology-billing"],[data-workspace-group="admission"]'))return false;
       return r.right>w+2 || r.left < -2;
     }).map(e=>({tag:e.tagName,id:e.id,class:e.className,right:Math.round(e.getBoundingClientRect().right)}));
   const top=d.querySelector('.ws-topbar,.dashboard-topbar');
   const controls=top?[...top.children].filter(e=>e.getBoundingClientRect().width>0):[];
   const overlaps=[];
   controls.forEach((a,i)=>controls.slice(i+1).forEach(b=>{
     const x=a.getBoundingClientRect(),y=b.getBoundingClientRect();
     if(Math.min(x.right,y.right)-Math.max(x.left,y.left)>2 && Math.min(x.bottom,y.bottom)-Math.max(x.top,y.top)>2)
       overlaps.push([a.className,b.className]);
   }));
   return {width:w,height:d.documentElement.clientHeight,scrollWidth:d.documentElement.scrollWidth,escaped,overlaps};
 });
 const out=document.createElement('pre');out.id='responsive-audit';out.textContent=JSON.stringify(result);document.body.append(out);
},1300));
</script>"""

def key(url):
    parsed = urlsplit(url)
    return parsed.path, tuple(sorted(parse_qsl(parsed.query)))

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--pages', help='Comma-separated page labels to audit')
    parser.add_argument('--sizes', help='Comma-separated WIDTHxHEIGHT viewports')
    args = parser.parse_args()
    output = ROOT / '.tmp' / 'responsive-audit'
    output.mkdir(parents=True, exist_ok=True)
    browser = Path(r'C:\Program Files\Google\Chrome\Application\chrome.exe')
    if not browser.exists():
        raise SystemExit('Chrome is required for this visual audit.')
    database = setup_databases(verbosity=0, interactive=False)
    try:
        admin = Admin.objects.create(username='responsive-audit', password='unused')
        client = Client()
        session = client.session
        session['user_id'], session['role'] = admin.pk, 'admin'
        session.save()
        today = current_calendar_date_text()
        account = Account.objects.create(name='Example Doctor', email='responsive@example.test',
                                         password_hash='unused', role='doctor')
        Doctor.objects.create(user=account, specialty='Obstetrics', qualification='MBBS', fee=1200)
        patient = Patient.objects.create(name='Example Patient', age=25, gender='Female',
                                         phone='01000000000', daily_patient_id=1,
                                         created_at=f'{today} 09:00:00')
        Service.objects.create(name='CBC', type='test', price=600)
        bill = TestBill.objects.create(patient=patient, invoice_no='AUDIT-001',
                                       subtotal=3600, total_amount=3600, due_amount=600,
                                       received_amount=3000, created_at=f'{today} 09:30:00')
        for name in ('CBC', 'RBS', 'AMH', 'Prolactin', 'S. Creatinine', 'Testosterone'):
            TestBillItem.objects.create(test_bill=bill, test_name=name, price=600)
        pages = {
            'home': '/', 'doctors': reverse('care:doctors_public'),
            'booking': reverse('care:book_appointment_page'),
            'dashboard': reverse('dashboard'), 'registration': reverse('patients_registration'),
            'admission': reverse('admissions'), 'billing': reverse('test_billing'),
            'bills': reverse('test_billing') + '?view=bills',
            'reports': reverse('patient_reports') + '?workspace=pathology-billing',
            'due': reverse('test_due_collection') + '?workspace=pathology-billing',
            'discharge': reverse('discharge_bill'),
            'prescription': reverse('prescription_dashboard'),
            'medicine': reverse('medicine_sales'),
            'portal': reverse('patient_portal:login'),
            'serial': reverse('patients_serial'),
            'accounts': reverse('due_collection_hub'),
            'doctors-workspace': reverse('doctors'),
        }
        if args.pages:
            labels = args.pages.split(',')
            pages = {label: pages[label] for label in labels}
        responses = {}
        for label, url in pages.items():
            response = client.get(url, HTTP_SEC_FETCH_DEST='document')
            if response.status_code != 200:
                raise RuntimeError(f'{label}: {response.status_code}')
            # Freeze each page as the content document it normally renders.
            responses[key(url)] = ('text/html', response.content)
            framed_url = url + ('&' if '?' in url else '?') + '_workspace=content'
            framed = client.get(framed_url)
            responses[key(framed_url)] = ('text/html', framed.content)
        details_url = reverse('test_bill_details', args=[bill.pk])
        responses[key(details_url)] = ('application/json', client.get(details_url).content)

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_args):
                pass

            def do_GET(self):
                path = urlsplit(self.path).path
                result = responses.get(key(self.path))
                if result:
                    mime, data = result
                    if mime == 'text/html':
                        data = data.replace(b'</body>', REPORT.encode() + b'</body>')
                elif path.startswith('/static/'):
                    name = path[len('/static/'):]
                    file = finders.find(name) or finders.find('care/' + name)
                    if not file:
                        self.send_error(404)
                        return
                    mime = mimetypes.guess_type(file)[0] or 'application/octet-stream'
                    data = Path(file).read_bytes()
                elif '/assets/' in path:
                    asset_root = (ROOT / 'assets').resolve()
                    file = (asset_root / path.split('/assets/', 1)[1]).resolve()
                    if not file.is_relative_to(asset_root) or not file.is_file():
                        self.send_error(404)
                        return
                    mime = mimetypes.guess_type(file)[0] or 'application/octet-stream'
                    data = file.read_bytes()
                else:
                    self.send_error(404)
                    return
                self.send_response(200)
                self.send_header('Content-Type', mime)
                self.end_headers()
                self.wfile.write(data)

        server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        Thread(target=server.serve_forever, daemon=True).start()
        results = []
        # CSS pixels cover common laptop resolutions, scaling, and a narrow phone.
        sizes = [(1536,960), (1366,768), (1280,720), (1093,615), (1024,768), (768,1024), (390,844), (360,800)]
        if args.sizes:
            sizes = [tuple(map(int, size.split('x'))) for size in args.sizes.split(',')]
        with socket.socket() as reserved:
            reserved.bind(('127.0.0.1', 0))
            debug_port = reserved.getsockname()[1]
        process = subprocess.Popen([str(browser), '--headless', '--no-first-run',
            '--no-default-browser-check', '--disable-gpu', '--disable-background-networking',
            f'--user-data-dir={output / "devtools-profile"}',
            f'--remote-debugging-port={debug_port}', 'about:blank'],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            creationflags=subprocess.CREATE_NO_WINDOW)
        chrome = None
        try:
            chrome = ChromeAuditClient(debug_port)
            chrome.command('Network.enable')
            chrome.command('Network.setCacheDisabled', cacheDisabled=True)
            for width, height in sizes:
                chrome.command('Emulation.setDeviceMetricsOverride', width=width, height=height,
                               deviceScaleFactor=1, mobile=width<=600)
                chrome.command('Emulation.setTouchEmulationEnabled', enabled=width<=1024)
                for label, url in pages.items():
                    target = f'http://127.0.0.1:{server.server_port}{url}'
                    chrome.command('Page.navigate', url=target)
                    deadline = time.monotonic() + 15
                    report = None
                    while not report and time.monotonic() < deadline:
                        time.sleep(.15)
                        report = chrome.evaluate("document.getElementById('responsive-audit')?.textContent")
                    if not report:
                        raise RuntimeError(f'Browser audit timed out for {label}')
                    metrics = json.loads(report)
                    chrome.evaluate("document.getElementById('responsive-audit')?.remove()")
                    if label in ('home','registration','billing','bills','reports','booking','admission'):
                        screenshot = chrome.command('Page.captureScreenshot', format='png')
                        (output / f'{label}-{width}.png').write_bytes(base64.b64decode(screenshot['data']))
                    results.append({'page': label, 'viewport': [width,height], 'documents':metrics})
                    problems = sum(len(d['escaped']) + len(d.get('overlaps',[])) for d in metrics)
                    print(f'{label} {width}x{height}: {problems} overflowing elements', flush=True)
                    if problems:
                        print(json.dumps(metrics), flush=True)
        finally:
            if chrome:
                chrome.close()
            process.terminate()
            process.wait(timeout=10)
            server.shutdown()
        report_name = 'focused-results.json' if args.pages or args.sizes else 'results.json'
        (output / report_name).write_text(json.dumps(results, indent=2), encoding='utf-8')
        if any(doc['escaped'] or doc.get('overlaps') for result in results for doc in result['documents']):
            raise SystemExit('Responsive audit found overflowing elements; inspect the JSON report.')
    finally:
        teardown_databases(database, verbosity=0)

if __name__ == '__main__':
    main()
