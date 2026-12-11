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
from datetime import timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread
from urllib.parse import parse_qsl, urlsplit

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'pulse_hms.settings')
os.environ['NO_PROXY'] = '127.0.0.1,localhost'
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
from care.models import Account, Appointment, Doctor, Schedule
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
   // Text cut off by its own box (no ellipsis), e.g. fixed-width buttons or clipped labels.
   const clipped=[...d.querySelectorAll('button,a,label,th,td,h1,h2,h3,h4,strong,p,small,li,legend,summary')]
     .filter(e=>{
       if(e.closest('[hidden],dialog:not([open]),template,select,.ws-navigation,.sidebar-menu,[aria-hidden="true"],.sr-only,.visually-hidden,.skip,.skip-link'))return false;
       const r=e.getBoundingClientRect();
       if(r.width<=2||r.height<=2||r.right<0||r.left>w||!e.textContent.trim())return false;
       const s=d.defaultView.getComputedStyle(e);
       if(s.visibility==='hidden'||s.textOverflow==='ellipsis'||s.webkitLineClamp!=='none')return false;
       if(s.clipPath.startsWith('inset(50%')||s.clip.startsWith('rect('))return false; // visually hidden on purpose
       const clipX=['hidden','clip'].includes(s.overflowX)&&e.scrollWidth>e.clientWidth+2;
       const clipY=['hidden','clip'].includes(s.overflowY)&&e.scrollHeight>e.clientHeight+3;
       // Tooltips/badges positioned outside a button on purpose are not spilled text.
       const spill=e.tagName==='BUTTON'&&s.overflowX==='visible'&&e.scrollWidth>e.clientWidth+3
         &&![...e.querySelectorAll('*')].some(c=>['absolute','fixed'].includes(d.defaultView.getComputedStyle(c).position));
       return clipX||clipY||spill;
     }).slice(0,12).map(e=>({tag:e.tagName,id:e.id,class:String(e.className).slice(0,60),text:e.textContent.trim().slice(0,40)}));
   const registration=d.querySelector('#patientRegistrationForm');
   const registrationLayout=registration?{
     mode:d.documentElement.dataset.registrationLayout,
     columns:d.defaultView.getComputedStyle(registration.querySelector('.form-grid')).gridTemplateColumns,
     actionBottom:Math.round(registration.querySelector('.form-actions').getBoundingClientRect().bottom),
     contentHeight:d.documentElement.clientHeight
   }:null;
   const billing=d.querySelector('body:not(.pathology-bills-view) #testBillingForm');
   const billingLayout=billing?{
     columns:d.defaultView.getComputedStyle(billing.querySelector('.billing-main-grid')).gridTemplateColumns,
     panelTops:['.tests-panel','.selected-panel','.summary-panel'].map(s=>Math.round(billing.querySelector(s).getBoundingClientRect().top)),
     saveBottom:Math.round(billing.querySelector('.save-btn').getBoundingClientRect().bottom)
   }:null;
   const pageScroll=Math.max(d.documentElement.scrollWidth,d.body?d.body.scrollWidth:0)>w+1
     && !['hidden','clip'].includes(d.defaultView.getComputedStyle(d.documentElement).overflowX)
     && !['hidden','clip'].includes(d.defaultView.getComputedStyle(d.body).overflowX);
   // Name the outermost elements that widen the page, so a page-scroll finding is actionable.
   const scrollCause=pageScroll?[...d.querySelectorAll('body *')].filter(e=>{
       const r=e.getBoundingClientRect();
       if(r.right<=w+1||(e.parentElement&&e.parentElement.getBoundingClientRect().right>w+1&&e.parentElement!==d.body))return false;
       for(let q=e.parentElement;q&&q!==d.body;q=q.parentElement)
         if(['auto','scroll','hidden','clip'].includes(d.defaultView.getComputedStyle(q).overflowX))return false;
       return true;
     }).slice(0,6).map(e=>({tag:e.tagName,id:e.id,class:String(e.className).slice(0,60),right:Math.round(e.getBoundingClientRect().right),
       position:d.defaultView.getComputedStyle(e).position})):[];
   const dimensions=selector=>{
     const e=d.querySelector(selector);
     if(!e)return null;
     const r=e.getBoundingClientRect(),s=d.defaultView.getComputedStyle(e);
     return {width:Math.round(r.width),height:Math.round(r.height),top:Math.round(r.top),
       padding:s.padding,gap:s.gap};
   };
   const scrollSources=pageScroll?[...d.querySelectorAll('body *')].filter(e=>{
     const r=e.getBoundingClientRect(),s=d.defaultView.getComputedStyle(e);
     return r.width>0 && e.scrollWidth>e.clientWidth+2 && s.overflowX==='visible' && r.left+e.scrollWidth>w+2;
   }).slice(-12).map(e=>({tag:e.tagName,class:String(e.className),width:e.clientWidth,scrollWidth:e.scrollWidth})):[];
   return {width:w,height:d.documentElement.clientHeight,scrollWidth:d.documentElement.scrollWidth,pageScroll,scrollCause,scrollSources,escaped,overlaps,clipped,registrationLayout,billingLayout,
     dimensions:{banner:dimensions('.ws-banner,.welcome-banner'),heading:dimensions('main .page-title'),
       stats:dimensions('.dashboard-metrics,.stats-grid'),form:dimensions('.form-stack'),
       header:dimensions('.ws-topbar,.dashboard-topbar,.care-header'),sidebar:dimensions('#ws-sidebar')}};
 });
 const out=document.createElement('pre');out.id='responsive-audit';out.textContent=JSON.stringify(result);document.body.append(out);
},1300));
</script>"""

FULL_SUITE_PAGES = '''admin_portal logs follow_up_dashboard duty_management_dashboard patient_reports daily_expenses
all_transation today_due_collections sample_collect medicine_stock_dashboard medicine_return medicine_sales_list
medicine_monthly_report visit_return inpatient_dashboard doctor_fee_due_collection discharge_due_collection
discharge_patients_list registered_users patients_serial hospital_advertisement doctor_prescription_list duty_management
add_doctor services add_service test_return test_due_collection tests employee_details employee_create certificates
pathology_print_settings prescription_doctor_sign prescription_medicines prescription_patients medicine_dashboard
medicine_payments hr_reports collection_history service_usage_report register
owner_dashboard daily_closing bed_board bed_setup ui_kit'''.split()

CARE_SUITE_PATHS = ('/workspace', '/workspace/appointments', '/workspace/schedules', '/workspace/doctors',
                    '/workspace/users', '/workspace/settings', '/workspace/audit', '/account')

# Browser viewports (CSS px) for common monitors after the taskbar and browser toolbars,
# then the same screens at Windows 125% / 150% display scaling.
FULL_SUITE_SIZES = [
    (2560, 1305), (1920, 945), (1536, 730), (1440, 765), (1366, 633), (1280, 585),
    (1229, 560), (1152, 590), (1093, 480), (1024, 440), (911, 380),
]

def key(url):
    parsed = urlsplit(url)
    return parsed.path, tuple(sorted(parse_qsl(parsed.query)))

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--pages', help='Comma-separated page labels to audit')
    parser.add_argument('--sizes', help='Comma-separated WIDTHxHEIGHT viewports')
    parser.add_argument('--suite', choices=('core', 'full'), default='core',
                        help='full audits every screen page at desktop resolutions and Windows scaling')
    parser.add_argument('--report-name', help='JSON report filename (lets parallel runs keep separate reports)')
    parser.add_argument('--no-screenshots', action='store_true', help='Collect geometry only; use focused runs for visual review')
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
        doctor = Doctor.objects.create(user=account, specialty='Obstetrics', qualification='MBBS', fee=1200)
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
            'administration': reverse('admin_portal'),
            'pathology-entry': reverse('pathology_dashboard'),
            'prescription-editor': reverse('doctor_prescription'),
            'patient-profile': reverse('patients_info'),
        }
        clients = {}
        if args.suite == 'full':
            from care.views import now as care_now
            from hospital.patient_portal import SESSION_KEY, SESSION_SECONDS, credential
            care_today = care_now().date()
            schedule = Schedule.objects.create(doctor=doctor, date=care_today, start_time='09:00',
                end_time='11:00', interval=15, capacity=8, location='Example consultation room')
            Schedule.objects.create(doctor=doctor, date=care_today + timedelta(days=1), start_time='09:00',
                end_time='11:00', interval=15, capacity=8, location='Example consultation room')
            Appointment.objects.create(token='responsive-audit-appointment', guest_key='responsive-audit-guest', schedule=schedule,
                serial=1, slot=0, patient_name='Example Patient With a Longer Family Name',
                phone='01000000000', age=25, fee=1200, doctor_name=account.name,
                specialty=doctor.specialty, location=schedule.location)
            # Populate a paid patient report without touching the real patient database.
            portal_patient = Patient.objects.create(name='Example Portal Patient', age=30,
                gender='Female', phone='01000000001', created_at=f'{today} 10:00:00')
            portal_bill = TestBill.objects.create(patient=portal_patient, invoice_no='AUDIT-002',
                subtotal=600, total_amount=600, received_amount=600, due_amount=0,
                created_at=f'{today} 10:00:00')
            TestBillItem.objects.create(test_bill=portal_bill, test_name='Example completed test',
                price=600, result_value='7.2')
            portal_client = Client()
            portal_session = portal_client.session
            portal_session[SESSION_KEY] = {'id': portal_patient.pk, 'credential': credential(portal_patient),
                                          'expires': time.time() + SESSION_SECONDS}
            portal_session.save()
            pages.update({
                'care-login': reverse('care:login'),
                'hospital-login': reverse('care:login') + '?workspace=hospital',
                'care-register': reverse('care:register'),
                'care-booking-form': reverse('care:doctor_detail', args=[doctor.pk]) + '?patient_type=pregnant',
                'portal-reports': reverse('patient_portal:reports'),
                'admission-records': reverse('admissions') + '?view=records',
                'patient-history': reverse('prescription_patient_history', args=[patient.pk]),
            })
            clients['portal-reports'] = portal_client
            for label in ('care-login', 'hospital-login', 'care-register', 'care-booking-form'):
                clients[label] = Client()
            # Every argument-free screen page (print documents and JSON endpoints excluded).
            for name in FULL_SUITE_PAGES:
                pages.setdefault(name.replace('_', '-'), reverse(name))
            # Appointment staff workspace, signed in with a synthetic Care administrator.
            # A separate browser session: one Care sign-in replaces the hospital identity.
            care_admin = Account.objects.create(name='Audit Admin', email='audit-admin@example.test',
                                                password_hash='unused', role='admin')
            care_client = Client()
            care_session = care_client.session
            care_session['care:uid'] = care_admin.pk
            # SharedStaffMiddleware clears Care sessions without a matching credential stamp.
            from django.utils.crypto import salted_hmac
            care_session['care:credential'] = salted_hmac('care.shared-login', care_admin.password_hash).hexdigest()
            care_session.save()
            for path in CARE_SUITE_PATHS:
                pages.setdefault('care' + path.replace('/', '-'), path)
                clients['care' + path.replace('/', '-')] = care_client
        if args.pages:
            labels = args.pages.split(',')
            pages = {label: pages[label] for label in labels}
        responses = {}
        for label, url in list(pages.items()):
            page_client = clients.get(label, client)
            response = page_client.get(url, HTTP_SEC_FETCH_DEST='document')
            if response.status_code != 200:
                if args.suite == 'full':
                    print(f'skip {label}: {response.status_code}', flush=True)
                    del pages[label]
                    continue
                raise RuntimeError(f'{label}: {response.status_code}')
            # Freeze each page as the content document it normally renders.
            responses[key(url)] = ('text/html', response.content)
            framed_url = url + ('&' if '?' in url else '?') + '_workspace=content'
            framed = page_client.get(framed_url)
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
                        # Inline receipt builders contain literal </body> strings.
                        # Inject once at the document's final closing tag; replacing
                        # every occurrence terminates their script and corrupts the UI.
                        before, closing, after = data.rpartition(b'</body>')
                        data = before + REPORT.encode() + closing + after if closing else data + REPORT.encode()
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
        if args.suite == 'full':
            sizes = FULL_SUITE_SIZES
        if args.sizes:
            sizes = [tuple(map(int, size.split('x'))) for size in args.sizes.split(',')]
        with socket.socket() as reserved:
            reserved.bind(('127.0.0.1', 0))
            debug_port = reserved.getsockname()[1]
        process = subprocess.Popen([str(browser), '--headless', '--no-first-run',
            '--no-default-browser-check', '--disable-gpu', '--disable-background-networking', '--no-sandbox',
            '--disable-extensions', '--renderer-process-limit=2',
            f'--user-data-dir={output / ("devtools-profile-" + str(debug_port))}',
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
                    deadline = time.monotonic() + 30
                    report = None
                    while not report and time.monotonic() < deadline:
                        time.sleep(.15)
                        report = chrome.evaluate("document.getElementById('responsive-audit')?.textContent")
                    if not report:
                        raise RuntimeError(f'Browser audit timed out for {label}')
                    metrics = json.loads(report)
                    chrome.evaluate("document.getElementById('responsive-audit')?.remove()")
                    if not args.no_screenshots and (args.pages or label in ('home','registration','billing','bills','reports','booking','admission','administration','pathology-entry','prescription-editor')
                            or (args.suite == 'full' and width in (1366, 1920, 2560))):
                        screenshot = chrome.command('Page.captureScreenshot', format='png')
                        (output / f'{label}-{width}.png').write_bytes(base64.b64decode(screenshot['data']))
                    layout_errors = []
                    for doc in metrics:
                        registration = doc.get('registrationLayout')
                        if registration and width >= 1000 and doc['width'] >= 700:
                            if len(registration['columns'].split()) != 2:
                                layout_errors.append('Registration must retain two desktop columns.')
                            if height >= 600 and registration['actionBottom'] > doc['height']:
                                layout_errors.append('Registration save actions must fit the desktop viewport.')
                        billing = doc.get('billingLayout')
                        if billing and doc['width'] >= 700 and doc['height'] >= 540:
                            if len(billing['columns'].split()) != 3 or max(billing['panelTops']) - min(billing['panelTops']) > 2:
                                layout_errors.append('Billing must keep tests, selected tests and summary side by side.')
                            if billing['saveBottom'] > doc['height']:
                                layout_errors.append('Billing Save & Print must fit the desktop viewport.')
                    results.append({'page': label, 'viewport': [width,height], 'documents':metrics, 'layout_errors':layout_errors})
                    # Preserve completed evidence if a later page or browser times out.
                    report_name = args.report_name or ('focused-results.json' if args.pages or args.sizes else 'results.json')
                    (output / report_name).write_text(json.dumps(results, indent=2), encoding='utf-8')
                    problems = sum(len(d['escaped']) + len(d.get('overlaps',[])) + len(d.get('clipped',[]))
                                   + bool(d.get('pageScroll')) for d in metrics)
                    print(f'{label} {width}x{height}: {problems} overflowing elements', flush=True)
                    if problems:
                        print(json.dumps(metrics), flush=True)
                    if layout_errors:
                        print(json.dumps(layout_errors), flush=True)
        finally:
            if chrome:
                try:
                    chrome.command('Browser.close')
                except (OSError, RuntimeError):
                    pass  # Chrome may already have closed the DevTools socket.
                chrome.close()
            process.terminate()
            try:
                process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=10)
            server.shutdown()
        report_name = args.report_name or ('focused-results.json' if args.pages or args.sizes else 'results.json')
        (output / report_name).write_text(json.dumps(results, indent=2), encoding='utf-8')
        if any(result['layout_errors'] or any(doc['escaped'] or doc.get('overlaps') or doc.get('clipped') or doc.get('pageScroll')
                                              for doc in result['documents']) for result in results):
            raise SystemExit('Responsive audit found overflowing elements; inspect the JSON report.')
    finally:
        teardown_databases(database, verbosity=0)

if __name__ == '__main__':
    main()
