"""Registration Save & Print browser regression checks.
Uses an isolated Django test database, Playwright, and installed Chrome.
Run: .venv/Scripts/python.exe scripts/test-registration-print.py
"""
import os
import sys
import mimetypes
from email.parser import BytesParser
from email.policy import default
from pathlib import Path
from urllib.parse import urlparse
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
os.environ.setdefault('DJANGO_SETTINGS_MODULE','pulse_hms.settings')
os.environ.setdefault('USE_SQLITE','1')
import django
django.setup()
from django.urls import reverse
from django.test.runner import DiscoverRunner
from django.contrib.staticfiles import finders
from hospital.test_registration_print import RegistrationPrintTests
from playwright.sync_api import sync_playwright

class RegistrationBrowserTest(RegistrationPrintTests):
    def runTest(self):
        registration_url=reverse('patients_registration')
        html=self.client.get(registration_url,{'_workspace':'content'}).content
        saved=self.client.post(reverse('add_patient'),{**self.values,'print_format':'thermal'},HTTP_X_REQUESTED_WITH='XMLHttpRequest').json()
        receipt=self.client.get(saved['print_url']+'&registration_print=1').content
        errors=[]
        state={'mode':'hold','posts':[],'pending':None}
        with sync_playwright() as pw:
            browser=pw.chromium.launch(channel='chrome',headless=True)
            context=browser.new_context(viewport={'width':1440,'height':1000})
            # Exercise receipt printing without opening the operating system dialog; count the
            # prints on the registration page (the receipt prints in an invisible frame).
            context.add_init_script("window.print=()=>{try{window.top.__printed=(window.top.__printed||0)+1;}catch(_){}window.dispatchEvent(new Event('afterprint'));};")
            def serve(route):
                request=route.request
                path=urlparse(request.url).path
                if path.startswith('/static/'):
                    f=finders.find(path[8:])
                    route.fulfill(status=200 if f else 404,body=Path(f).read_bytes() if f else b'',content_type=(mimetypes.guess_type(f)[0] or 'application/octet-stream') if f else 'text/plain')
                elif 'logo' in path:
                    route.fulfill(body=Path('assets/logo.png').read_bytes(),content_type='image/png')
                elif request.method=='POST':
                    state['posts'].append((request.headers['content-type'], request.post_data_buffer))
                    if state['mode']=='hold':state['pending']=route
                    elif state['mode']=='error':route.fulfill(status=400,json={'success':False,'error':'Please enter a valid phone number.'})
                    else:route.fulfill(json=saved)
                elif 'ticket' in path:
                    route.fulfill(body=receipt,content_type='text/html')
                else:
                    route.fulfill(body=html,content_type='text/html')
            context.route('http://registration.test/**',serve)
            page=context.new_page()
            page.on('pageerror',lambda e:errors.append(str(e)))
            popups=[]
            page.on('popup',lambda p:popups.append(p))
            page.goto('http://registration.test'+registration_url+'?_workspace=content')
            original_url=page.url
            def fill():
                for field,value in [('fullName','Receipt Patient'),('age','28'),('phone','01712345678'),('address','Receipt address')]:
                    page.locator('#'+field).fill(value)
                page.locator('#gender').select_option(label='Female')
                page.locator('#bloodGroup').select_option('A+')
                page.locator('#patientStatus').select_option('NEW')
                page.locator('#doctorname').select_option(self.doctor.name)
                page.locator('#refererName').select_option('Self')
                page.locator('#doctorPaidAmount').fill('300')
                page.locator('#printFormat').select_option('thermal')
            fill()
            page.locator('#savePrintPatientBtn').click()
            page.wait_for_function("document.getElementById('patientRegistrationForm').getAttribute('aria-busy')==='true'")
            page.evaluate("document.getElementById('patientRegistrationForm').requestSubmit(document.getElementById('savePrintPatientBtn'))")
            assert len(state['posts'])==1,'Duplicate request while save is pending'
            content_type, body = state['posts'][0]
            message = BytesParser(policy=default).parsebytes(
                ('Content-Type: ' + content_type + '\r\nMIME-Version: 1.0\r\n\r\n').encode() + body)
            posted = {part.get_param('name', header='content-disposition'): part.get_content() for part in message.iter_parts()}
            assert posted['save_action']=='save_print'
            assert posted['print_format']=='thermal'
            state['pending'].fulfill(json=saved)
            page.wait_for_function("document.getElementById('patientSuccessToast')?.textContent.includes('Patient saved successfully')")
            assert page.url==original_url
            assert page.locator('#fullName').input_value()==''
            assert page.locator('#dailyTicketNo').inner_text()==str(saved['next_daily_ticket_no'])
            assert page.locator('#printFormat').input_value()=='thermal'
            # One click: printed once in place, no extra tab, and the print frame is removed.
            page.wait_for_function("window.__printed===1 && !document.querySelector('[data-hms-print-frame]')",timeout=10000)
            assert not popups,'Save & Print must not open a tab'
            assert page.url==original_url
            assert page.locator('#patientSuccessToast a').get_attribute('href').endswith('registration_print=1')
            assert page.locator('#savePrintPatientBtn').is_enabled()

            state['mode']='error'
            fill()
            page.locator('#savePrintPatientBtn').click()
            page.wait_for_function("document.getElementById('patientSuccessToast')?.textContent.includes('Please enter a valid phone number.')")
            assert page.locator('#fullName').input_value()=='Receipt Patient'
            assert page.locator('#dailyTicketNo').inner_text()==str(saved['next_daily_ticket_no'])
            assert page.url==original_url
            assert page.locator('#savePrintPatientBtn').is_enabled()

            state['mode']='success'
            # Without the one-click helper the receipt link is offered instead.
            page.evaluate('window.HMSOneClickPrint=undefined')
            page.locator('#savePrintPatientBtn').click()
            page.wait_for_function("document.getElementById('patientSuccessToast')?.textContent.includes('Use the receipt link to print')")
            assert page.locator('#patientSuccessToast a').is_visible()
            assert page.url==original_url
            assert page.locator('#patientSuccessToast .registration-notice-title').inner_text()=='Successful'
            colors=page.locator('#patientSuccessToast').evaluate("el=>({background:getComputedStyle(el).backgroundImage,text:getComputedStyle(el.querySelector('.registration-notice-title')).color,icon:getComputedStyle(el.querySelector('i')).backgroundColor})")
            assert 'linear-gradient' in colors['background'],colors
            assert colors['text']=='rgb(255, 255, 255)',colors
            assert colors['icon']=='rgb(255, 255, 255)',colors
            page.locator('#patientSuccessToast').wait_for(state='detached',timeout=6500)
            assert not errors,errors
            print('PASS: stays on registration; one-click receipt printing without a tab; success/error notices; automatic dismissal; no duplicate in-flight save; invalid form preserved; receipt link fallback.')
            browser.close()

if __name__=='__main__':
    raise SystemExit(DiscoverRunner(verbosity=1,interactive=False).run_tests(['__main__.RegistrationBrowserTest.runTest']))
