"""Pathology billing "Hold": park a bill, list, resume once, discard; never bills or deletes."""
import json
from decimal import Decimal

from django.test import Client, TestCase, override_settings
from django.urls import reverse

from hospital.models import Admin, HeldTestBill, Log, Patient, Service, TestBill, User, UserPermission


@override_settings(ROOT_URLCONF='pulse_hms.hospital_test_urls')
class HeldTestBillTests(TestCase):
    def setUp(self):
        self.admin = Admin.objects.create(username='hold-admin', password='unused')
        self.sign_in(self.admin.pk, 'admin')
        self.patient = Patient.objects.create(name='Hold Patient', age=40, gender='Female', phone='01700000000',
                                              daily_patient_id=3, created_at='2026-11-26 09:00:00')
        self.cbc = Service.objects.create(name='CBC', type='test', price=600)
        self.rbs = Service.objects.create(name='RBS', type='test', price=250.5)

    def sign_in(self, user_id, role):
        session = self.client.session
        session['user_id'], session['role'] = user_id, role
        session.save()

    def hold(self, **overrides):
        payload = {'patient_id': self.patient.pk, 'test_ids': [str(self.cbc.pk), str(self.rbs.pk)],
                   'subtotal': '1.00', 'discount_source': 'percentage', 'discount_value': '10',
                   'received_amount': '500', 'payment_method': 'Bkash', 'referred_by': 'Self',
                   'note': 'Waiting for sample'}
        payload.update(overrides)
        return self.client.post(reverse('hold_test_bill'), json.dumps(payload), content_type='application/json')

    def test_hold_saves_a_draft_with_server_prices_and_logs_it(self):
        response = self.hold()
        self.assertEqual(response.status_code, 200, response.content)
        data = response.json()
        self.assertTrue(data['success'])
        self.assertEqual(data['open_count'], 1)
        hold = HeldTestBill.objects.get()
        self.assertEqual(hold.status, 'held')
        self.assertEqual(hold.patient, self.patient)
        self.assertEqual(hold.patient_name, 'Hold Patient')
        self.assertEqual(sorted(hold.test_ids), sorted([self.cbc.pk, self.rbs.pk]))
        # The subtotal comes from the catalogue, never from the browser.
        self.assertEqual(hold.subtotal, Decimal('850.50'))
        self.assertEqual((hold.discount_source, hold.discount_value), ('percentage', Decimal('10.00')))
        self.assertEqual((hold.received_amount, hold.payment_method), (Decimal('500.00'), 'Bkash'))
        self.assertEqual((hold.referred_by, hold.note, hold.held_by), ('Self', 'Waiting for sample', 'hold-admin'))
        self.assertFalse(TestBill.objects.exists())  # holding never creates a bill
        self.assertTrue(Log.objects.filter(action__startswith=f'Pathology bill held #{hold.pk}').exists())

    def test_hold_rejects_invalid_input(self):
        cases = [
            ({'test_ids': []}, 'Select at least one test'),
            ({'test_ids': ['999999']}, 'no longer in the catalogue'),
            ({'test_ids': ['abc']}, 'not valid'),
            ({'received_amount': '-5'}, 'cannot be negative'),
            ({'discount_value': '150'}, 'cannot be more than 100'),
            ({'patient_id': 999999}, 'patient was not found'),
        ]
        for overrides, message in cases:
            with self.subTest(overrides=overrides):
                response = self.hold(**overrides)
                self.assertEqual(response.status_code, 400)
                self.assertIn(message, response.json()['error'])
        self.assertFalse(HeldTestBill.objects.exists())
        self.assertEqual(self.client.get(reverse('hold_test_bill')).status_code, 405)

    def test_unknown_payment_method_falls_back_to_cash(self):
        self.hold(payment_method='Gold')
        self.assertEqual(HeldTestBill.objects.get().payment_method, 'Cash')

    def test_list_shows_only_open_holds(self):
        self.hold()
        self.hold(note='Second')
        closed = HeldTestBill.objects.order_by('pk').first()
        self.client.post(reverse('discard_held_test_bill', args=[closed.pk]))
        holds = self.client.get(reverse('held_test_bills')).json()['holds']
        self.assertEqual([hold['note'] for hold in holds], ['Second'])
        self.assertEqual(holds[0]['patient_name'], 'Hold Patient')
        self.assertEqual(holds[0]['test_count'], 2)
        self.assertEqual(holds[0]['subtotal'], '850.50')

    def test_resume_returns_the_bill_once(self):
        self.hold()
        hold = HeldTestBill.objects.get()
        response = self.client.post(reverse('resume_held_test_bill', args=[hold.pk]))
        self.assertEqual(response.status_code, 200)
        bill = response.json()['bill']
        self.assertEqual(sorted(bill['test_ids']), sorted([str(self.cbc.pk), str(self.rbs.pk)]))
        self.assertEqual((bill['discount_source'], bill['discount_value'], bill['received_amount']), ('percentage', '10.00', '500.00'))
        hold.refresh_from_db()
        self.assertEqual((hold.status, hold.closed_by), ('resumed', 'hold-admin'))
        self.assertIsNotNone(hold.closed_at)
        # A second counter cannot resume the same bill.
        again = self.client.post(reverse('resume_held_test_bill', args=[hold.pk]))
        self.assertEqual(again.status_code, 409)
        self.assertIn('already resumed by hold-admin', again.json()['error'])
        self.assertEqual(self.client.get(reverse('resume_held_test_bill', args=[hold.pk])).status_code, 405)

    def test_discard_closes_without_deleting(self):
        self.hold()
        hold = HeldTestBill.objects.get()
        self.assertEqual(self.client.post(reverse('discard_held_test_bill', args=[hold.pk])).json()['open_count'], 0)
        hold.refresh_from_db()
        self.assertEqual(hold.status, 'discarded')
        self.assertEqual(self.client.post(reverse('resume_held_test_bill', args=[hold.pk])).status_code, 409)
        self.assertEqual(self.client.post(reverse('discard_held_test_bill', args=[99999])).status_code, 404)
        self.assertTrue(Log.objects.filter(action__startswith=f'Pathology held bill #{hold.pk} discarded').exists())

    def test_staff_need_the_test_billing_grant(self):
        self.hold()
        hold = HeldTestBill.objects.get()
        staff = User.objects.create(username='front-desk', email='desk@example.com', password='unused')
        self.client = Client()  # staff sign in with their own session
        self.sign_in(staff.pk, 'user')
        for url, method in [(reverse('held_test_bills'), 'get'), (reverse('hold_test_bill'), 'post'),
                            (reverse('resume_held_test_bill', args=[hold.pk]), 'post'),
                            (reverse('discard_held_test_bill', args=[hold.pk]), 'post')]:
            with self.subTest(url=url):
                self.assertNotEqual(getattr(self.client, method)(url).status_code, 200)
        UserPermission.objects.create(user=staff, page_key='test_billing')
        self.client = Client()  # staff sign in with their own session
        self.sign_in(staff.pk, 'user')
        granted = self.client.get(reverse('held_test_bills'))
        self.assertEqual(granted.status_code, 200, granted.content)
        hold.refresh_from_db()
        self.assertEqual(hold.status, 'held')

    def test_billing_page_has_hold_controls(self):
        html = self.client.get(reverse('test_billing')).content.decode()
        for marker in ('id="holdBillBtn"', 'id="openHeldBills"', 'id="heldBillsDialog"', 'id="holdBillDialog"',
                       'test-billing-holds.js', 'window.PathologyBilling', 'Bill Summary',
                       f'data-hold-resume-url="{reverse("resume_held_test_bill", args=[0])}"'):
            self.assertIn(marker, html)
