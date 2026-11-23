from unittest.mock import patch

from django.test import Client, TestCase
from django.urls import reverse

from care.models import ClinicSetting
from .discharge_billing import bill_version
from .models import Admin, Admission, DischargeBill, Log, Patient, User, UserPermission
from .procedure_counts import SETTING_KEY, configuration, donut_svg, percent_text, procedure_summary
from .test_discharge_billing import NEW_BILL


class ProcedureCountsTests(TestCase):
    def setUp(self):
        admin = Admin.objects.create(username='count-admin', password='unused')
        session = self.client.session
        session['user_id'], session['role'] = admin.pk, 'admin'
        session.save()
        self.patient = Patient.objects.create(name='Private synthetic patient', age=30, created_at='2026-11-10')

    def bill(self, kind='NVD'):
        admission = Admission.objects.create(patient=self.patient, admission_date='2026-11-10', ward='Test',
                                             room_number='TEST', bed_number='TEST', reason='Test', created_at='2026-11-10')
        self.client.post(reverse('discharge_bill_print', args=[admission.pk]),
                         {**NEW_BILL, 'delivery_type': kind, 'other_reason': 'General Treatment' if kind == 'Other' else ''})
        return DischargeBill.objects.get(admission=admission)

    def save_starting(self, **changes):
        return self.client.post(reverse('save_procedure_counts'),
                                {'start_nvd': '100', 'start_lucs': '50', 'start_other': '20',
                                 'version': procedure_summary()['version'], **changes})

    def totals(self):
        return {item['key']: item['total'] for item in procedure_summary()['items']}

    def test_setup_counts_history_once_and_later_bills_automatically(self):
        old = self.bill()
        self.assertFalse(procedure_summary()['configured'])
        self.save_starting()
        self.assertEqual(self.totals(), {'nvd': 100, 'lucs': 50, 'other': 20})
        bill = self.bill()
        self.bill('LUCS')
        self.bill('Other')
        self.assertEqual(self.totals(), {'nvd': 101, 'lucs': 51, 'other': 21})
        self.client.get(reverse('saved_discharge_bill_print', args=[bill.pk]))
        self.client.post(reverse('discharge_bill_print', args=[bill.admission_id]), NEW_BILL)
        self.assertEqual(self.totals()['nvd'], 101)
        self.client.post(reverse('update_discharge_bill', args=[bill.pk]),
                         {**NEW_BILL, 'delivery_type': 'LUCS', 'updated_at': bill.updated_at, 'version': bill_version(bill)})
        self.assertEqual(self.totals(), {'nvd': 100, 'lucs': 52, 'other': 21})
        # Editing a historical bill does not add it a second time to the supplied history.
        old.remarks = 'Delivery type: LUCS'
        old.save(update_fields=['remarks'])
        self.assertEqual(self.totals()['lucs'], 52)

    def test_corrections_keep_cutoff_and_additions_and_reject_stale_forms(self):
        self.save_starting()
        config_before = configuration(ClinicSetting.objects.get(pk=SETTING_KEY))
        self.bill('NVD')
        stale = procedure_summary()['version']
        self.save_starting(start_nvd='120')
        self.assertEqual(self.totals()['nvd'], 121)
        config_after = configuration(ClinicSetting.objects.get(pk=SETTING_KEY))
        self.assertEqual(config_after['cutoff'], config_before['cutoff'])
        response = self.save_starting(start_nvd='999', version=stale)
        self.assertIn('Another+administrator', response['Location'])
        self.assertEqual(self.totals()['nvd'], 121)
        self.assertTrue(Log.objects.filter(action__startswith='Delivery/admission starting counts updated').exists())

    def test_invalid_counts_and_audit_failure_never_save(self):
        for value in ('', '-1', '1.5', 'NaN', '1e2', '1000000001', '9' * 100):
            with self.subTest(value=value):
                self.save_starting(start_nvd=value)
                self.assertFalse(ClinicSetting.objects.filter(pk=SETTING_KEY).exists())
        with patch('hospital.legacy_views.add_system_log', side_effect=RuntimeError('audit failed')):
            with self.assertRaises(RuntimeError):
                self.save_starting()
        self.assertFalse(ClinicSetting.objects.filter(pk=SETTING_KEY).exists())

    def test_admin_only_post_and_csrf(self):
        self.assertEqual(self.client.get(reverse('save_procedure_counts')).status_code, 405)
        guarded = Client(enforce_csrf_checks=True)
        guarded.cookies = self.client.cookies.copy()
        response = guarded.post(reverse('save_procedure_counts'),
                                {'start_nvd': '100', 'start_lucs': '50', 'start_other': '20',
                                 'version': procedure_summary()['version']},
                                HTTP_X_REQUESTED_WITH='XMLHttpRequest')
        self.assertEqual(response.status_code, 403)
        self.assertFalse(ClinicSetting.objects.filter(pk=SETTING_KEY).exists())
        user = User.objects.create(username='count-staff', password='unused')
        UserPermission.objects.create(user=user, page_key='admin_portal')
        session = self.client.session
        session['user_id'], session['role'] = user.pk, 'user'
        session.save()
        self.save_starting()
        self.assertFalse(ClinicSetting.objects.filter(pk=SETTING_KEY).exists())
        self.client.session.flush()
        self.save_starting()
        self.assertFalse(ClinicSetting.objects.filter(pk=SETTING_KEY).exists())

    def test_all_three_displays_match_and_public_page_has_no_patient_details(self):
        guest = Client()
        self.assertNotContains(guest.get('/'), 'id="public-procedure-title"')
        self.save_starting()
        self.bill('NVD')
        for url in (reverse('admin_portal'), reverse('dashboard'), '/'):
            response = self.client.get(url)
            self.assertContains(response, 'data-procedure="nvd"')
            self.assertContains(response, 'class="pc-number">101</strong>')
            self.assertContains(response, 'class="pc-number">50</strong>')
            if url == '/':
                self.assertNotContains(response, 'data-procedure="other"')
            else:
                self.assertContains(response, 'class="pc-number">20</strong>')
        public = guest.get('/')
        self.assertContains(public, 'class="pc-number">101</strong>')
        self.assertNotContains(public, self.patient.name)
        self.assertNotContains(public, 'start_nvd')
        self.assertNotContains(public, 'hospital_procedure_counts')
        self.assertNotContains(public, 'Other admissions')

    def test_shares_rate_and_donut(self):
        self.save_starting(start_nvd='300', start_lucs='100', start_other='0')
        summary = procedure_summary()
        self.assertEqual([item['share_text'] for item in summary['items']], ['75%', '25%', '0%'])
        self.assertEqual(summary['normal_rate_text'], '75%')
        self.assertEqual(summary['grand_total'], 400)
        # The empty category draws no segment; the others have a gap and a hover title.
        self.assertEqual(str(summary['donut']).count('class="pc-donut-segment'), 2)
        self.assertIn('<title>Normal Delivery: 300 (75%)</title>', str(summary['donut']))
        self.assertIn('aria-label="Normal Delivery 75%, C-Section 25%"', str(summary['delivery_donut']))
        self.assertIn('>75%</text>', str(summary['delivery_donut']))
        dashboard = self.client.get(reverse('dashboard'))
        self.assertContains(dashboard, 'class="pc-donut"')
        self.assertContains(dashboard, '<strong class="pc-rate">75%</strong>')
        self.assertContains(dashboard, 'class="pc-bar-fill" width="75.00"')
        public = Client().get('/')
        self.assertContains(public, 'aria-label="Normal Delivery 75%, C-Section 25%"')
        self.assertContains(public, '400 deliveries at Al-Jumira Hospital')
        # The numbers sit in the text column; the old photo badge is not shown with them.
        self.assertNotContains(public, 'mx-hero-badge')

    def test_percent_text_and_donut_escaping(self):
        self.assertEqual(percent_text(None), '—')
        self.assertEqual(percent_text(0), '0%')
        self.assertEqual(percent_text(0.04), '<0.1%')
        self.assertEqual(percent_text(33.333), '33.3%')
        self.assertEqual(percent_text(100), '100%')
        svg = str(donut_svg([dict(key='nvd', label='<b>', total=1)], '1', 'X'))
        self.assertNotIn('<b>', svg)
        self.assertIn('stroke-dasharray="100.000 0.000"', svg)
        empty = str(donut_svg([dict(key='nvd', label='Normal Delivery', total=0)], '0', 'TOTAL'))
        self.assertNotIn('pc-donut-segment', empty)

    def test_public_band_sits_below_hero_and_ticker_has_no_label(self):
        self.save_starting(start_nvd='300', start_lucs='100', start_other='0')
        public = Client().get('/')
        html = public.content.decode()
        # The numbers are a band after the hero section, not inside it (the photo stays clear).
        hero_end = html.index('</section>', html.index('class="mx-hero"'))
        self.assertGreater(html.index('class="care-container pc-showcase"'), hero_end)
        self.assertContains(public, 'class="pc-number">400</strong>')
        self.assertContains(public, 'Total deliveries')
        self.assertContains(public, 'css/home-hero.css')
        self.assertContains(public, 'care-numbers.js')
        self.assertNotContains(public, 'mx-ticker-label')
        # Without configured counts the ticker CSS still loads but the numbers script does not.
        ClinicSetting.objects.filter(pk=SETTING_KEY).delete()
        plain = Client().get('/')
        self.assertContains(plain, 'css/home-hero.css')
        self.assertNotContains(plain, 'care-numbers.js')
        self.assertNotContains(plain, 'pc-showcase')
