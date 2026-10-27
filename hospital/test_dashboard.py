import re
from django.test import TestCase, override_settings
from django.urls import reverse
from werkzeug.security import generate_password_hash
from hospital.models import Admin, Patient, User, UserPermission, TestBill, TestBillReturn
from hospital.dashboard_data import dashboard_details, monthly_billing


@override_settings(ROOT_URLCONF='pulse_hms.hospital_test_urls')
class DashboardDesignTests(TestCase):
    def setUp(self):
        self.admin = Admin.objects.create(username='dashboard-admin', password=generate_password_hash('TestPass123!'))
        session = self.client.session
        session['user_id'], session['role'] = self.admin.pk, 'admin'
        session.save()

    def patient(self, name='Dashboard patient', **values):
        return Patient.objects.create(name=name, age=28, gender='Female', phone='01712345678',
                                      created_at='2026-10-27 10:00:00', **values)

    def test_dashboard_renders_final_layout_and_supplied_hospital_image(self):
        response = self.client.get(reverse('dashboard'))
        self.assertEqual(response.status_code, 200)
        for text in ('WELCOME TO', 'Quick Actions', 'Recent Patients', "Today's Appointments",
                     'images/dashboard-hospital-exterior.png', 'css/dashboard-final.css', 'dashboard.js'):
            self.assertContains(response, text)
        self.assertNotContains(response, 'workspace-theme.css')
        self.assertNotContains(response, '$$$$')

    def test_recent_patients_are_bounded_and_restricted_accounts_do_not_see_records(self):
        for index in range(7):
            self.patient(f'Private dashboard patient {index}')
        data = dashboard_details('2026-10-27', patients_allowed=True, finances_allowed=False, appointments_allowed=False)
        self.assertEqual(len(data['recent_patients']), 5)
        self.assertEqual(data['recent_patients'][0]['name'], 'Private dashboard patient 6')
        staff = User.objects.create(username='overview-only', password=generate_password_hash('TestPass123!'))
        UserPermission.objects.create(user=staff, page_key='dashboard')
        session = self.client.session
        session['user_id'], session['role'] = staff.pk, 'user'
        session.save()
        response = self.client.get(reverse('dashboard'))
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, 'Private dashboard patient')
        self.assertContains(response, 'Patient records are not enabled for this account.')
        self.assertContains(response, 'Accounts access required')

    def test_denied_panels_do_not_query_private_records(self):
        with self.assertNumQueries(0):
            data = dashboard_details('2026-10-27', patients_allowed=False, finances_allowed=False, appointments_allowed=False)
        self.assertEqual(data['recent_patients'], [])
        self.assertEqual(data['today_appointments'], [])
        self.assertIsNone(data['monthly_revenue'])

    def test_monthly_revenue_uses_original_returned_bills_and_subtracts_returns(self):
        patient = self.patient(doctor_fee=500)
        bill = TestBill.objects.create(patient=patient, invoice_no='DASH-1', total_amount=0,
                                       created_at='2026-10-20 10:00:00')
        TestBillReturn.objects.create(test_bill=bill, patient_id=patient.pk, invoice_no='DASH-1',
                                      return_no='DASH-RETURN-1', original_total_amount=200,
                                      return_date='2026-10-21', created_at='2026-10-21 10:00:00')
        self.assertEqual(monthly_billing('2026-10'), 500)
        self.assertEqual(monthly_billing('2026-09'), 0)

    def test_today_appointments_exclude_cancelled_and_other_dates(self):
        from care.models import Account, Doctor, Schedule, Appointment
        doctor_user = Account.objects.create(name='Dr Dashboard', email='dash-doctor@example.test',
                                              password_hash='unused', role='doctor')
        doctor = Doctor.objects.create(user=doctor_user, specialty='Care', qualification='MBBS', fee=500)
        schedule = Schedule.objects.create(doctor=doctor, date='2026-10-27', start_time='10:00',
                                           end_time='14:00', interval=30, capacity=8, location='Room 1')
        tomorrow = Schedule.objects.create(doctor=doctor, date='2026-10-28', start_time='10:00',
                                           end_time='14:00', interval=30, capacity=8, location='Room 1')
        common = dict(guest_key='dashboard-test', age=25, fee=500, doctor_name='Dr Dashboard',
                      specialty='Care', location='Room 1', patient_address='Test address')
        Appointment.objects.create(token='dashboard-cancelled', schedule=schedule, serial=1, slot=0, patient_name='Cancelled visit',
                                   phone='01700000001', status='cancelled', **common)
        Appointment.objects.create(token='dashboard-current', schedule=schedule, serial=2, slot=1, patient_name='Current visit',
                                   phone='01700000002', **common)
        Appointment.objects.create(token='dashboard-tomorrow', schedule=tomorrow, serial=1, slot=0, patient_name='Tomorrow visit',
                                   phone='01700000003', **common)
        data = dashboard_details('2026-10-27', patients_allowed=False, finances_allowed=False, appointments_allowed=True)
        self.assertEqual(data['today_appointment_count'], 1)
        self.assertEqual(data['today_appointments'][0]['patient_name'], 'Current visit')
        self.assertEqual(data['today_appointments'][0]['time'], '10:30 AM')

    def test_workspace_shell_keeps_registration_controls_and_highlights_active_view(self):
        response = self.client.get(reverse('patients_registration') + '?view=list')
        self.assertEqual(response.status_code, 200)
        for marker in ('id="ws-sidebar"', 'data-ws-search', 'data-is-admin',
                       'id="newPatientNav"', 'id="patientListNav"', 'id="patientRegistrationForm"'):
            self.assertContains(response, marker)
        self.assertContains(response, 'class="ws-nav-link active" href="' + reverse('patients_registration') + '?view=list"')
        self.assertContains(response, 'workspace-dashboard.css')
        self.assertNotContains(response, 'medical-design.css')
        self.assertNotContains(response, 'project-buttons.css')

    def test_patient_pages_show_only_the_patient_navigation_links(self):
        for url in (reverse('patients_registration'), reverse('patients_registration') + '?view=list', reverse('patients_registration') + '?view=all', reverse('patients_info')):
            with self.subTest(url=url):
                response = self.client.get(url)
                self.assertEqual(response.status_code, 200)
                nav = re.search(r'<nav class="ws-navigation">(.*?)</nav>', response.content.decode(), re.S).group(1)
                self.assertEqual(re.findall(r'<span>(.*?)</span>', nav),
                                 ['Dashboard', 'Register Patients', 'Daily Patients', 'All Patients', 'Patients Info'])
                if url.endswith('?view=all'):
                    self.assertContains(response, 'class="ws-nav-link active" href="' + url + '"')
        other_page = self.client.get(reverse('doctors'))
        self.assertContains(other_page, '<span>Accounts &amp; Receivables</span>')

    def test_dashboard_patient_navigation_uses_registration_entry_point(self):
        response = self.client.get(reverse('dashboard'))
        nav = re.search(r'<nav id="sidebarMenu" class="sidebar-menu">(.*?)</nav>', response.content.decode(), re.S).group(1)
        self.assertIn('<span>Register Patient</span>', nav)
        for label in ('Daily Patients List', 'All Patients List', 'Patients Info'):
            self.assertNotIn('<span>' + label + '</span>', nav)

    def test_workspace_navigation_respects_staff_page_grants(self):
        staff = User.objects.create(username='registration-clerk', password=generate_password_hash('TestPass123!'))
        UserPermission.objects.create(user=staff, page_key='patients_registration')
        session = self.client.session
        session['user_id'], session['role'] = staff.pk, 'user'
        session.save()
        response = self.client.get(reverse('patients_registration'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, '<strong>registration-clerk</strong>')
        self.assertNotContains(response, '<span>Accounts &amp; Receivables</span>')
        self.assertNotContains(response, '<span>Administration</span>')
