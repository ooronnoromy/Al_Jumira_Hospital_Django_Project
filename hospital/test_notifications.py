"""Notification bell feed: late test results, held bills, low stock, access and idle sign-out."""
import time
from datetime import timedelta

from django.core.cache import cache
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from care.models import ClinicSetting

from .legacy_views import current_app_datetime
from .models import (Admin, HeldTestBill, Log, MedicineTransaction, Patient, Service, TestBill, TestBillItem, TestBillReturn,
                     User, UserPermission)
from .notification_settings import DEFAULTS, SETTING_KEY, get_notification_settings
from .notifications import age_text


@override_settings(ROOT_URLCONF='pulse_hms.hospital_test_urls')
class NotificationFeedTests(TestCase):
    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)
        self.patient = Patient.objects.create(name='Rahim Uddin', age=40, gender='Male', phone='01700000000')
        self.sign_in(Admin.objects.create(username='bell-admin', password='unused'), 'admin')

    def sign_in(self, account, role):
        session = self.client.session
        session['user_id'] = account.pk
        session['role'] = role
        session.save()

    def staff(self, *pages):
        user = User.objects.create(username='bell-staff', password='unused')
        for page in pages:
            UserPermission.objects.create(user=user, page_key=page)
        self.sign_in(user, 'user')

    def bill(self, minutes, results=('',), status='Pending'):
        number = TestBill.objects.count() + 1
        created = (current_app_datetime() - timedelta(minutes=minutes)).strftime('%Y-%m-%d %H:%M:%S')
        bill = TestBill.objects.create(invoice_no=f'INV-{number}', patient=self.patient, sample_status=status, created_at=created)
        for index, result in enumerate(results):
            TestBillItem.objects.create(test_bill=bill, test_name=f'Test {index + 1}', result_value=result)
        return bill

    def feed(self):
        response = self.client.get(reverse('notification_feed'))
        self.assertEqual(response.status_code, 200)
        return response.json()['notifications']

    def test_result_is_late_only_after_one_hour(self):
        self.bill(58)
        late = self.bill(61)
        found = self.feed()
        self.assertEqual([item['id'] for item in found], [f'late-result-{late.pk}'])
        self.assertTrue(found[0]['popup'])
        self.assertIn('Rahim Uddin', found[0]['detail'])
        self.assertIn('Sample not collected', found[0]['when'])
        self.assertIn(f'selected_item={late.testbillitem_set.get().pk}', found[0]['url'])
        self.assertEqual(self.client.get(found[0]['url']).status_code, 200)

    def test_only_missing_results_are_listed_and_entering_them_clears_it(self):
        bill = self.bill(90, results=('12.5', None, '  '), status='Collected')
        found = self.feed()
        self.assertEqual(found[0]['title'], '2 test results not entered')
        self.assertEqual(found[0]['text'], 'Test 2, Test 3')
        self.assertNotIn('Sample', found[0]['when'])
        bill.testbillitem_set.update(result_value='Normal')
        self.assertEqual(self.feed(), [])

    def test_returned_delivered_and_old_bills_are_ignored(self):
        self.bill(90, status='Returned')
        self.bill(90, status='Delivered')
        self.bill(8 * 24 * 60)
        returned = self.bill(90)
        TestBillReturn.objects.create(return_no='R-1', test_bill=returned, invoice_no=returned.invoice_no,
            patient_id=self.patient.pk, patient_name='Rahim Uddin', return_date='2026-12-25', created_at='2026-12-25 10:00:00')
        self.assertEqual(self.feed(), [])
        no_status = self.bill(90, status=None)
        self.assertEqual([item['id'] for item in self.feed()], [f'late-result-{no_status.pk}'])

    def test_held_bills_and_low_stock_stay_in_the_bell(self):
        HeldTestBill.objects.create(patient_name='A', held_at=timezone.now() - timedelta(minutes=45))
        HeldTestBill.objects.create(patient_name='B', held_at=timezone.now() - timedelta(minutes=5))
        self.client.post(reverse('medicine_stock_dashboard'), dict(medicine_name='Napa', supplier='S', batch_no='B1',
            box_quantity=0, strip_quantity=4, strips_per_box=10, strip_price=5, box_price=50, purchase_amount=20,
            transaction_date='2026-12-25'))
        self.assertTrue(MedicineTransaction.objects.exists())
        found = {item['kind']: item for item in self.feed()}
        self.assertEqual(found['held']['title'], '1 test bill on hold')
        self.assertEqual(found['stock']['title'], '1 medicine is running low')
        self.assertFalse(found['held']['popup'] or found['stock']['popup'])
        self.assertContains(self.client.get(found['stock']['url']), 'Napa')

    def test_staff_get_only_their_own_pages(self):
        self.bill(90)
        HeldTestBill.objects.create(held_at=timezone.now() - timedelta(minutes=45))
        self.staff('test_billing')
        self.assertEqual([item['kind'] for item in self.feed()], ['held'])
        self.assertContains(self.client.get(reverse('test_billing')), 'data-notify-bell')

    def test_staff_without_a_related_page_are_refused_and_see_no_bell(self):
        self.staff('daily_expenses')
        response = self.client.get(reverse('notification_feed'), headers={'X-Requested-With': 'XMLHttpRequest'})
        self.assertEqual(response.status_code, 403)
        self.assertNotContains(self.client.get(reverse('daily_expenses')), 'data-notify-bell')

    def test_signed_out_gets_nothing(self):
        self.client.logout()
        self.assertEqual(self.client.get(reverse('notification_feed')).status_code, 401)

    def test_bell_is_on_every_top_bar_but_not_inside_the_frame(self):
        for name in ('dashboard', 'medicine_dashboard', 'medicine_sales'):
            with self.subTest(name=name):
                self.assertContains(self.client.get(reverse(name)), 'data-notify-bell', count=1)
        self.assertNotContains(self.client.get(reverse('medicine_dashboard'), {'_workspace': 'content'}), 'data-notify-bell')

    @override_settings(SESSION_IDLE_SECONDS=1800)
    def test_polling_does_not_keep_an_unattended_session_alive(self):
        session = self.client.session
        session['idle:last'] = before = int(time.time()) - 1000
        session.save()
        self.feed()
        self.assertEqual(self.client.session['idle:last'], before)
        self.client.get(reverse('medicine_dashboard'))
        self.assertGreater(self.client.session['idle:last'], before)

    def test_age_text(self):
        for minutes, text in ((61, '1 hr 1 min'), (120, '2 hr'), (1440, '1 day'), (3000, '2 days 2 hr')):
            self.assertEqual(age_text(timedelta(minutes=minutes)), text)


class NotificationSettingsTests(NotificationFeedTests):
    """The feed tests above run again here with the default settings saved, then with changes."""

    def setUp(self):
        super().setUp()
        self.save(**{})

    def save(self, **changes):
        data = {key: '1' if value is True else value for key, value in {**DEFAULTS, 'tests_off': '', 'email_to': '', **changes}.items() if value is not False}
        return self.client.post(reverse('notification_settings'), data)

    def test_waiting_time_and_popups_follow_the_settings(self):
        self.bill(20)
        self.assertEqual(self.feed(), [])
        response = self.save(late_hours=0, late_minutes=15, late_popup=False, max_popups=5)
        self.assertEqual(response.status_code, 302)
        self.assertContains(self.client.get(response['Location']), 'Notification settings saved.')
        self.assertFalse(self.feed()[0]['popup'])
        self.assertEqual(self.client.get(reverse('notification_feed')).json()['max_popups'], 5)
        self.assertTrue(Log.objects.filter(action__contains='late_minutes 0 -> 15').exists())
        self.save(late_on=False)
        self.assertEqual(self.feed(), [])

    def test_a_test_can_be_switched_off_and_on_again(self):
        cbc = Service.objects.create(name='CBC', type='test', price=1, test_category='HEMATOLOGY')
        tsh = Service.objects.create(name='TSH', type='test', price=1, test_category='N/A')
        both, only_cbc = self.bill(90, results=('', '')), self.bill(90)
        for item, service in zip(both.testbillitem_set.order_by('pk'), (cbc, tsh)):
            item.service, item.test_name = service, service.name
            item.save()
        only_cbc.testbillitem_set.update(service=cbc)
        unlinked = self.bill(90)  # an item without a catalogue test is always announced
        self.assertEqual(len(self.feed()), 3)
        self.save(tests_off=str(cbc.pk))
        found = {item['id']: item for item in self.feed()}
        self.assertEqual(set(found), {f'late-result-{both.pk}', f'late-result-{unlinked.pk}'})
        self.assertEqual(found[f'late-result-{both.pk}']['text'], 'TSH')
        self.assertTrue(Log.objects.filter(action__contains='tests turned off: CBC').exists())
        page = self.client.get(reverse('notification_settings'))
        self.assertContains(page, 'Hematology')
        self.assertRegex(page.content.decode(), rf'data-test-id="{cbc.pk}"\s*>')
        self.assertRegex(page.content.decode(), rf'data-test-id="{tsh.pk}"\s*checked>')
        # A page without its script posts no list: the saved choice must stay.
        self.client.post(reverse('notification_settings'), {k: v for k, v in DEFAULTS.items() if k not in ('tests_off', 'email_to') and v is not False})
        self.assertEqual(get_notification_settings()['tests_off'], [cbc.pk])
        self.save()
        self.assertEqual(len(self.feed()), 3)

    def test_held_settings(self):
        HeldTestBill.objects.create(held_at=timezone.now() - timedelta(minutes=12))
        self.assertEqual(self.feed(), [])
        self.save(held_minutes=10, held_popup=True)
        self.assertTrue(self.feed()[0]['popup'])

    def test_wrong_values_are_refused_and_nothing_is_saved(self):
        for changes in ({'late_hours': 0, 'late_minutes': 2}, {'late_hours': 'x'}, {'held_minutes': 0}, {'max_popups': 9}, {'tests_off': '1,x'}):
            with self.subTest(changes=changes):
                self.assertContains(self.save(**changes), 'Nothing was saved', status_code=400)
                self.assertEqual(get_notification_settings(), DEFAULTS)

    def test_restore_defaults_and_damaged_value(self):
        self.save(late_hours=5)
        self.client.post(reverse('notification_settings'), {'action': 'reset', 'late_hours': 'x'})
        self.assertEqual(get_notification_settings(), DEFAULTS)
        for value in ('{broken', '[1]', '{"late_hours": 99}'):
            ClinicSetting.objects.filter(pk=SETTING_KEY).update(value=value)
            self.assertEqual(get_notification_settings(), DEFAULTS)

    def test_only_administrators_can_open_or_save(self):
        self.staff('admin_portal', 'dashboard')
        self.assertEqual(self.client.get(reverse('notification_settings')).status_code, 302)
        self.assertEqual(self.save(late_hours=9).status_code, 302)
        self.assertEqual(get_notification_settings(), DEFAULTS)
