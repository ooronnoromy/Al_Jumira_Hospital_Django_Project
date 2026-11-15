import os, sys, mimetypes
from pathlib import Path
from urllib.parse import urlparse
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
os.environ['USE_SQLITE']='1'
os.environ['DATABASE_URL']=''
os.environ.setdefault('DJANGO_SETTINGS_MODULE','pulse_hms.settings')
import django
django.setup()
from django.test.runner import DiscoverRunner
from django.contrib.staticfiles import finders
from django.urls import reverse
from hospital.test_additional_tests import AdditionalTestBillingTests
from playwright.sync_api import sync_playwright

class PopupBrowserTest(AdditionalTestBillingTests):
    def runTest(self):
        html=self.client.get(self.url,{'bill_date':'2026-11-15'}).content
        fragment=self.client.get(self.url,{'add_to_bill':self.original.pk,'popup':'1'}).content
        details=self.client.get(reverse('test_bill_details',args=[self.original.pk])).json()
        success=self.add_tests(popup='1').json()
        errors=[]
        posts=[]
        with sync_playwright() as pw:
            browser=pw.chromium.launch(channel='chrome',headless=True)
            context=browser.new_context(viewport={'width':1440,'height':1000})
            def serve(route):
                req=route.request
                path=urlparse(req.url).path
                if path.startswith('/static/'):
                    f=finders.find(path[8:])
                    route.fulfill(status=200 if f else 404,body=Path(f).read_bytes() if f else b'',content_type=(mimetypes.guess_type(f)[0] or 'application/octet-stream') if f else 'text/plain')
                elif req.method=='POST':
                    posts.append(req.post_data_buffer)
                    route.fulfill(json=success)
                elif 'popup=1' in req.url: route.fulfill(body=fragment,content_type='text/html')
                elif path==reverse('test_bill_details',args=[self.original.pk]):route.fulfill(json=details)
                else: route.fulfill(body=html,content_type='text/html')
            context.route('http://billing.test/**',serve)
            page=context.new_page()
            page.on('pageerror',lambda e:errors.append(str(e)))
            page.goto('http://billing.test'+self.url+'?bill_date=2026-11-15')
            original=page.url
            page.locator('.bill-details-btn').first.click()
            add=page.locator('#billDetailsAddTests')
            add.wait_for(state='visible')
            assert add.bounding_box()['x'] < page.locator('#billDetailsStatus').bounding_box()['x']
            add.click()
            page.locator('#additionalTestSearch').fill('ABO')
            assert page.locator('#additionalTestsDialog .additional-test-option:visible').count()==1
            page.locator('#additionalTestsDialog input[name="test_ids"]:not([disabled])').check()
            assert page.locator('#additionalSubtotal').inner_text()=='Tk 150.00'
            page.locator('#additionalDiscount').fill('10')
            page.locator('#additionalReceived').fill('100')
            assert page.locator('#additionalDue').inner_text()=='Tk 40.00'
            page.locator('#saveAdditionalTests').click()
            page.locator('.additional-success-text').wait_for()
            assert len(posts)==1
            assert page.url==original
            page.get_by_role('button',name='Done',exact=True).click()
            assert page.locator('#billDetailsModal').is_visible()
            assert page.locator('#billDetailsAddTests').evaluate('el=>el===document.activeElement')
            page.keyboard.press('Escape')
            page.locator('#billDetailsModal').wait_for(state='hidden')
            page.set_viewport_size({'width':390,'height':844})
            page.locator('.bill-details-btn').first.click()
            add.click()
            page.locator('#additionalTestSearch').wait_for()
            assert page.locator('#additionalTestsDialog').evaluate('el=>el.scrollWidth<=el.clientWidth')
            page.keyboard.press('Escape')
            assert not page.locator('#additionalTestsDialog').evaluate('el=>el.open')
            assert not errors,errors
            browser.close()
        print('PASS: header placement, popup loading, search, totals, save without navigation, focus restoration, Escape and mobile layout.')

if __name__=='__main__':
    raise SystemExit(DiscoverRunner(verbosity=1,interactive=False).run_tests(['__main__.PopupBrowserTest.runTest']))
