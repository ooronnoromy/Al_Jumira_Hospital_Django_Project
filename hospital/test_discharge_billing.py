from datetime import date

from django.test import TestCase, override_settings
from django.urls import reverse

from .bed_board import bed_states
from .models import (Admin, Admission, DischargeBill, Doctor, DueSettlement, Log, Patient, User, UserPermission, Ward)
from .transaction_workspace import build_report

NEW_BILL = {'discharge_date': '2026-11-12', 'bed_charge': '1000', 'doctor_fee': '2000', 'medicine_charge': '500',
            'pathology_charge': '', 'service_charge': '', 'other_charge': '', 'discount': '500', 'paid': '3000',
            'payment_method': 'Bkash', 'remarks': 'Recovered well'}


@override_settings(ROOT_URLCONF='pulse_hms.hospital_test_urls')
class DischargeBillUpdateTests(TestCase):
    def setUp(self):
        self.admin = Admin.objects.create(username='billing-admin', password='unused')
        self.sign_in(self.admin.pk, 'admin')
        doctor = Doctor.objects.create(name='Dr Ward', department='Medicine', experience=5)
        self.patient = Patient.objects.create(name='Discharge Patient', age=40, phone='01700000000', created_at='2026-11-10 09:00:00')
        self.admission = Admission.objects.create(patient=self.patient, doctor=doctor, admission_date='2026-11-10', ward='Room',
                                                  bed_number='', room_number='102', reason='Fever', created_at='2026-11-10 09:00:00')

    def sign_in(self, user_id, role):
        session = self.client.session
        session['user_id'], session['role'] = user_id, role
        session.save()

    def create_bill(self):
        self.client.post(reverse('discharge_bill_print', args=[self.admission.pk]), NEW_BILL)
        return DischargeBill.objects.get(admission=self.admission)

    def update(self, bill, **changes):
        bill.refresh_from_db()
        return self.client.post(reverse('update_discharge_bill', args=[bill.pk]),
                                {**NEW_BILL, 'updated_at': bill.updated_at, **changes})

    def amounts(self, bill):
        bill.refresh_from_db()
        return (bill.total_amount, bill.discount, bill.gross_amount, bill.paid_amount, bill.due_amount)

    def test_new_bill_page_uses_ward_rate_and_saving_discharges(self):
        bed_states()
        Ward.objects.filter(name='Floor 1').update(daily_charge=1200)
        page = self.client.get(reverse('discharge_bill'), {'admission_id': self.admission.pk})
        self.assertContains(page, 'New discharge bill')
        self.assertContains(page, 'value="1200.00"')
        self.assertContains(page, 'Save &amp; print bill')
        bill = self.create_bill()
        self.assertEqual(self.amounts(bill), (5500, 500, 5000, 3000, 2000))  # 3 days x 1000 + 2500.
        self.assertEqual((bill.stay_days, bill.payment_method, bill.bill_no), (3, 'Bkash', f'DB-{self.admission.pk}'))
        self.assertEqual(Admission.objects.get(pk=self.admission.pk).status, 'Discharged')
        # A second submit of the same form never overwrites the saved bill.
        response = self.client.post(reverse('discharge_bill_print', args=[self.admission.pk]), {**NEW_BILL, 'doctor_fee': '1'})
        self.assertRedirects(response, reverse('saved_discharge_bill_print', args=[bill.pk]), fetch_redirect_response=False)
        self.assertEqual(self.amounts(bill)[0], 5500)
        # After saving, the same address opens the saved bill for editing.
        page = self.client.get(reverse('discharge_bill'), {'admission_id': self.admission.pk})
        self.assertContains(page, f'Editing saved bill DB-{self.admission.pk}')

    def test_update_keeps_due_collections_made_after_discharge(self):
        bill = self.create_bill()
        self.client.post(reverse('collect_discharge_due', args=[bill.pk]),
                         {'collection_amount': '1000', 'due_discount': '200', 'payment_method': 'Cash'})
        self.assertEqual(self.amounts(bill), (5500, 700, 4800, 4000, 800))
        page = self.client.get(reverse('discharge_bill'), {'bill_id': bill.pk})
        self.assertContains(page, 'name="discount" min="0" max="10000000" step="0.01" inputmode="decimal" value="500.00"')
        self.assertContains(page, 'value="3000.00"')
        self.assertContains(page, 'kept as recorded')

        response = self.update(bill, doctor_fee='2500')
        self.assertRedirects(response, reverse('discharge_bill') + f'?bill_id={bill.pk}&success=Bill+DB-{self.admission.pk}+updated.',
                             fetch_redirect_response=False)
        self.assertEqual(self.amounts(bill), (6000, 700, 5300, 4000, 1300))
        settlement = DueSettlement.objects.get(source='discharge', source_id=bill.pk)
        self.assertEqual((settlement.collection_amount, settlement.discount_amount), (1000, 200))
        ledger = build_report('', {'from_date': '2000-01-01', 'to_date': date.today().isoformat()})
        self.assertEqual((ledger['total_due'], ledger['total_collected']), (1300, 4000))
        log = Log.objects.filter(action__startswith=f'Discharge bill DB-{self.admission.pk} updated').get()
        self.assertIn('total Tk 5,500.00 → Tk 6,000.00', log.action)
        self.assertIn('due Tk 800.00 → Tk 1,300.00', log.action)

    def test_update_refuses_overpaid_stale_and_invalid_bills(self):
        bill = self.create_bill()
        self.client.post(reverse('collect_discharge_due', args=[bill.pk]),
                         {'collection_amount': '1000', 'due_discount': '200', 'payment_method': 'Cash'})
        before = self.amounts(bill)
        response = self.update(bill, bed_charge='0', doctor_fee='3000', medicine_charge='0')  # 3000 - 500 - 200 < 4000 paid.
        self.assertIn('overpaid', response['Location'])
        response = self.update(bill, discount='99999')
        self.assertIn('discount+cannot', response['Location'])
        response = self.update(bill, discharge_date='not-a-date')
        self.assertIn('valid+discharge+date', response['Location'])
        response = self.update(bill, payment_method='Gold')
        self.assertIn('payment+method', response['Location'])
        response = self.client.post(reverse('update_discharge_bill', args=[bill.pk]),
                                    {**NEW_BILL, 'doctor_fee': '9000', 'updated_at': '2000-01-01 00:00:00'})
        self.assertIn('changed+this+bill', response['Location'])
        self.assertEqual(self.amounts(bill), before)
        self.assertEqual(self.client.get(reverse('update_discharge_bill', args=[bill.pk])).status_code, 302)
        self.assertEqual(self.amounts(bill), before)

    def test_only_staff_with_discharge_bill_access_can_update(self):
        bill = self.create_bill()
        staff = User.objects.create(username='front-desk', password='unused')
        UserPermission.objects.create(user=staff, page_key='dashboard')
        self.sign_in(staff.pk, 'user')
        self.update(bill, doctor_fee='9000')
        self.assertEqual(self.amounts(bill)[0], 5500)
        UserPermission.objects.create(user=staff, page_key='discharge_bill')
        self.update(bill, doctor_fee='2100')
        self.assertEqual(self.amounts(bill)[0], 5600)
        self.client.session.flush()
        self.client.cookies.clear()
        self.update(bill, doctor_fee='9000')
        self.assertEqual(self.amounts(bill)[0], 5600)
