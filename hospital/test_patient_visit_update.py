from datetime import date

from django.test import TestCase, override_settings
from django.urls import reverse

from .models import Admin, Doctor, Log, Patient, PatientVisitReturn, User, UserPermission
from .patient_visit_update import version
from .transaction_workspace import build_report

REGISTER = {'name': 'Abdul Karim', 'age': '34', 'age_unit': 'Y', 'gender': 'Male', 'phone': '01711000001',
            'blood_group': 'B+', 'address': 'Dewla, Tangail', 'patient_status': 'NEW', 'doctor_name': 'Dr Kamal',
            'doctor_designation': 'MBBS', 'referer_name': 'Self', 'doctor_fee': '0', 'doctor_paid_amount': '500',
            'doctor_payment_method': 'Cash', 'save_action': 'save_print', 'print_format': 'a5'}


@override_settings(ROOT_URLCONF='pulse_hms.hospital_test_urls')
class PatientVisitUpdateTests(TestCase):
    def setUp(self):
        self.admin = Admin.objects.create(username='desk-admin', password='unused')
        self.sign_in(self.admin.pk, 'admin')
        Doctor.objects.create(name='Dr Kamal', department='Medicine', experience=5, consultation_fee=1000, is_active=1)
        self.client.post(reverse('add_patient'), REGISTER, HTTP_X_REQUESTED_WITH='XMLHttpRequest')
        self.visit = Patient.objects.get()

    def sign_in(self, user_id, role):
        session = self.client.session
        session['user_id'], session['role'] = user_id, role
        session.save()

    def form(self, **changes):
        self.visit.refresh_from_db()
        data = {key: REGISTER[key] for key in ('name', 'age', 'age_unit', 'gender', 'phone', 'blood_group', 'address',
                                               'patient_status', 'referer_name', 'doctor_paid_amount', 'doctor_payment_method')}
        data.update(emergency_contact_phone='', version=version(self.visit))
        data.update(changes)
        return data

    def update(self, **changes):
        return self.client.post(reverse('update_patient_visit', args=[self.visit.pk]), self.form(**changes))

    def money(self):
        self.visit.refresh_from_db()
        return (self.visit.doctor_fee, self.visit.doctor_paid_amount, self.visit.doctor_due_amount)

    def test_dialog_lists_the_visit_and_daily_list_offers_update(self):
        page = self.client.get(reverse('patients_registration'), {'view': 'list'})
        self.assertContains(page, f'edit_visit={self.visit.pk}')
        self.assertContains(page, 'registration-premium.css')
        page = self.client.get(reverse('patients_registration'), {'view': 'list', 'edit_visit': self.visit.pk})
        self.assertContains(page, 'id="visitUpdateDialog"')
        self.assertContains(page, f'Ticket {self.visit.daily_patient_id} · Abdul Karim')
        self.assertContains(page, 'Tk 1,000.00')
        self.assertContains(page, 'name="doctor_paid_amount" value="500.00"')
        self.assertContains(page, 'Doctor and fee cannot be changed here')

    def test_update_details_and_payment_and_log_it(self):
        response = self.update(name='Abdul Karim Mia', phone='01811000001', doctor_paid_amount='800',
                               doctor_payment_method='Bkash', patient_status='OLD', doctor_name='Someone Else')
        self.assertIn('updated', response['Location'])
        self.visit.refresh_from_db()
        self.assertEqual((self.visit.name, self.visit.phone, self.visit.patient_status), ('Abdul Karim Mia', '01811000001', 'OLD'))
        self.assertEqual((self.visit.doctor_name, self.visit.doctor_payment_method), ('Dr Kamal', 'Bkash'))
        self.assertEqual(self.money(), (1000, 800, 200))
        log = Log.objects.filter(action__startswith='Daily visit updated').get()
        self.assertIn('paid Tk 500.00 → Tk 800.00', log.action)
        self.assertIn('payment Cash → Bkash', log.action)

    def test_personal_details_follow_the_person_across_visits(self):
        repeat = Patient.objects.create(name='Abdul Karim', age=34, phone='01711000001', source_patient_id=self.visit.pk,
                                        daily_patient_id=9, doctor_name='Dr Kamal', doctor_fee=1000, doctor_paid_amount=1000,
                                        created_at='2026-11-01 10:00:00')
        self.update(name='A. Karim', address='Tangail Sadar')
        repeat.refresh_from_db()
        self.assertEqual((repeat.name, repeat.address, repeat.doctor_paid_amount), ('A. Karim', 'Tangail Sadar', 1000))

    def test_later_due_collections_stay_and_overpaying_is_refused(self):
        self.client.post(reverse('collect_doctor_fee_due', args=[self.visit.pk]),
                         {'collection_amount': '200', 'due_discount': '100', 'payment_method': 'Cash'})
        self.assertEqual(self.money(), (900, 700, 200))
        page = self.client.get(reverse('patients_registration'), {'view': 'list', 'edit_visit': self.visit.pk})
        self.assertContains(page, 'name="doctor_paid_amount" value="500.00"')
        self.assertContains(page, 'Collected later Tk 200.00, due discount Tk 100.00')
        self.update(doctor_paid_amount='600')
        self.assertEqual(self.money(), (900, 800, 100))
        ledger = build_report('', {'from_date': '2000-01-01', 'to_date': date.today().isoformat()})
        self.assertEqual((ledger['total_due'], ledger['total_collected']), (100, 800))
        before = self.money()
        self.assertIn('overpay', self.update(doctor_paid_amount='750')['Location'])  # 750 + 200 > 900
        self.assertIn('cannot+be+more', self.update(doctor_paid_amount='1001')['Location'])
        self.assertEqual(self.money(), before)

    def test_invalid_stale_returned_and_profile_rows_are_refused(self):
        before = self.money()
        self.assertIn('valid+phone', self.update(phone='12ab')['Location'])
        self.assertIn('valid+options', self.update(gender='Unknown')['Location'])
        self.assertIn('payment+type', self.update(doctor_payment_method='Gold')['Location'])
        stale = self.form(doctor_paid_amount='900', version='old')
        self.assertIn('changed', self.client.post(reverse('update_patient_visit', args=[self.visit.pk]), stale)['Location'])
        self.assertEqual(self.money(), before)
        profile = Patient.objects.create(name='Profile only', age=20, phone='01900000000', created_at='2026-11-01 10:00:00')
        response = self.client.post(reverse('update_patient_visit', args=[profile.pk]), self.form())
        self.assertIn('Patients+Profile', response['Location'])
        PatientVisitReturn.objects.create(return_no='VR-1', patient=self.visit, patient_name='Abdul Karim',
                                          return_date='2026-11-22', created_at='2026-11-22 12:00:00')
        self.assertIn('returned', self.update(doctor_paid_amount='900')['Location'])
        self.assertEqual(self.money(), before)
        page = self.client.get(reverse('patients_registration'), {'view': 'list', 'edit_visit': self.visit.pk})
        self.assertContains(page, 'can no longer be changed')

    def test_needs_registration_permission(self):
        staff = User.objects.create(username='viewer', password='unused')
        UserPermission.objects.create(user=staff, page_key='dashboard')
        self.sign_in(staff.pk, 'user')
        self.update(doctor_paid_amount='900')
        self.assertEqual(self.money()[1], 500)
        UserPermission.objects.create(user=staff, page_key='patients_registration')
        self.update(doctor_paid_amount='900')
        self.assertEqual(self.money()[1], 900)
