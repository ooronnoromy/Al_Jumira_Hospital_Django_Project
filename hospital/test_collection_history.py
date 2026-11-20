from django.test import TestCase, override_settings
from django.urls import reverse
from .models import (Admin, Patient, Doctor, DoctorFeeDueCollection, TestBill, Log, Admission, DischargeBill,
                     DueSettlement)


@override_settings(ROOT_URLCONF='pulse_hms.hospital_test_urls')
class CollectionHistoryDesignTests(TestCase):
    def setUp(self):
        admin=Admin.objects.create(username='history-admin',password='unused')
        session=self.client.session
        session['user_id'],session['role']=admin.pk,'admin'
        session.save()
        self.url=reverse('collection_history')
        self.doctor=Doctor.objects.create(name='Dr History',department='Cardiology',experience=5)
        self.patient=Patient.objects.create(name='History Patient',age=30,gender='Female',phone='01712345678',
            daily_patient_id=7,doctor_name=self.doctor.name,doctor_fee=1000,doctor_paid_amount=500,
            doctor_due_amount=500,doctor_payment_method='Cash',served_by='Initial Cashier',created_at='2026-10-01 09:00:00')
        self.collection=DoctorFeeDueCollection.objects.create(patient=self.patient,previous_due=800,
            collection_amount=300,discount_amount=0,remaining_due=500,payment_method='Card',collected_by='Due Cashier',
            note='Received at desk',created_at='2026-10-10 10:00:00')
        self.audit=Log.objects.create(role='admin',patient_id=self.patient.pk,actor_name='Due Cashier',
            action='Doctor fee due collected: Ticket 7 (collected 300.00, discount 0.00)',timestamp='2026-10-10 10:00:01')
        self.test=TestBill.objects.create(patient=self.patient,invoice_no='HISTORY-TEST',total_amount=100,
            received_amount=100,due_amount=0,payment_method='Bkash',created_by='Test Cashier',created_at='2026-10-02 09:00:00')
        self.admission=Admission.objects.create(patient=self.patient,doctor=self.doctor,admission_date='2026-10-02',
            admission_fee=75,admitted_by='Admission Cashier',created_at='2026-10-02 10:00:00')
        self.discharge=DischargeBill.objects.create(patient=self.patient,admission=self.admission,bill_no='HISTORY-DIS',
            gross_amount=50,paid_amount=50,due_amount=0,payment_method='Bank',prepared_by='Discharge Cashier',
            created_at='2026-10-03 10:00:00',updated_at='2026-10-03 10:00:00')

    def test_reference_layout_real_payments_and_no_duplicate_audit_record(self):
        response=self.client.get(self.url)
        for value in ('ch-hero','ch-filters','ch-summary','Total Collections','Cash Collection','Card Collection',
                      'Online Collection','History Patient','01712345678','Cardiology','Dr History','Due Cashier',
                      'Initial Cashier','HISTORY-TEST','HISTORY-DIS','5 records','Tk 725','Tk 275','Tk 300','Tk 150'):
            self.assertContains(response,value)
        for value in ('UHID','Ticket No','Patient Name','Phone','Department','Doctor','Collected By','Action'):
            self.assertContains(response,'<th>'+value+'</th>')
        # Collection History uses the standard sidebar and top bar like other workspace pages.
        self.assertContains(response,'data-workspace-layout="standard"')
        self.assertContains(response,'Doctor fee due collected:',count=1)

    def test_filters_by_date_payment_department_and_ticket(self):
        response=self.client.get(self.url,{'from_date':'2026-10-10','to_date':'2026-10-10','payment':'Card',
            'department':'Cardiology','keyword':'7'})
        self.assertContains(response,'1 records')
        self.assertContains(response,'Due Cashier')
        self.assertNotContains(response,'HISTORY-TEST')
        self.assertNotContains(response,'Initial Cashier')
        self.assertContains(response,'Tk 300')
        response=self.client.get(self.url,{'keyword':self.patient.phone})
        self.assertContains(response,'5 records')
        response=self.client.get(self.url,{'payment':'Bank'})
        self.assertContains(response,'1 records')
        self.assertContains(response,'HISTORY-DIS')

    def test_discount_only_settlements_do_not_increase_cash_totals(self):
        DueSettlement.objects.create(source='pathology',source_id=self.test.pk,previous_due=20,
            collection_amount=0,discount_amount=20,remaining_due=0,payment_method='Cash',note='Approved waiver',
            collected_by='Waiver Cashier',created_at='2026-10-10 11:00:00')
        response=self.client.get(self.url,{'date':'2026-10-10'})
        self.assertContains(response,'2 records')
        self.assertContains(response,'Due discount')
        self.assertContains(response,'Tk 300')
        self.assertContains(response,'Waiver Cashier')

    def test_audit_only_record_retained_and_escaped_with_unknown_method(self):
        Log.objects.create(role='admin',patient_id=self.patient.pk,actor_name='Old Cashier',
            action='Test due settled: OLD-INVOICE (collected 90.00, discount 0.00) <script>alert(1)</script>',
            timestamp='2026-09-10 12:00:00')
        response=self.client.get(self.url,{'date':'2026-09-10'})
        self.assertContains(response,'1 records')
        self.assertContains(response,'Tk 90')
        self.assertContains(response,'Unknown')
        self.assertContains(response,'&lt;script&gt;')
        self.assertNotContains(response,'<script>alert(1)</script>')

    def test_get_history_does_not_change_saved_financial_data(self):
        before=(Patient.objects.count(),TestBill.objects.count(),DoctorFeeDueCollection.objects.count(),Log.objects.count())
        self.client.get(self.url)
        self.client.get(self.url,{'from_date':'2026-10-01','payment':'Card'})
        self.assertEqual(before,(Patient.objects.count(),TestBill.objects.count(),DoctorFeeDueCollection.objects.count(),Log.objects.count()))
        self.patient.refresh_from_db()
        self.test.refresh_from_db()
        self.assertEqual((self.patient.doctor_paid_amount,self.patient.doctor_due_amount),(500,500))
        self.assertEqual(self.test.received_amount,100)

    def test_pagination_keeps_filters_and_invalid_range_is_visible(self):
        for n in range(30):
            DoctorFeeDueCollection.objects.create(patient=self.patient,previous_due=10,collection_amount=0,
                discount_amount=1,remaining_due=9,payment_method='Cash',collected_by=f'Cashier {n}',
                created_at='2026-10-11 09:00:00')
        response=self.client.get(self.url,{'date':'2026-10-11','page':2})
        self.assertContains(response,'30 records')
        self.assertContains(response,'from_date=2026-10-11')
        response=self.client.get(self.url,{'from_date':'2026-10-20','to_date':'2026-10-01'})
        self.assertContains(response,'Choose a valid date range')
