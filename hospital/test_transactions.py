from decimal import Decimal
from unittest.mock import patch
from django.test import TestCase, override_settings
from django.urls import reverse
from .models import (Admin, Patient, TestBill, Admission, DischargeBill, DueSettlement,
                     DoctorFeeDueCollection, PatientVisitReturn, TestBillReturn, DailyExpense)
from .transaction_workspace import build_report


@override_settings(ROOT_URLCONF='pulse_hms.hospital_test_urls')
class TransactionAccountingTests(TestCase):
    def setUp(self):
        admin = Admin.objects.create(username='ledger-admin', password='unused')
        session = self.client.session
        session['user_id'], session['role'] = admin.pk, 'admin'
        session.save()
        self.patient = Patient.objects.create(name='Ledger Patient', age=30, gender='Female', phone='01700000000',
            doctor_fee=1000, doctor_paid_amount=200, doctor_due_amount=800, created_at='2026-10-01 10:00:00')
        self.test_bill = TestBill.objects.create(patient=self.patient, invoice_no='INV-LEDGER', subtotal=1000,
            total_amount=1000, received_amount=200, due_amount=800, payment_method='Card', created_at='2026-10-01 11:00:00')
        admission = Admission.objects.create(patient=self.patient, admission_date='2026-10-01', admission_fee=100,
            created_at='2026-10-01 12:00:00')
        self.discharge = DischargeBill.objects.create(patient=self.patient, admission=admission, bill_no='DIS-LEDGER',
            gross_amount=1000, total_amount=1000, paid_amount=200, due_amount=800,
            created_at='2026-10-01 13:00:00', updated_at='2026-10-01 13:00:00')

    def collect(self, kind, amount='300', discount='50'):
        endpoint, key, obj = {'doctor': ('collect_doctor_fee_due','patient_id',self.patient),
            'pathology': ('collect_test_due','test_bill_id',self.test_bill),
            'discharge': ('collect_discharge_due','bill_id',self.discharge)}[kind]
        with patch('hospital.legacy_views.current_timestamp_text', return_value='2026-10-10 12:00:00'):
            return self.client.post(reverse(endpoint, kwargs={key:obj.pk}),
                {'collection_amount':amount,'due_discount':discount,'payment_method':'Bank'})

    def test_all_three_due_flows_balance_and_preserve_original_dates(self):
        for kind in ('doctor','pathology','discharge'):
            self.assertEqual(self.collect(kind).status_code, 302)
        self.patient.refresh_from_db(); self.test_bill.refresh_from_db(); self.discharge.refresh_from_db()
        self.assertEqual((self.patient.doctor_fee,self.patient.doctor_paid_amount,self.patient.doctor_due_amount), (950,500,450))
        self.assertEqual((self.test_bill.total_amount,self.test_bill.received_amount,self.test_bill.due_amount), (950,500,450))
        self.assertEqual((self.discharge.gross_amount,self.discharge.paid_amount,self.discharge.due_amount), (950,500,450))
        old = build_report('2026-10-01')
        self.assertEqual((old['total_billing'],old['total_collected'],old['total_due']), (3100,700,2400))
        current = build_report('2026-10-10')
        self.assertEqual((current['total_billing'],current['total_collected'],current['total_due']), (-150,900,1350))
        self.assertEqual(DueSettlement.objects.count(), 2)
        self.assertEqual(DoctorFeeDueCollection.objects.count(), 1)
        self.assertEqual(self.test_bill.payment_method, 'Card')
        self.assertEqual(len([e for e in current['transaction_rows'] if e['type']=='Discount']), 3)
        breakdown = current['service_breakdown']
        self.assertEqual(sum(row['due'] for row in breakdown), 0)
        self.assertEqual(sum(row['billing'] for row in breakdown), current['total_billing'])
        self.assertEqual(sum(row['collected'] for row in breakdown), current['net_cash'])

    def test_todays_due_includes_all_bill_types_independent_of_filters(self):
        with patch('hospital.legacy_views.current_calendar_date_text', return_value='2026-10-01'):
            report = build_report('2026-09-01', {'type': 'Expense'})
            self.assertEqual(report['todays_due'], Decimal('2400'))
            self.assertEqual(report['todays_due_count'], 3)
            self.assertEqual(report['total_due'], 0)
            response = self.client.get(reverse('all_transation'), {'date': '2026-09-01'})
            self.assertContains(response, "Today's Due")
            self.assertContains(response, 'Tk 2,400')
            self.assertContains(response, '3 unpaid bills')

    def test_todays_due_excludes_older_bills_and_subtracts_settlements(self):
        self.test_bill.created_at = '2026-10-10 09:00:00'
        self.test_bill.save()
        for kind in ('doctor', 'pathology', 'discharge'):
            self.collect(kind)
        with patch('hospital.legacy_views.current_calendar_date_text', return_value='2026-10-10'):
            report = build_report('2026-10-10')
            self.assertEqual(report['todays_due'], Decimal('450'))
            self.assertEqual(report['todays_due_count'], 1)
            self.assertEqual(report['total_due'], Decimal('1350'))
        with patch('hospital.legacy_views.current_calendar_date_text', return_value='2026-10-11'):
            report = build_report('2026-10-10')
            self.assertEqual(report['todays_due'], 0)
            self.assertEqual(report['todays_due_count'], 0)

    def test_daily_service_due_excludes_older_bills_and_later_payments(self):
        bill = TestBill.objects.create(patient=self.patient, invoice_no='DAILY-PATH',
            subtotal=500, total_amount=500, received_amount=350, due_amount=150,
            created_at='2026-10-10 10:00:00')
        DueSettlement.objects.create(source='pathology', source_id=bill.pk,
            previous_due=300, collection_amount=150, discount_amount=0,
            remaining_due=150, payment_method='Cash', created_at='2026-10-11 11:00:00')
        report = build_report('2026-10-10')
        rows = {row['label']: row for row in report['service_breakdown']}
        self.assertEqual(rows['Pathology']['due'], 300)
        self.assertEqual(rows['Doctor Ticket']['due'], 0)
        self.assertEqual(rows['Discharge Bill']['due'], 0)
        self.assertEqual(report['report_bill_due'], 300)
        self.assertEqual(report['total_due'], 2700)
        self.assertEqual(build_report('2026-10-11')['report_bill_due'], 0)

    def test_adjustment_popup_lists_all_due_types_for_report_period(self):
        for kind in ('doctor', 'pathology', 'discharge'):
            self.collect(kind)
        report = build_report('2026-10-10', {'type': 'Expense'})
        self.assertEqual(report['adjustment_total'], 150)
        self.assertEqual(len(report['adjustment_rows']), 3)
        for row in report['adjustment_rows']:
            self.assertEqual(row['previous_due'], 800)
            self.assertEqual(row['collection_amount'], 300)
            self.assertEqual(row['remaining_due'], 450)
            self.assertEqual(row['amount'], -50)
        response = self.client.get(reverse('all_transation'), {'date': '2026-10-10', 'type': 'Expense'})
        self.assertContains(response, 'id="txAdjustmentToggle"')
        self.assertContains(response, 'id="txAdjustmentDialog"')
        self.assertContains(response, 'class="tx-adjustment-record"', count=3)
        self.assertContains(response, 'Tk 150')
        self.assertContains(response, 'Previous due')
        self.assertEqual(build_report('2026-10-09')['adjustment_rows'], [])

    def test_today_due_collection_page_uses_collection_date_and_excludes_initial_payments(self):
        for kind in ('doctor', 'pathology', 'discharge'):
            self.collect(kind)
        report = build_report('2026-10-10')
        self.assertEqual(report['past_due_collection'], 900)
        self.assertEqual(report['past_due_collection_count'], 3)
        self.assertEqual(build_report('2026-10-01')['past_due_collection'], 0)
        printed = self.client.get(reverse('all_transation_print'), {'date': '2026-10-10'})
        self.assertContains(printed, 'Past Due Collection')
        self.assertContains(printed, 'Included in Total Collection')
        self.assertContains(printed, 'Tk 900')
        with patch('hospital.legacy_views.current_calendar_date_text', return_value='2026-10-10'):
            response = self.client.get(reverse('today_due_collections'))
            self.assertEqual(response.status_code, 200)
            self.assertContains(response, 'Total Due Collected')
            self.assertContains(response, 'Tk 900')
            self.assertContains(response, '3 collections')
            self.assertContains(response, 'INV-LEDGER')
            self.assertContains(response, 'DIS-LEDGER')
            self.assertContains(response, 'Ledger Patient')
            self.assertContains(response, 'Bank')
        with patch('hospital.legacy_views.current_calendar_date_text', return_value='2026-10-01'):
            response = self.client.get(reverse('today_due_collections'))
            self.assertContains(response, 'No due collections received today.')
        self.client.session.flush()
        self.assertEqual(self.client.get(reverse('today_due_collections')).status_code, 302)

    def test_same_day_due_payment_updates_report_without_counting_as_past_due(self):
        self.patient.created_at = '2026-10-10 09:00:00'
        self.patient.save(update_fields=['created_at'])
        for kind in ('doctor', 'pathology', 'discharge'):
            self.collect(kind)
        report = build_report('2026-10-10')
        self.assertEqual(report['past_due_collection'], 600)
        self.assertEqual(report['past_due_collection_count'], 2)
        self.assertEqual(report['total_collected'], 1100)
        past_rows = [row for row in report['transaction_rows'] if row.get('is_past_due_collection')]
        self.assertEqual({row['category'] for row in past_rows}, {'Past Due Collection'})
        self.assertEqual({row['source_category'] for row in past_rows}, {'Pathology', 'Discharge Bill'})
        breakdown = {row['label']: row for row in report['service_breakdown']}
        self.assertEqual(breakdown['Past Due Collection']['collected'], 600)
        self.assertEqual(breakdown['Pathology']['collected'], 0)
        self.assertEqual(breakdown['Discharge Bill']['collected'], 0)
        self.assertEqual(sum(row['collected'] for row in breakdown.values()), report['net_cash'])
        filtered = build_report('2026-10-10', {'category': 'Past Due Collection'})
        self.assertEqual(len(filtered['transaction_rows']), 2)
        past_type = build_report('2026-10-10', {'type': 'Past Due Collection'})
        self.assertEqual(len(past_type['transaction_rows']), 2)
        self.assertTrue(all(row['due_date'] == '2026-10-01' for row in past_type['transaction_rows']))
        page = self.client.get(reverse('all_transation'), {'date': '2026-10-10', 'type': 'Past Due Collection'})
        self.assertContains(page, 'Due Date (Bill Date)')
        self.assertContains(page, 'Collection Date')
        self.assertContains(page, 'Remaining Due (Tk)')
        self.assertContains(page, '1 Oct 2026')
        doctor_row = next(row for row in report['service_breakdown'] if row['label'] == 'Doctor Ticket')
        self.assertEqual(doctor_row['due'], 450)
        self.assertEqual(doctor_row['collected'], 500)
        printed = self.client.get(reverse('all_transation_print'), {'date': '2026-10-10'})
        self.assertContains(printed, 'Past Due Collection')
        self.assertContains(printed, 'Tk 600')
        self.assertNotContains(printed, 'Today Due Collection')

    def test_invalid_overpayment_and_nonfinite_values_do_not_mutate(self):
        for kind in ('doctor','pathology','discharge'):
            for amount, discount in [('900','0'), ('750','100'), ('nan','0'), ('inf','0'), ('-10','0'), ('0','-5'), ('0','0')]:
                response = self.collect(kind, amount, discount)
                self.assertEqual(response.status_code, 302)
                self.assertIn('message=', response.url)
        self.assertEqual(DueSettlement.objects.count(),0)
        self.assertEqual(DoctorFeeDueCollection.objects.count(),0)
        self.test_bill.refresh_from_db()
        self.assertEqual(self.test_bill.due_amount,800)

    def test_discount_only_full_settlement_and_repeated_submission(self):
        for kind in ('doctor','pathology','discharge'):
            self.collect(kind, '0', '800')
            response = self.collect(kind, '0', '800')
            self.assertIn('message=', response.url)
        report = build_report('2026-10-10')
        self.assertEqual(report['total_collected'],0)
        self.assertEqual(report['total_due'],0)
        self.assertEqual(report['total_billing'],-2400)
        self.assertEqual(build_report('2026-10-01')['total_billing'],3100)

    def test_returns_cancel_due_and_block_collection_without_changing_prior_report(self):
        PatientVisitReturn.objects.create(patient=self.patient, return_no='VR-1', patient_name=self.patient.name,
            doctor_fee=1000, refund_amount=200, return_date='2026-10-12', created_at='2026-10-12 09:00:00')
        TestBillReturn.objects.create(test_bill=self.test_bill, invoice_no=self.test_bill.invoice_no,
            patient_id=self.patient.pk, return_no='TR-1', patient_name=self.patient.name, original_total_amount=1000,
            original_received_amount=200, original_due_amount=800, refund_amount=200,
            return_date='2026-10-12',created_at='2026-10-12 10:00:00')
        self.test_bill.total_amount=self.test_bill.received_amount=self.test_bill.due_amount=0
        self.test_bill.save()
        self.assertEqual(build_report('2026-10-01')['total_due'],2400)
        report=build_report('2026-10-12')
        self.assertEqual((report['total_billing'],report['total_collected'],report['total_due']), (-2000,-400,800))
        for kind in ('doctor','pathology'):
            self.assertIn('message=',self.collect(kind).url)
        response=self.client.get(reverse('doctor_fee_due_collection'))
        self.assertNotContains(response,'Ledger Patient')

    def test_print_csv_filters_and_pagination_have_no_hundred_row_cutoff(self):
        for i in range(105):
            last_expense = DailyExpense.objects.create(expense_date='2026-10-10',category='Transport',amount=10,
                payment_method='Cash',vendor='=malicious()',created_at='2026-10-10 09:00:00')
        query={'date':'2026-10-10','type':'Expense'}
        response=self.client.get(reverse('all_transation'),query)
        self.assertContains(response,'Showing 1 to 10 of 105 entries')
        self.assertContains(response,'All Transactions')
        response=self.client.get(reverse('all_transation'),{**query,'page':11})
        self.assertContains(response,'Showing 101 to 105 of 105 entries')
        response=self.client.get(reverse('all_transation'),{**query,'export':'csv'})
        self.assertEqual(len(response.content.decode().splitlines()),106)
        self.assertContains(response,"'=malicious()")
        response=self.client.get(reverse('all_transation_print'),query)
        self.assertContains(response, 'Financial Summary')
        self.assertContains(response, 'Account Head Summary')
        self.assertContains(response, '1,050')
        self.assertNotContains(response,f'EXP-{last_expense.pk:06}')
        for heading in ('Date &amp; Time', 'Patient / Party', '<th>Type</th>', '<th>Category</th>',
                        '<th>Reference</th>', '<th>Details</th>', '<th>Amount (Tk)</th>',
                        '<th>Payment</th>', '<th>Status</th>'):
            self.assertNotContains(response, heading)
        response=self.client.get(reverse('all_transation'),{**query,'keyword':'no match'})
        self.assertContains(response,'No transactions match')

    def test_saved_discharge_cannot_be_overwritten_by_reprinting_old_form(self):
        self.collect('discharge')
        response=self.client.get(reverse('discharge_bill_print',kwargs={'admission_id':self.discharge.admission_id}),
            {'paid':'0','bed_charge':'10'})
        self.assertRedirects(response,reverse('saved_discharge_bill_print',kwargs={'bill_id':self.discharge.pk}))
        self.discharge.refresh_from_db()
        self.assertEqual((self.discharge.gross_amount,self.discharge.paid_amount,self.discharge.due_amount),(950,500,450))

    def test_expense_payable_does_not_reduce_cash(self):
        DailyExpense.objects.create(expense_date='2026-10-10',category='Supplies',amount=100,
            payment_method='Due',created_at='2026-10-10 09:00:00')
        report=build_report('2026-10-10')
        self.assertEqual(report['net_cash'],0)
        self.assertEqual(report['summary_cards'][3]['value'],100)

    def test_get_cannot_collect_due(self):
        for endpoint, key, obj in [('collect_doctor_fee_due','patient_id',self.patient),
            ('collect_test_due','test_bill_id',self.test_bill),('collect_discharge_due','bill_id',self.discharge)]:
            self.assertEqual(self.client.get(reverse(endpoint,kwargs={key:obj.pk})).status_code,405)

    def test_audit_failure_rolls_back_payment_and_event(self):
        with patch('django.core.handlers.exception.log_response'), patch('hospital.legacy_views.add_system_log',side_effect=RuntimeError('audit unavailable')):
            with self.assertRaises(RuntimeError):
                self.collect('pathology')
        self.test_bill.refresh_from_db()
        self.assertEqual(self.test_bill.due_amount,800)
        self.assertEqual(DueSettlement.objects.count(),0)

    def test_monthly_dashboard_matches_accounting_events_across_months(self):
        from .dashboard_data import monthly_billing
        self.collect('pathology')
        DueSettlement.objects.filter(source='pathology').update(created_at='2026-11-01 12:00:00')
        self.assertEqual(monthly_billing('2026-10'), 3100)
        self.assertEqual(monthly_billing('2026-11'), -50)
        self.assertEqual(monthly_billing('2026-11'), build_report('2026-11-01')['total_billing'])

    def test_legacy_audit_migration_recovers_collection_date_and_discount(self):
        from django.apps import apps
        from django.db import connection
        from importlib import import_module
        from types import SimpleNamespace
        from .models import Log
        self.test_bill.total_amount=950
        self.test_bill.received_amount=500
        self.test_bill.due_amount=450
        self.test_bill.save()
        Log.objects.create(role='admin',patient_id=self.patient.pk,actor_name='Cashier',
            action='Test due settled: INV-LEDGER (collected 300.00, discount 50.00)',timestamp='2026-10-10 12:00:00')
        migration=import_module('hospital.migrations.0007_recover_legacy_settlements')
        migration.recover_settlements(apps,SimpleNamespace(connection=connection))
        event=DueSettlement.objects.get()
        self.assertEqual((event.previous_due,event.remaining_due,event.payment_method),(800,450,'Unknown'))
        self.assertEqual(build_report('2026-10-01')['total_collected'],700)
        self.assertEqual(build_report('2026-10-10')['total_collected'],300)

    def test_visit_refund_rejects_amount_above_paid_and_nonfinite_amounts(self):
        for value in ('201', 'nan', 'inf', '-1'):
            response=self.client.post(reverse('visit_return'), {'patient_id':self.patient.pk,'refund_amount':value})
            self.assertIn('message=',response.url)
        self.assertFalse(PatientVisitReturn.objects.exists())


    def test_due_hub_total_updates_after_collections_and_discounts(self):
        url=reverse('due_collection_hub')
        self.assertContains(self.client.get(url), '<span>Total Outstanding</span><strong>Tk 2,400.00</strong>')
        for kind in ('doctor','pathology','discharge'):
            self.collect(kind)
        self.assertContains(self.client.get(url), '<span>Total Outstanding</span><strong>Tk 1,350.00</strong>')
        for kind in ('doctor','pathology','discharge'):
            self.collect(kind, '0', '450')
        self.assertContains(self.client.get(url), '<span>Total Outstanding</span><strong>Tk 0.00</strong>')

    def test_due_hub_excludes_returned_bills_even_with_legacy_positive_due(self):
        PatientVisitReturn.objects.create(patient=self.patient,return_no='HUB-VR',patient_name='Returned visit',
            doctor_fee=1000,refund_amount=200,return_date='2026-10-12',created_at='2026-10-12 09:00:00')
        TestBillReturn.objects.create(test_bill=self.test_bill,invoice_no=self.test_bill.invoice_no,
            patient_id=self.patient.pk,return_no='HUB-TR',patient_name='Returned pathology',original_total_amount=1000,
            original_received_amount=200,original_due_amount=800,refund_amount=200,
            return_date='2026-10-12',created_at='2026-10-12 10:00:00')
        self.assertContains(self.client.get(reverse('due_collection_hub')),
            '<span>Total Outstanding</span><strong>Tk 800.00</strong>')

    def test_due_hub_keeps_currency_precision(self):
        self.patient.doctor_due_amount=800.10
        self.patient.doctor_fee=1000.10
        self.patient.save()
        self.test_bill.due_amount=800.20
        self.test_bill.total_amount=1000.20
        self.test_bill.save()
        self.discharge.due_amount=800.30
        self.discharge.gross_amount=1000.30
        self.discharge.save()
        self.assertContains(self.client.get(reverse('due_collection_hub')),
            '<span>Total Outstanding</span><strong>Tk 2,400.60</strong>')


from concurrent.futures import ThreadPoolExecutor
from unittest import skipUnless
from django.db import connection, connections
from django.test import Client, TransactionTestCase


@skipUnless(connection.vendor == 'postgresql', 'Row locking requires PostgreSQL')
@override_settings(ROOT_URLCONF='pulse_hms.hospital_test_urls')
class ConcurrentDueCollectionTests(TransactionTestCase):
    def test_parallel_cashiers_cannot_overcollect_the_same_balance(self):
        admin = Admin.objects.create(username='parallel-cashier',password='unused')
        session=self.client.session
        session['user_id'],session['role']=admin.pk,'admin'
        session.save()
        patient=Patient.objects.create(name='Concurrent Patient',age=30,gender='Female',phone='01700000000',
            doctor_fee=1000,doctor_paid_amount=200,doctor_due_amount=800,created_at='2026-10-01 10:00:00')
        test=TestBill.objects.create(patient=patient,invoice_no='PARALLEL-TEST',total_amount=1000,
            received_amount=200,due_amount=800,created_at='2026-10-01 10:00:00')
        admission=Admission.objects.create(patient=patient,admission_date='2026-10-01',created_at='2026-10-01 10:00:00')
        discharge=DischargeBill.objects.create(patient=patient,admission=admission,bill_no='PARALLEL-DIS',
            gross_amount=1000,paid_amount=200,due_amount=800,created_at='2026-10-01 10:00:00',updated_at='2026-10-01 10:00:00')
        from threading import Barrier
        for endpoint,key,obj,due_field in [('collect_doctor_fee_due','patient_id',patient,'doctor_due_amount'),
                ('collect_test_due','test_bill_id',test,'due_amount'),('collect_discharge_due','bill_id',discharge,'due_amount')]:
            barrier=Barrier(2)
            def collect():
                client=Client()
                client.cookies=self.client.cookies.copy()
                try:
                    barrier.wait(timeout=10)
                    return client.post(reverse(endpoint,kwargs={key:obj.pk}),
                        {'collection_amount':'600','due_discount':'0','payment_method':'Cash'}).url
                finally:
                    connections.close_all()
            with ThreadPoolExecutor(max_workers=2) as pool:
                outcomes=list(pool.map(lambda _:collect(),range(2)))
            self.assertEqual(sum('message=' in outcome for outcome in outcomes),1)
            obj.refresh_from_db()
            self.assertEqual(getattr(obj,due_field),200)
        self.assertEqual(DoctorFeeDueCollection.objects.count(),1)
        self.assertEqual(DueSettlement.objects.count(),2)
