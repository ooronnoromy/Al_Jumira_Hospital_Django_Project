from datetime import date
from unittest.mock import patch

from django.test import TestCase, override_settings
from django.urls import reverse

from .bed_board import bed_states
from .discharge_billing import bill_version
from .models import (Admin, Admission, DischargeBill, Doctor, DueSettlement, Log, Patient, User, UserPermission, Ward)
from .transaction_workspace import build_report

NEW_BILL = {'discharge_date': '2026-11-12', 'bed_charge': '1000', 'doctor_fee': '2000', 'medicine_charge': '500',
            'pathology_charge': '', 'service_charge': '', 'other_charge': '', 'discount': '500', 'paid': '3000',
            'payment_method': 'Bkash', 'remarks': 'Recovered well', 'delivery_type': 'NVD'}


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
                                {**NEW_BILL, 'updated_at': bill.updated_at, 'version': bill_version(bill), **changes})

    def test_saved_search_and_invalid_admission_do_not_select_another_patient(self):
        page = self.client.get(reverse('discharge_bill'), {'q': 'no matching bill'})
        self.assertContains(page, 'Choose a saved bill')
        self.assertNotContains(page, 'id="dischargeBillForm"')
        for admission_id in ('999999', 'bad-id', '9' * 50, '²', '9223372036854775808'):
            with self.subTest(admission_id=admission_id):
                response = self.client.get(reverse('discharge_bill'), {'admission_id': admission_id})
                self.assertIn('message=Admission', response['Location'])
                page = self.client.get(response['Location'])
                self.assertNotContains(page, 'id="dischargeBillForm"')
        response = self.client.get(reverse('discharge_bill'), {'bill_id': '9' * 50})
        self.assertIn('message=Discharge+bill+not+found', response['Location'])

    def test_display_check_is_plain_read_only_and_requires_sign_in(self):
        response = self.client.get(reverse('discharge_bill'), {'display': 'plain'}, HTTP_SEC_FETCH_DEST='document')
        self.assertContains(response, 'Admitted patients: 1.')
        self.assertContains(response, self.patient.name)
        self.assertNotContains(response, '<script')
        self.assertNotContains(response, '<link')
        self.assertNotContains(response, '<form')
        self.assertNotContains(response, '<iframe')
        self.client.session.flush()
        self.client.cookies.clear()
        response = self.client.get(reverse('discharge_bill'), {'display': 'plain'})
        self.assertEqual(response.status_code, 302)
        self.assertNotIn(self.patient.name, response.content.decode())

    def test_discharge_before_admission_is_rejected_on_create_and_update(self):
        response = self.client.post(reverse('discharge_bill_print', args=[self.admission.pk]),
                                    {**NEW_BILL, 'discharge_date': '2026-11-09'})
        self.assertIn('before+the+admission+date', response['Location'])
        self.assertFalse(DischargeBill.objects.exists())
        self.admission.refresh_from_db()
        self.assertEqual(self.admission.status, 'Admitted')
        bill = self.create_bill()
        before = self.amounts(bill)
        response = self.update(bill, discharge_date='2026-11-09')
        self.assertIn('before+the+admission+date', response['Location'])
        self.assertEqual(self.amounts(bill), before)

    def test_future_admission_initial_date_is_not_before_admission(self):
        self.admission.admission_date = '2099-01-01'
        self.admission.save(update_fields=['admission_date'])
        page = self.client.get(reverse('discharge_bill'), {'admission_id': self.admission.pk})
        self.assertContains(page, 'name="discharge_date" value="2099-01-01" min="2099-01-01"')

    def test_delivery_type_and_explicit_paid_amount_are_required(self):
        url = reverse('discharge_bill_print', args=[self.admission.pk])
        for changes in ({'delivery_type': ''}, {'delivery_type': 'Unknown'}, {'paid': ''}, {'paid': ' '}):
            with self.subTest(changes=changes):
                response = self.client.post(url, {**NEW_BILL, **changes})
                self.assertIn('message=', response['Location'])
                self.assertFalse(DischargeBill.objects.exists())
        self.client.post(url, {**NEW_BILL, 'paid': '0', 'delivery_type': 'LUCS'})
        bill = DischargeBill.objects.get(admission=self.admission)
        self.assertEqual(bill.paid_amount, 0)
        self.assertEqual(bill.remarks, 'Delivery type: LUCS\nRecovered well')
        page = self.client.get(reverse('discharge_bill'), {'bill_id': bill.pk})
        self.assertContains(page, 'value="LUCS" required checked')
        self.assertContains(page, 'Clinical or payment note (printed on the bill)">Recovered well</textarea>')
        before = self.amounts(bill)
        response = self.update(bill, delivery_type='')
        self.assertIn('Choose+NVD%2C+LUCS+or+Other', response['Location'])
        self.assertEqual(self.amounts(bill), before)
        self.update(bill, delivery_type='NVD', remarks='Updated note', paid='0')
        bill.refresh_from_db()
        self.assertEqual(bill.remarks, 'Delivery type: NVD\nUpdated note')
        printed = self.client.get(reverse('saved_discharge_bill_print', args=[bill.pk]))
        self.assertContains(printed, 'Delivery type: NVD')

    def test_legacy_remarks_are_preserved_without_guessing_delivery_type(self):
        bill = self.create_bill()
        bill.remarks = 'Original clinical note'
        bill.save(update_fields=['remarks'])
        page = self.client.get(reverse('discharge_bill'), {'bill_id': bill.pk})
        self.assertContains(page, 'Original clinical note</textarea>')
        self.assertNotContains(page, 'value="NVD" required checked')
        self.assertNotContains(page, 'value="LUCS" required checked')

    def test_other_admission_type_saves_reopens_and_prints(self):
        self.client.post(reverse('discharge_bill_print', args=[self.admission.pk]),
                         {**NEW_BILL, 'delivery_type': 'Other', 'other_reason': 'Surgery', 'remarks': 'Medical admission'})
        bill = DischargeBill.objects.get(admission=self.admission)
        self.assertEqual(bill.remarks, 'Admission type: Other (Surgery)\nMedical admission')
        page = self.client.get(reverse('discharge_bill'), {'bill_id': bill.pk})
        self.assertContains(page, 'value="Other" hidden checked')
        self.assertContains(page, 'value="Surgery" selected')
        self.assertContains(page, 'Medical admission</textarea>')
        for other_reason in ('', 'Unknown'):
            response = self.update(bill, delivery_type='Other', other_reason=other_reason)
            self.assertIn('Choose+a+reason', response['Location'])
        self.update(bill, delivery_type='Other', other_reason='General Treatment', remarks='Updated medical note')
        bill.refresh_from_db()
        self.assertEqual(bill.remarks, 'Admission type: Other (General Treatment)\nUpdated medical note')
        printed = self.client.get(reverse('saved_discharge_bill_print', args=[bill.pk]))
        self.assertContains(printed, 'Admission type: Other (General Treatment)')

    def test_same_second_edit_and_collection_make_open_form_stale(self):
        stamp = '2026-11-12 12:00:00'
        with patch('hospital.legacy_views.current_timestamp_text', return_value=stamp):
            bill = self.create_bill()
            stale_form = {**NEW_BILL, 'updated_at': bill.updated_at, 'version': bill_version(bill)}
            self.update(bill, doctor_fee='2500')
            response = self.client.post(reverse('update_discharge_bill', args=[bill.pk]), stale_form)
            self.assertIn('changed+this+bill', response['Location'])
            self.assertEqual(self.amounts(bill)[0], 6000)
            stale_form['version'] = bill_version(bill)
            self.client.post(reverse('collect_discharge_due', args=[bill.pk]),
                             {'collection_amount': '100', 'due_discount': '0', 'payment_method': 'Cash'})
            response = self.client.post(reverse('update_discharge_bill', args=[bill.pk]), stale_form)
            self.assertIn('changed+this+bill', response['Location'])
            self.assertEqual(self.amounts(bill)[3], 3100)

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
        self.assertNotContains(page, 'data-after-save=')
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
        self.assertContains(page, f'name="version" value="{bill_version(bill)}"')
        printed = self.client.get(reverse('saved_discharge_bill_print', args=[bill.pk]))
        self.assertContains(printed, 'Paid: 3000.00')
        self.assertNotContains(printed, 'Cash: 3000.00')

    def test_saved_bill_preview_uses_its_saved_admission_date(self):
        from .legacy_views import format_date_display

        bill = self.create_bill()
        self.admission.admission_date = '2026-11-11'
        self.admission.save(update_fields=['admission_date'])
        page = self.client.get(reverse('discharge_bill'), {'bill_id': bill.pk})
        self.assertContains(page, 'data-admission-date="2026-11-10"')
        printed = self.client.get(reverse('saved_discharge_bill_print', args=[bill.pk]))
        self.assertContains(printed, format_date_display('2026-11-10'))
        self.assertNotContains(printed, format_date_display('2026-11-11'))
        self.update(bill)
        self.assertEqual(self.amounts(bill)[0], 5500)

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
