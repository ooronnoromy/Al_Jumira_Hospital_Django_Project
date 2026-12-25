"""Refund approval: staff ask, an administrator decides, and only then is a return saved, once."""
import json
from datetime import timedelta
from decimal import Decimal

from django.core import mail
from django.core.cache import cache
from django.db import IntegrityError, transaction
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from care.models import ClinicSetting

from .models import (Admin, Log, MedicineReturn, MedicineSale, MedicineSaleItem, MedicineTransaction, Patient,
                     PatientVisitReturn, RefundRequest, TestBill, TestBillReturn, User, UserPermission)
from .notification_settings import DEFAULTS, SETTING_KEY, get_notification_settings


@override_settings(ROOT_URLCONF='pulse_hms.hospital_test_urls')
class RefundApprovalTests(TestCase):
    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)
        self.admin = self.sign_in(Admin.objects.create(username='owner', password='x'), 'admin')
        self.staff = self.staff_client('rina', 'test_return', 'visit_return', 'medicine_return')
        self.patient = Patient.objects.create(name='Rahim Uddin', age=40, gender='Male', phone='017', daily_patient_id=7,
                                              doctor_fee=800, doctor_paid_amount=500, doctor_due_amount=300)
        self.bill = TestBill.objects.create(invoice_no='TB-1', patient=self.patient, subtotal=1000, total_amount=1000,
                                            received_amount=600, due_amount=400, created_at='2026-12-25 10:00:00')
        self.sale = MedicineSale.objects.create(invoice_no='MS-1', customer_name='Karim', grand_total=200, received_amount=200,
                                                sale_date='2026-12-25', created_at='2026-12-25 10:00:00')
        self.item = MedicineSaleItem.objects.create(sale=self.sale, medicine_name='Napa', batch_no='B1', unit_type='strip',
                                                    quantity=10, unit_price=20, line_total=200)
        self.set(refund_approval=True)

    def sign_in(self, account, role):
        client = Client()
        session = client.session
        session['user_id'], session['role'] = account.pk, role
        session.save()
        return client

    def staff_client(self, name, *pages):
        user = User.objects.create(username=name, password='x')
        for page in pages:
            UserPermission.objects.create(user=user, page_key=page)
        return self.sign_in(user, 'user')

    def set(self, **changes):
        ClinicSetting.objects.update_or_create(pk=SETTING_KEY, defaults={'value': json.dumps({**DEFAULTS, **changes})})

    def ask(self, client=None, amount='600', reason='Wrong test', **extra):
        return (client or self.staff).post(reverse('test_return'), {
            'test_bill_id': self.bill.pk, 'refund_amount': amount, 'reason': reason, **extra}, follow=True)

    def sell_back(self, quantity, client=None, **extra):
        return (client or self.staff).post(reverse('medicine_return'), {
            'sale_id': self.sale.pk, 'reason': 'Not needed', 'sale_item_id': self.item.pk,
            f'return_qty_{self.item.pk}': quantity, **extra}, follow=True)

    def decide(self, decision='approve', note='', client=None):
        row = RefundRequest.objects.latest('pk')
        return (client or self.admin).post(reverse('decide_refund', args=[row.pk]), {'decision': decision, 'note': note}, follow=True)

    def feed(self, client):
        found = client.get(reverse('notification_feed')).json()['notifications']
        return [item for item in found if item['kind'] == 'refund']

    def test_test_bill_from_request_to_payment(self):
        self.assertContains(self.staff.get(reverse('test_return'), {'bill_id': self.bill.pk}), 'Send for approval')
        self.assertContains(self.ask(), 'Do not give any money')
        self.bill.refresh_from_db()
        self.assertEqual((self.bill.total_amount, TestBillReturn.objects.count()), (1000, 0))
        self.assertEqual(self.feed(self.admin)[0]['title'], 'Approve a refund of Tk 600.00?')
        self.assertEqual(self.feed(self.staff), [])
        page = self.admin.get(reverse('refund_approvals'))
        for text in ('TB-1', 'Wrong test', 'rina', 'Rahim Uddin'):
            self.assertContains(page, text)

        row = RefundRequest.objects.get()
        self.assertContains(self.ask(refund_request=row.pk), 'not waiting to be paid')  # not approved yet
        self.decide()
        self.assertEqual(self.feed(self.admin), [])
        self.assertIn('Refund approved', self.feed(self.staff)[0]['title'])
        self.assertContains(self.staff.get(reverse('test_return')), 'Refund paid')
        self.assertEqual(TestBillReturn.objects.count(), 0)

        self.ask(refund_request=row.pk, reason='Changed by the page')
        saved = TestBillReturn.objects.get()
        self.assertEqual((saved.refund_amount, saved.reason, saved.original_due_amount), (600, 'Wrong test', 400))
        row.refresh_from_db()
        self.assertEqual((row.status, row.return_no, row.closed_by, row.decided_by), ('paid', saved.return_no, 'rina', 'owner'))
        self.ask(refund_request=row.pk)  # double click
        self.assertEqual(TestBillReturn.objects.count(), 1)
        self.assertEqual(self.feed(self.staff), [])
        self.assertContains(self.admin.get(reverse('refund_approvals'), {'status': 'paid'}), saved.return_no)
        actions = ' '.join(Log.objects.values_list('action', flat=True))
        for step in ('sent', 'approved', 'paid'):
            self.assertIn(f'Refund request {step}', actions)

    def test_visit_from_request_to_payment(self):
        data = {'patient_id': self.patient.pk, 'refund_amount': '500', 'reason': 'Doctor absent'}
        self.staff.post(reverse('visit_return'), data)
        self.assertEqual(PatientVisitReturn.objects.count(), 0)
        self.decide()
        self.assertContains(self.staff.get(reverse('visit_return')), 'Refund paid')
        self.staff.post(reverse('visit_return'), {**data, 'refund_request': RefundRequest.objects.get().pk})
        self.assertEqual(PatientVisitReturn.objects.get().refund_amount, 500)
        self.patient.refresh_from_db()
        self.assertEqual(self.patient.patient_status, 'Returned')

    def test_medicine_from_request_to_payment(self):
        self.sell_back(3)
        row = RefundRequest.objects.get()
        self.assertEqual((row.amount, row.items[0]['quantity'], MedicineTransaction.objects.count()), (Decimal('60'), 3, 0))
        self.decide()
        page = self.staff.get(reverse('medicine_return'))
        self.assertContains(page, f'name="return_qty_{self.item.pk}" value="3"')
        self.sell_back(4, refund_request=row.pk)  # more than approved
        self.assertEqual(MedicineReturn.objects.count(), 0)
        row.refresh_from_db()
        self.assertEqual(row.status, 'cancelled')
        self.sell_back(3)
        self.decide()
        for _ in range(2):
            self.sell_back(3, refund_request=RefundRequest.objects.latest('pk').pk)
        self.assertEqual(MedicineReturn.objects.get().refund_amount, 60)
        self.assertEqual(MedicineTransaction.objects.get(transaction_type='in').quantity, 3)

    def test_changed_bill_needs_a_new_request(self):
        self.ask()
        self.decide()
        TestBill.objects.update(received_amount=1000, due_amount=0)
        row = RefundRequest.objects.get()
        self.assertContains(self.ask(refund_request=row.pk), 'nothing was refunded')
        row.refresh_from_db()
        self.assertEqual((row.status, TestBillReturn.objects.count()), ('cancelled', 0))
        self.ask(amount='1000')
        self.assertEqual(RefundRequest.objects.filter(status='pending').count(), 1)

    def test_approved_amount_cannot_be_changed(self):
        self.ask(amount='100')
        self.decide()
        self.ask(amount='600', refund_request=RefundRequest.objects.get().pk)
        self.assertEqual(TestBillReturn.objects.count(), 0)

    def test_one_open_request_per_bill(self):
        self.ask()
        self.assertContains(self.ask(), 'already has a refund request')
        self.assertEqual(RefundRequest.objects.count(), 1)
        with self.assertRaises(IntegrityError), transaction.atomic():
            RefundRequest.objects.create(kind='test', object_id=self.bill.pk, reference='x', amount=1, reason='x')

    def test_reject_needs_a_reason_and_reaches_staff(self):
        self.ask()
        self.assertContains(self.decide('reject'), 'Write a reason')
        self.decide('reject', 'Result is ready')
        self.assertContains(self.decide('approve'), 'already decided')
        self.assertEqual(self.feed(self.staff)[0]['text'], 'Result is ready')
        self.assertContains(self.staff.get(reverse('test_return')), 'Result is ready')
        self.assertEqual(self.feed(self.staff_client('other', 'test_return')), [])
        RefundRequest.objects.update(decided_at=timezone.now() - timedelta(days=4))
        self.assertEqual(self.feed(self.staff), [])

    def test_reason_is_needed_to_ask(self):
        self.assertContains(self.ask(reason=' '), 'Write the reason')
        self.assertEqual(RefundRequest.objects.count(), 0)

    def test_only_administrators_decide_and_only_the_asker_or_they_cancel(self):
        self.ask()
        row = RefundRequest.objects.get()
        for client in (self.staff, self.staff_client('grant', 'admin_portal', 'test_return'), Client()):
            self.decide(client=client)
            self.assertNotEqual(client.get(reverse('refund_approvals')).status_code, 200)
        cancel = reverse('cancel_refund_request', args=[row.pk])
        self.staff_client('second', 'test_return').post(cancel)
        self.staff_client('third', 'visit_return').post(cancel)
        self.assertEqual(self.staff.get(cancel).status_code, 405)
        row.refresh_from_db()
        self.assertEqual(row.status, 'pending')
        self.staff.post(cancel)
        row.refresh_from_db()
        self.assertEqual(row.status, 'cancelled')

    def test_limit_counts_cancelled_due_and_earlier_returns(self):
        self.set(refund_approval=True, refund_limit=300)
        self.ask(amount='0')  # refund 0, but it would cancel a due of 400
        self.assertEqual((RefundRequest.objects.count(), TestBillReturn.objects.count()), (1, 0))
        self.set(refund_approval=True, refund_limit=100)
        self.sell_back(4)  # 80
        self.assertEqual(MedicineReturn.objects.count(), 1)
        self.sell_back(2)  # 40 more makes 120
        self.assertEqual((MedicineReturn.objects.count(), RefundRequest.objects.filter(kind='medicine').count()), (1, 1))

    def test_administrator_or_setting_off_saves_directly_and_closes_the_request(self):
        self.ask()
        self.ask(self.admin)
        self.assertEqual(TestBillReturn.objects.count(), 1)
        self.assertEqual(RefundRequest.objects.get().status, 'cancelled')
        self.set()
        self.assertNotContains(self.staff.get(reverse('medicine_return'), {'invoice': 'MS-1'}), 'Send for approval')
        self.sell_back(10)
        self.assertEqual(MedicineReturn.objects.count(), 1)

    def test_settings_page_keeps_approval_when_defaults_are_restored(self):
        self.assertFalse(DEFAULTS['refund_approval'])
        data = {**DEFAULTS, 'tests_off': '', 'email_to': '', 'refund_approval': '1', 'refund_limit': 500}
        self.admin.post(reverse('notification_settings'), {k: v for k, v in data.items() if v is not False})
        self.admin.post(reverse('notification_settings'), {'action': 'reset'})
        saved = get_notification_settings()
        self.assertEqual((saved['refund_approval'], saved['refund_limit']), (True, 500))
        self.assertContains(self.admin.get(reverse('notification_settings')), 'Refund approval')

    @override_settings(EMAIL_HOST='smtp.example.com', EMAIL_HOST_USER='h@example.com', EMAIL_HOST_PASSWORD='x',
                       CARE_PUBLIC_BASE_URL='https://hospital.example.com')
    def test_request_is_emailed_once_with_a_link_and_no_patient_name(self):
        from .email_notifications import change_state, run_check
        from .legacy_views import current_app_datetime
        self.set(refund_approval=True, email_on=True, email_to=['o@example.com'], email_daily=False)
        change_state(since=(current_app_datetime() - timedelta(minutes=5)).strftime('%Y-%m-%d %H:%M:%S'))
        self.ask()
        run_check()
        run_check()
        self.assertEqual([m.subject for m in mail.outbox], ['Al-Jumira Hospital: 1 refund request'])
        body = mail.outbox[0].body
        for text in ('TB-1', 'Tk 600.00', 'Wrong test', 'https://hospital.example.com' + reverse('refund_approvals')):
            self.assertIn(text, body)
        self.assertNotIn('Rahim', body)
