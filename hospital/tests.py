from django.test import override_settings
import re
from django.test import TestCase
from django.test import Client
from django.urls import reverse
from django.contrib.staticfiles import finders
from django.contrib import admin as django_admin
from django.apps import apps
from django.conf import settings
from django.db import connection
from werkzeug.security import check_password_hash, generate_password_hash
from hospital.urls import urlpatterns
from hospital.models import (
    Admin, Admission, DischargeBill, Doctor, DoctorPrescription, MedicineSale,
    InpatientMedication, InpatientRound, InpatientTestOrder, MedicineTransaction,
    Patient, Service, TestBill, TestBillItem, User,
)

TEST_ADMIN_USERNAME = 'database-admin'
TEST_ADMIN_PASSWORD = 'database-test-password'


@override_settings(ROOT_URLCONF="pulse_hms.hospital_test_urls", CSRF_FAILURE_VIEW="hospital.csrf.csrf_failure")
class DjangoAdminRegistrationTests(TestCase):
    def test_all_hospital_models_are_registered(self):
        hospital_models = apps.get_app_config('hospital').get_models()

        for model in hospital_models:
            with self.subTest(model=model.__name__):
                self.assertTrue(django_admin.site.is_registered(model))


def create_test_admin():
    return Admin.objects.create(
        username=TEST_ADMIN_USERNAME,
        password=generate_password_hash(TEST_ADMIN_PASSWORD),
        email='database-admin@example.com',
    )

@override_settings(ROOT_URLCONF="pulse_hms.hospital_test_urls", CSRF_FAILURE_VIEW="hospital.csrf.csrf_failure")
class SmokeTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = create_test_admin()

    def test_login_page(self):
        response = self.client.get(reverse('login'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'href="/static/css/login.css"')
        self.assertIsNotNone(finders.find('css/login.css'))

    def test_database_admin_login(self):
        response = self.client.post(reverse('login'), {
            'username': TEST_ADMIN_USERNAME,
            'password': TEST_ADMIN_PASSWORD,
        })
        self.assertEqual(response.status_code, 302)

    def test_environment_root_admin_is_not_accepted(self):
        response = self.client.post(reverse('login'), {
            'username': 'admin',
            'password': 'change-me-now',
        })
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Invalid username or password.')

    def test_login_form_is_csrf_protected_and_usable(self):
        csrf_client = Client(enforce_csrf_checks=True)
        get_response = csrf_client.get(reverse('login'))
        token = get_response.cookies['csrftoken'].value

        rejected = Client(enforce_csrf_checks=True).post(reverse('login'), {
            'username': TEST_ADMIN_USERNAME,
            'password': TEST_ADMIN_PASSWORD,
        })
        accepted = csrf_client.post(reverse('login'), {
            'csrfmiddlewaretoken': token,
            'username': TEST_ADMIN_USERNAME,
            'password': TEST_ADMIN_PASSWORD,
        })

        self.assertEqual(rejected.status_code, 302)
        self.assertEqual(accepted.status_code, 302)

    def test_csrf_failure_returns_user_to_fresh_form(self):
        csrf_client = Client(enforce_csrf_checks=True)
        session = csrf_client.session
        session['user_id'] = self.admin.id
        session['role'] = 'admin'
        session.save()
        form_response = csrf_client.get(reverse('add_doctor'))
        stale_token = re.search(
            r'name="csrfmiddlewaretoken" value="([^"]+)"',
            form_response.content.decode(),
        ).group(1)
        csrf_client.cookies['csrftoken'] = 'a' * 32

        response = csrf_client.post(
            reverse('add_doctor'),
            {'csrfmiddlewaretoken': stale_token},
            HTTP_REFERER='http://testserver/add_doctor',
        )

        self.assertEqual(response.status_code, 302)
        self.assertIn('/add_doctor?error=', response['Location'])

    def test_add_doctor_with_fresh_csrf_token(self):
        csrf_client = Client(enforce_csrf_checks=True)
        login_page = csrf_client.get(reverse('login'))
        login_token = re.search(
            r'name="csrfmiddlewaretoken" value="([^"]+)"',
            login_page.content.decode(),
        ).group(1)
        login_response = csrf_client.post(reverse('login'), {
            'csrfmiddlewaretoken': login_token,
            'username': TEST_ADMIN_USERNAME,
            'password': TEST_ADMIN_PASSWORD,
        })
        self.assertEqual(login_response.status_code, 302)

        doctor_page = csrf_client.get(reverse('add_doctor'))
        doctor_token = re.search(
            r'name="csrfmiddlewaretoken" value="([^"]+)"',
            doctor_page.content.decode(),
        ).group(1)
        response = csrf_client.post(reverse('add_doctor'), {
            'csrfmiddlewaretoken': doctor_token,
            'name': 'CSRF Test Doctor', 'phone': '01400000000',
            'email': 'csrf-doctor@example.com', 'specialization': 'Medicine',
            'designation': 'Consultant', 'department': 'Medicine',
            'license_number': 'CSRF-1', 'availability': 'Daily',
            'experience': '2', 'room_number': '104', 'consultation_fee': '500',
        })

        self.assertEqual(response.status_code, 302)
        self.assertTrue(Doctor.objects.filter(name='CSRF Test Doctor', is_active=1).exists())

    def test_all_patients_button_opens_all_patients_list(self):
        session = self.client.session
        session['user_id'] = self.admin.id
        session['role'] = 'admin'
        session.save()

        all_patients_url = f"{reverse('patients_registration')}?view=all"
        response = self.client.get(all_patients_url)

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, '<h2><i class="fas fa-list"></i> All Patients List</h2>', html=True)
        self.assertContains(response, f'href="{all_patients_url}"')
        self.assertContains(response, f'data-all-url="{all_patients_url}"')
        self.assertContains(response, 'onclick="window.location.href=this.dataset.allUrl; return false;"')

    def test_key_report_pages_for_database_admin(self):
        session = self.client.session
        session['user_id'] = self.admin.id
        session['role'] = 'admin'
        session.save()
        for url in (
            reverse('admin_portal'),
            reverse('follow_up_dashboard'),
            reverse('patient_reports'),
            reverse('daily_expenses'),
            reverse('all_transation'),
            reverse('all_transation_print'),
            reverse('pathology_dashboard'),
            reverse('medicine_stock_dashboard'),
            reverse('medicine_sales'),
            reverse('medicine_monthly_report'),
            reverse('patients_registration'),
            reverse('test_due_collection'),
        ):
            with self.subTest(url=url):
                response = self.client.get(url)
                self.assertEqual(response.status_code, 200)

    def test_all_static_routes_do_not_crash_for_database_admin(self):
        session = self.client.session
        session['user_id'] = self.admin.id
        session['role'] = 'admin'
        session.save()

        for pattern in urlpatterns:
            route = str(pattern.pattern)
            if '<' in route:
                continue
            url = f'/{route}'
            with self.subTest(route=route, name=pattern.name):
                response = self.client.get(url)
                self.assertLess(response.status_code, 500)
                if response.status_code == 200 and response.get('Content-Type', '').startswith('text/html'):
                    self.assertNotContains(response, 'href="#"')
                    self.assertNotContains(response, 'action="#"')
                    self.assertNotContains(response, 'data-list-url="#"')
                    body = response.content.decode(response.charset or 'utf-8')
                    static_paths = re.findall(r'(?:href|src)="/static/([^"?]+)', body)
                    for static_path in static_paths:
                        self.assertIsNotNone(
                            finders.find(static_path),
                            f'Missing static asset {static_path!r} rendered by {url!r}',
                        )
                    post_forms = re.findall(
                        r'(?is)<form\b(?=[^>]*\bmethod=["\']post["\'])[^>]*>.*?</form>',
                        body,
                    )
                    for form in post_forms:
                        self.assertIn('name="csrfmiddlewaretoken"', form)

    def test_required_hospital_assets_exist(self):
        for filename in ('logo.png', 'background.png'):
            with self.subTest(filename=filename):
                self.assertTrue((settings.BASE_DIR / 'assets' / filename).is_file())

    def test_admin_can_edit_admin_and_employee_information(self):
        session = self.client.session
        session['user_id'] = self.admin.id
        session['role'] = 'admin'
        session.save()

        admin_response = self.client.post(reverse('update_account'), {
            'account_type': 'admin',
            'account_id': str(self.admin.id),
            'username': 'renamed-admin',
            'email': 'renamed-admin@example.com',
            'new_password': 'new-database-password',
            'confirm_password': 'new-database-password',
        })
        self.assertEqual(admin_response.status_code, 302)
        self.admin.refresh_from_db()
        self.assertEqual(self.admin.username, 'renamed-admin')
        self.assertEqual(self.admin.email, 'renamed-admin@example.com')
        self.assertTrue(check_password_hash(self.admin.password, 'new-database-password'))

        original_user_hash = generate_password_hash('employee-password')
        employee = User.objects.create(
            username='employee', password=original_user_hash,
            email='employee@example.com',
        )
        user_response = self.client.post(reverse('update_account'), {
            'account_type': 'user',
            'account_id': str(employee.id),
            'username': 'renamed-employee',
            'email': 'renamed-employee@example.com',
            'new_password': '',
            'confirm_password': '',
        })
        self.assertEqual(user_response.status_code, 302)
        employee.refresh_from_db()
        self.assertEqual(employee.username, 'renamed-employee')
        self.assertEqual(employee.email, 'renamed-employee@example.com')
        self.assertEqual(employee.password, original_user_hash)


@override_settings(ROOT_URLCONF="pulse_hms.hospital_test_urls", CSRF_FAILURE_VIEW="hospital.csrf.csrf_failure")
class DataBackedRouteTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = create_test_admin()
        cls.patient = Patient.objects.create(
            daily_patient_id=1, name='Route Test Patient', age=30,
            gender='Other', phone='01700000000', dob='1996-01-01',
            blood_group='O+', address='Test Address', created_at='2026-07-15 10:00:00',
            doctor_fee=500, doctor_paid_amount=300, doctor_due_amount=200,
        )
        cls.doctor = Doctor.objects.create(
            name='Route Test Doctor', phone='01800000000', email='doctor@example.com',
            specialization='Medicine', designation='Consultant', department='Medicine',
            license_number='TEST-1', availability='Daily', experience=5,
            room_number='101', consultation_fee=500,
        )
        cls.service = Service.objects.create(
            name='CBC', type='Test', price=500, sample_type='Blood',
            test_category='Hematology', unit='g/dL', reference_ranges='Normal',
        )
        cls.admission = Admission.objects.create(
            patient=cls.patient, doctor=cls.doctor, admission_date='2026-07-15',
            ward='General', bed_number='A-1', reason='Observation',
            created_at='2026-07-15 10:00:00',
        )
        cls.discharge_bill = DischargeBill.objects.create(
            admission=cls.admission, patient=cls.patient, patient_uhid=cls.patient.id,
            bill_no='DB-TEST-1', admission_date='2026-07-15', discharge_date='2026-07-15',
            total_amount=1000, gross_amount=1000, paid_amount=800, due_amount=200,
            created_at='2026-07-15 12:00:00', updated_at='2026-07-15 12:00:00',
        )
        cls.test_bill = TestBill.objects.create(
            invoice_no='TB-TEST-1', patient=cls.patient, subtotal=500,
            total_amount=500, received_amount=300, due_amount=200,
            created_at='2026-07-15 11:00:00',
        )
        cls.test_item = TestBillItem.objects.create(
            test_bill=cls.test_bill, service=cls.service, test_name='CBC', price=500,
        )
        cls.sale = MedicineSale.objects.create(
            invoice_no='MS-TEST-1', customer_name=cls.patient.name,
            grand_total=100, received_amount=100, sale_date='2026-07-15',
            created_at='2026-07-15 11:30:00',
        )
        cls.transaction = MedicineTransaction.objects.create(
            medicine_name='Test Medicine', batch_no='B-1', transaction_type='purchase',
            quantity=10, price=10, transaction_date='2026-07-15',
            created_at='2026-07-15 09:00:00',
        )
        cls.prescription = DoctorPrescription.objects.create(
            prescription_no='RX-TEST-1', prescription_date='2026-07-15',
            patient=cls.patient, doctor=cls.doctor, created_at='2026-07-15 12:30:00',
        )

    def setUp(self):
        session = self.client.session
        session['user_id'] = self.admin.id
        session['role'] = 'admin'
        session.save()

    def test_data_backed_display_routes_do_not_crash(self):
        urls = (
            reverse('admission_details', args=[self.admission.id]),
            reverse('admission_form_print', args=[self.admission.id]),
            reverse('concern_paper', args=[self.admission.id]),
            reverse('discharge_bill_print', args=[self.admission.id]),
            reverse('saved_discharge_bill_print', args=[self.discharge_bill.id]),
            reverse('discharge_due_details', args=[self.discharge_bill.id]),
            reverse('medicine_sales_print', args=[self.sale.id]),
            reverse('medicine_stock_movements', args=['purchase']),
            reverse('pathology_result_print', args=[self.test_item.id]),
            reverse('get_doctor_prescription_draft', args=[self.patient.id]),
            reverse('saved_doctor_prescription', args=[self.prescription.id]),
            reverse('doctor_prescription_list'),
            reverse('patient_details_bill', args=[self.patient.id]),
            reverse('patient_visits_print', args=[self.patient.id]),
            reverse('patient_pathology_print', args=[self.patient.id]),
            reverse('ticket_print', args=[self.patient.id]),
            reverse('patient_prescribed_tests', args=[self.patient.id]),
            reverse('test_bill_details', args=[self.test_bill.id]),
            reverse('test_bill_print', args=[self.test_bill.id]),
            reverse('test_due_details', args=[self.test_bill.id]),
        )
        for url in urls:
            with self.subTest(url=url):
                response = self.client.get(url)
                self.assertLess(response.status_code, 500)

    def test_discharge_bill_print_saves_new_bill_and_discharges(self):
        DischargeBill.objects.filter(admission=self.admission).delete()
        Admission.objects.filter(pk=self.admission.pk).update(status='Admitted')

        form = {'discharge_date': '2026-07-16', 'bed_charge': '500',
                'doctor_fee': '100', 'discount': '50', 'paid': '600', 'payment_method': 'Cash', 'delivery_type': 'NVD'}
        # Opening the print link (GET) must never save a bill or discharge the patient.
        self.client.get(reverse('discharge_bill_print', args=[self.admission.id]), form)
        self.assertFalse(DischargeBill.objects.filter(admission=self.admission).exists())
        self.assertEqual(Admission.objects.get(pk=self.admission.pk).status, 'Admitted')

        response = self.client.post(reverse('discharge_bill_print', args=[self.admission.id]), form)

        bill = DischargeBill.objects.get(admission=self.admission)
        self.assertRedirects(response, reverse('saved_discharge_bill_print', args=[bill.id]), fetch_redirect_response=False)
        self.assertEqual(bill.stay_days, 2)
        self.assertEqual(bill.total_amount, 1100)
        self.assertEqual(bill.gross_amount, 1050)
        self.assertEqual(bill.due_amount, 450)
        self.assertEqual(bill.payment_method, 'Cash')
        self.assertEqual(Admission.objects.get(pk=self.admission.pk).status, 'Discharged')

    def test_patient_profile_records_discharge_bill(self):
        response = self.client.get(reverse('patients_info'))

        self.assertEqual(response.status_code, 200)
        html = response.content.decode()
        self.assertIn('Discharge Bills <span class="pp-tab-count">1</span>', html)  # tab count badge
        self.assertIn('DB-TEST-1', html)
        self.assertIn(
            reverse('saved_discharge_bill_print', args=[self.discharge_bill.id]) + '?return_to=profile',
            html,
        )
        self.assertIn('<td>Discharge</td>', html)
        self.assertIn('<strong>Discharge bill</strong>', html)
        expected_total = (
            float(self.patient.doctor_fee or 0)
            + float(self.test_bill.total_amount or 0)
            + float(self.discharge_bill.gross_amount or 0)
        )
        self.assertIn('Tk %.2f' % expected_total, html)

    def test_inpatient_workspace_is_doctor_focused(self):
        Admission.objects.filter(pk=self.admission.pk).update(status='Admitted')
        response = self.client.get(reverse('inpatient_patient_workspace', args=[self.admission.id]))
        self.assertEqual(response.status_code, 200)
        # The old page header block is gone; the page title still names the page.
        self.assertNotContains(response, 'Inpatient Clinical Command')
        self.assertNotContains(response, 'Live inpatient care')
        self.assertContains(response, '<title>Admitted Patients Management</title>', html=False)
        for text in ('Rounds today', 'Round due', 'Record round', 'Add medicine', 'Order test',
                     'Latest vitals', 'No doctor round recorded yet.'):
            self.assertContains(response, text)
        self.assertContains(response, reverse('discharge_bill') + f'?admission_id={self.admission.id}')

    def test_doctors_page_lists_doctors_as_cards_with_summary(self):
        response = self.client.get(reverse('doctors'))
        self.assertEqual(response.status_code, 200)
        html = response.content.decode()
        doctor = Doctor.objects.first()
        self.assertIn(f'<h2>{doctor.name}</h2>', html)
        for text in ('Total doctors', 'Patients today', 'Average fee', 'id="drmConfirm"', 'css/doctors-modern.css',
                     reverse('edit_doctor', args=[doctor.id]), reverse('delete_doctor', args=[doctor.id])):
            self.assertIn(text, html)

    def test_doctor_form_keeps_typed_values_and_prefills_edit(self):
        doctor = Doctor.objects.first()
        page = self.client.get(reverse('edit_doctor', args=[doctor.id])).content.decode()
        self.assertIn('<h1>Edit Doctor</h1>', page)
        self.assertIn(f'name="name" value="{doctor.name}"', page)
        self.assertIn('Update Doctor', page)
        rejected = self.client.post(reverse('add_doctor'), {'name': 'Dr. Typed Name', 'phone': '01700000000'})
        html = rejected.content.decode()
        self.assertIn('Please fill in all required fields.', html)
        self.assertIn('name="name" value="Dr. Typed Name"', html)

    def test_duty_board_saves_entry_and_offers_day_navigation(self):
        from hospital.models import DutyRecord
        url = reverse('duty_management')
        saved = self.client.post(url, {'staff_role': 'nurse', 'staff_name': 'Sister Test', 'duty_date': '2026-11-14',
                                       'shift': 'Night', 'ward': '103', 'round_completed': 'on', 'notes': 'Checked'})
        self.assertEqual(saved.status_code, 302)
        self.assertTrue(DutyRecord.objects.filter(staff_name='Sister Test', shift='Night').exists())
        html = self.client.get(url, {'date': '2026-11-14'}).content.decode()
        for text in ('Sister Test', 'id="drmDutyDrawer"', 'date=2026-11-13', 'date=2026-11-15', 'Save Duty Entry'):
            self.assertIn(text, html)

    def test_inpatient_workspace_uses_entry_drawers_and_medicine_suggestions(self):
        from hospital.models import PrescriptionMedicine
        Admission.objects.filter(pk=self.admission.pk).update(status='Admitted')
        PrescriptionMedicine.objects.create(name='Drawer Suggestion 5 mg')
        PrescriptionMedicine.objects.create(name='Hidden Suggestion', is_active=False)
        response = self.client.get(reverse('inpatient_patient_workspace', args=[self.admission.id]))
        html = response.content.decode()
        for name in ('rounds', 'medications', 'tests'):
            self.assertIn(f'id="ipDrawer-{name}"', html)
            self.assertIn(f'data-open-drawer="{name}"', html)
        for target in ('add_inpatient_round', 'add_inpatient_medication', 'add_inpatient_test'):
            self.assertIn(f'action="{reverse(target, args=[self.admission.id])}"', html)
        self.assertIn('<option value="Drawer Suggestion 5 mg">', html)
        self.assertNotIn('Hidden Suggestion', html)
        self.assertIn('data-rail-filter="due"', html)
        self.assertIn('css/inpatient-modern.css', html)

    def test_deleting_linked_doctor_preserves_history(self):
        response = self.client.post(reverse('delete_doctor', args=[self.doctor.id]))

        self.assertEqual(response.status_code, 302)
        self.doctor.refresh_from_db()
        self.assertEqual(self.doctor.is_active, 0)
        self.assertTrue(Admission.objects.filter(doctor=self.doctor).exists())

    def test_admission_reference_displays_actual_free_beds(self):
        from hospital.legacy_views import BED_NUMBER_OPTIONS

        Admission.objects.filter(pk=self.admission.pk).update(
            room_number=BED_NUMBER_OPTIONS[0], status='Admitted',
        )
        response = self.client.get(reverse('admissions'), {'date': '2026-07-15'})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, f'{len(BED_NUMBER_OPTIONS) - 1} Available')
        self.assertContains(response, 'admission-reference.css')
        self.assertContains(response, 'aria-controls="admPanelOld"')  # "Old admitted" list tab

    def test_pathology_reports_use_invoice_amounts_and_catalog_sample(self):
        TestBill.objects.filter(pk=self.test_bill.pk).update(
            payment_method='Card', total_amount=450, received_amount=200,
            due_amount=250, referred_by='Referring Clinician',
        )
        response = self.client.get(reverse('patient_reports'), {'date': '2026-07-15'})
        self.assertEqual(response.status_code, 200)
        for value in ('Pathology Reports', 'Payment Information', 'Total Summary',
                      'data-payment="Card"', 'data-total="450.0"',
                      'data-paid="200.0"', 'data-due="250.0"',
                      'data-doctor="Referring Clinician"', 'data-sample="Blood"',
                      'data-price="500.0"', self.patient.address):
            self.assertContains(response, value)
        self.assertContains(response, reverse('pathology_result_print', args=[self.test_item.pk]))

    def test_pathology_reports_empty_date_has_no_stale_patient(self):
        response = self.client.get(reverse('patient_reports'), {'date': '2000-01-01'})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'No patients for this date')
        self.assertNotContains(response, self.test_bill.invoice_no)

    def test_patients_profile_includes_saved_documents_and_consultation_due(self):
        response = self.client.get(reverse('patients_info'), {'keyword': 'route test patient'})
        self.assertEqual(response.status_code, 200)
        for value in ('Patients Profile', 'Personal Information', 'Quick Actions',
                      'Recent Visits', 'Latest Transactions', 'Test Reports', 'Documents',
                      self.prescription.prescription_no, self.test_item.test_name):
            self.assertContains(response, value)
        # Modern layer: its stylesheet, tab count badges and the due flag in the header.
        self.assertContains(response, 'css/patient-profile-modern.css')
        self.assertContains(response, 'class="pp-tab-count')
        self.assertContains(response, 'class="pp-due-flag"')
        expected_due = (
            float(self.patient.doctor_due_amount or 0)
            + float(self.test_bill.due_amount or 0)
            + float(self.discharge_bill.due_amount or 0)
        )
        self.assertContains(response, 'Tk %.2f' % expected_due)
        self.assertContains(response, reverse('saved_doctor_prescription', args=[self.prescription.pk]))
        self.assertContains(response, reverse('pathology_result_print', args=[self.test_item.pk]))

    def test_patients_profile_supports_an_empty_search_result(self):
        response = self.client.get(reverse('patients_info'), {'keyword': 'no-such-patient-987654'})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'id="emptyPatientProfile"')
        self.assertNotContains(response, 'data-patient-id=')

    def test_registration_search_matches_name_phone_uhid_and_ticket(self):
        Patient.objects.filter(pk=self.patient.pk).update(daily_patient_id=7)
        for keyword in ('route test patient', '01700000000', f'AJH{self.patient.uhid_number}', '7'):
            with self.subTest(keyword=keyword):
                response = self.client.get(reverse('search_registered_patient'), {'keyword': keyword})
                self.assertEqual(response.status_code, 200)
                self.assertTrue(response.json()['success'])
                self.assertIn(self.patient.pk, [p['id'] for p in response.json()['patients']])

    def test_registration_search_accepts_single_digit_uhid(self):
        patient, _ = Patient.objects.get_or_create(pk=9, defaults={
            'name': 'Single Digit Patient', 'age': 25, 'gender': 'Other',
            'phone': '01900000009', 'dob': '', 'blood_group': 'O+', 'address': 'Dhaka',
        })
        response = self.client.get(reverse('search_registered_patient'), {'keyword': str(patient.uhid_number)})
        self.assertIn(patient.pk, [p['id'] for p in response.json()['patients']])

    def test_registration_save_print_respects_paper_format(self):
        for print_format, ajax in (('a5', False), ('thermal', False), ('thermal', True)):
            with self.subTest(print_format=print_format, ajax=ajax):
                response = self.client.post(reverse('add_patient'), {
                    'name': f'Print {print_format} {ajax}', 'age': '25',
                    'gender': 'Other', 'phone': '01900000000', 'blood_group': 'A+',
                    'address': 'Print Test Address', 'patient_status': 'NEW',
                    'doctor_name': self.doctor.name, 'save_action': 'save_print',
                    'doctor_paid_amount': '300', 'print_format': print_format,
                }, **({'HTTP_X_REQUESTED_WITH': 'XMLHttpRequest'} if ajax else {}))
                self.assertEqual(response.status_code, 200 if ajax else 302)
                url = response.json()['print_url'] if ajax else response.url
                self.assertIn('print_format=' + print_format, url)
                printed = self.client.get(url)
                self.assertContains(printed, f'class="{print_format}-ticket"')
                self.assertContains(printed, 'Print Test Address')
                if print_format == 'thermal':
                    self.assertContains(printed, 'ticket_thermal.css')
                    self.assertContains(printed, 'Thermal · 80 mm')
                else:
                    self.assertNotContains(printed, 'ticket_thermal.css')

    def test_ticket_defaults_to_a5_for_missing_or_invalid_format(self):
        url = reverse('ticket_print', args=[self.patient.pk])
        for query in ('', '?print_format=unsupported'):
            response = self.client.get(url + query)
            self.assertContains(response, 'class="a5-ticket"')
            self.assertNotContains(response, 'ticket_thermal.css')

    def test_registration_payment_type_is_saved_and_printed(self):
        for method in ('Cash', 'Bkash', 'Nagad', 'Card', 'Bank'):
            with self.subTest(method=method):
                response = self.client.post(reverse('add_patient'), {
                    'name': 'Payment ' + method, 'age': '25', 'age_unit': 'Y',
                    'gender': 'Other', 'phone': '01900000000', 'blood_group': 'A+',
                    'address': 'Payment Address', 'patient_status': 'NEW',
                    'doctor_name': self.doctor.name, 'save_action': 'save_print',
                    'doctor_paid_amount': '300', 'doctor_payment_method': method,
                })
                self.assertEqual(response.status_code, 302)
                patient = Patient.objects.get(name='Payment ' + method)
                self.assertEqual(patient.doctor_payment_method, method)
                self.assertEqual(patient.doctor_paid_amount, 300)
                self.assertEqual(patient.doctor_due_amount, 200)
                self.assertContains(self.client.get(reverse('ticket_print', args=[patient.pk])), method)

    def test_registration_rejects_unknown_payment_type(self):
        count = Patient.objects.count()
        response = self.client.post(reverse('add_patient'), {
            'doctor_payment_method': 'unsupported',
        }, HTTP_X_REQUESTED_WITH='XMLHttpRequest')
        self.assertEqual(response.status_code, 400)
        self.assertEqual(Patient.objects.count(), count)

    def test_core_registration_and_catalog_workflows(self):
        patient_response = self.client.post(
            f"{reverse('add_patient')}?next=patients_registration",
            {
                'name': 'New Workflow Patient', 'age': '25', 'age_unit': 'Y',
                'gender': 'Other', 'phone': '01900000000', 'blood_group': 'A+',
                'address': 'Workflow Address', 'patient_status': 'NEW',
                'doctor_name': self.doctor.name, 'doctor_designation': self.doctor.designation,
                'referer_name': 'Self', 'save_action': 'register',
            },
        )
        self.assertEqual(patient_response.status_code, 302)
        self.assertTrue(Patient.objects.filter(name='New Workflow Patient').exists())
        self.assertEqual(Patient.objects.get(name='New Workflow Patient').doctor_payment_method, 'Cash')

        doctor_response = self.client.post(reverse('add_doctor'), {
            'name': 'New Workflow Doctor', 'phone': '01600000000',
            'email': 'new-doctor@example.com', 'specialization': 'Surgery',
            'designation': 'Consultant', 'department': 'Surgery',
            'license_number': 'TEST-2', 'availability': 'Daily',
            'experience': '4', 'room_number': '102', 'consultation_fee': '600',
        })
        self.assertEqual(doctor_response.status_code, 302)
        self.assertTrue(Doctor.objects.filter(name='New Workflow Doctor').exists())

        service_response = self.client.post(reverse('add_service'), {
            'name': 'Workflow Test', 'type': 'test', 'price': '750',
            'sample_type': 'Blood', 'test_category': 'General',
            'unit': 'mg/dL', 'reference_ranges': '10-20',
        })
        self.assertEqual(service_response.status_code, 302)
        self.assertTrue(Service.objects.filter(name='Workflow Test').exists())

    def test_inpatient_clinical_workspace_records_round_medicine_and_test(self):
        workspace_url = reverse('inpatient_patient_workspace', args=[self.admission.id])
        page = self.client.get(workspace_url)
        self.assertEqual(page.status_code, 200)
        self.assertContains(page, 'Admitted Patients Management')
        self.assertContains(page, self.patient.name)

        round_response = self.client.post(
            reverse('add_inpatient_round', args=[self.admission.id]),
            {
                'doctor_id': str(self.doctor.id), 'round_date': '2026-07-16',
                'round_time': '10:30', 'blood_pressure': '120/80',
                'temperature': '98.6', 'pulse': '72', 'spo2': '98%',
                'clinical_observation': 'Patient is clinically stable.',
                'assessment': 'Improving', 'care_plan': 'Continue monitoring.',
            },
        )
        self.assertEqual(round_response.status_code, 302)
        self.assertTrue(InpatientRound.objects.filter(admission=self.admission).exists())

        medicine_response = self.client.post(
            reverse('add_inpatient_medication', args=[self.admission.id]),
            {
                'medicine_name': 'Paracetamol', 'dose': '500 mg',
                'route': 'Oral', 'frequency': 'Twice daily',
                'duration': '3 days', 'start_date': '2026-07-16',
                'instructions': 'After food',
            },
        )
        self.assertEqual(medicine_response.status_code, 302)
        self.assertTrue(InpatientMedication.objects.filter(admission=self.admission).exists())

        inpatient_service = Service.objects.create(
            name='Inpatient CBC', type='test', price=500, sample_type='Blood',
            test_category='Hematology', unit='g/dL', reference_ranges='Normal',
        )
        test_response = self.client.post(
            reverse('add_inpatient_test', args=[self.admission.id]),
            {'service_id': str(inpatient_service.id), 'priority': 'Urgent', 'clinical_note': 'Monitor infection.'},
        )
        self.assertEqual(test_response.status_code, 302)
        self.assertTrue(InpatientTestOrder.objects.filter(admission=self.admission, priority='Urgent').exists())

    def test_catalog_database_defaults_support_legacy_inserts(self):
        with connection.cursor() as cursor:
            cursor.execute(
                '''
                INSERT INTO doctors (
                    name, phone, email, specialization, designation, department,
                    license_number, availability, experience, room_number, consultation_fee
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                RETURNING is_active
                ''',
                (
                    'Database Default Doctor', '01500000000', 'default@example.com',
                    'Medicine', 'Consultant', 'Medicine', 'DEFAULT-1', 'Daily',
                    3, '103', 400,
                ),
            )
            self.assertEqual(cursor.fetchone()[0], 1)

            cursor.execute(
                '''
                INSERT INTO services (name, type, price)
                VALUES (%s, %s, %s)
                RETURNING is_active
                ''',
                ('Database Default Service', 'doctor', 400),
            )
            self.assertEqual(cursor.fetchone()[0], 1)
