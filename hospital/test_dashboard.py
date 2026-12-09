import re
from django.test import TestCase, override_settings
from django.urls import reverse
from werkzeug.security import generate_password_hash
from hospital.models import Admin, Patient, User, UserPermission, TestBill, TestBillReturn
from hospital.dashboard_data import dashboard_details, monthly_billing
from django.db import connection
from django.test.utils import CaptureQueriesContext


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
        self.assertNotContains(response, 'Monthly Revenue')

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
        self.assertRegex(response.content.decode(),
                         r'class="ws-nav-link active"\s+href="' + re.escape(reverse('patients_registration') + '?view=list') + '"')
        self.assertContains(response, 'workspace-dashboard.css')
        self.assertNotContains(response, 'medical-design.css')
        self.assertNotContains(response, 'project-buttons.css')

    def test_workspace_pages_keep_the_dashboard_sidebar_and_link_order(self):
        dashboard = self.client.get(reverse('dashboard')).content.decode()
        dashboard_nav = re.search(r'<nav class="ws-navigation"[^>]*>(.*?)</nav>', dashboard, re.S).group(1)
        expected_links = re.findall(r'href="([^"]+)"', dashboard_nav)
        expected_labels = re.findall(r'<span>(.*?)</span>', dashboard_nav)
        # Patients Profile is a full-window page (no sidebar): see test_patients_profile_owns_the_window.
        for url in (reverse('patients_registration'), reverse('patients_registration') + '?view=list', reverse('patients_registration') + '?view=all'):
            with self.subTest(url=url):
                response = self.client.get(url)
                self.assertEqual(response.status_code, 200)
                nav = re.search(r'<nav class="ws-navigation"[^>]*>(.*?)</nav>', response.content.decode(), re.S).group(1)
                self.assertEqual(re.findall(r'<span>(.*?)</span>', nav),
                                 ['Dashboard', 'Register Patients', 'Daily Patients', 'All Patients', 'Patients Profile'])
                self.assertEqual(nav.count('aria-current="page"'), 1)
        for endpoint in ('doctors', 'tests'):
            response = self.client.get(reverse(endpoint))
            self.assertEqual(response.status_code, 200)
            nav = re.search(r'<nav class="ws-navigation"[^>]*>(.*?)</nav>', response.content.decode(), re.S).group(1)
            self.assertEqual(re.findall(r'href="([^"]+)"', nav), expected_links)
            self.assertRegex(response.content.decode(), r'class="ws-nav-link active"\s+href="' + re.escape(reverse(endpoint)) + '"')
        # Admission pages have their own sidebar group (admission, records, discharge).
        response = self.client.get(reverse('admissions'))
        self.assertContains(response, 'data-workspace-group="admission"')
        self.assertRegex(response.content.decode(), r'class="ws-nav-link active"\s+href="' + re.escape(reverse('admissions')) + '"')

    def test_dashboard_patient_navigation_uses_registration_entry_point(self):
        response = self.client.get(reverse('dashboard'))
        nav = re.search(r'<nav class="ws-navigation"[^>]*>(.*?)</nav>', response.content.decode(), re.S).group(1)
        self.assertIn('<span>Register Patient</span>', nav)
        for label in ('Daily Patients List', 'All Patients List', 'Patients Profile'):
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

    def test_sidebar_identity_and_permissions_are_read_once_per_request(self):
        staff = User.objects.create(username='fast-clerk', password=generate_password_hash('TestPass123!'))
        for page in ('dashboard', 'patients_registration', 'admissions'):
            UserPermission.objects.create(user=staff, page_key=page)
        session = self.client.session
        session['user_id'], session['role'] = staff.pk, 'user'
        session.save()
        with CaptureQueriesContext(connection) as captured:
            response = self.client.get(reverse('dashboard'))
        self.assertEqual(response.status_code, 200)
        sql = [query['sql'].lower() for query in captured if query['sql'].lstrip().lower().startswith('select')]
        self.assertEqual(sum('from users where id' in query for query in sql), 1)
        self.assertEqual(sum('from user_permissions' in query for query in sql), 1)
        # Revocation takes effect on the next request; there is no cross-request cache.
        UserPermission.objects.filter(user=staff, page_key='admissions').delete()
        response = self.client.get(reverse('dashboard'))
        self.assertNotContains(response, '<span>Admission</span>')
        self.assertEqual(self.client.get(reverse('admissions')).status_code, 302)

    def test_workspace_fonts_are_local(self):
        for endpoint in ('dashboard', 'admissions'):
            response = self.client.get(reverse(endpoint))
            self.assertContains(response, 'vendor/fontawesome/css/all.min.css')
            self.assertContains(response, 'workspace-sidebar.css')
            self.assertNotContains(response, 'fonts.googleapis.com')
            self.assertNotContains(response, 'cdnjs.cloudflare.com')

    def test_patients_profile_owns_the_window(self):
        # A browser load or reload is the full-window page itself, never the sidebar frame shell.
        for headers in ({}, {'HTTP_SEC_FETCH_DEST': 'document'}, {'HTTP_ACCEPT': 'text/html'}):
            with self.subTest(headers=headers):
                response = self.client.get(reverse('patients_info'), **headers)
                self.assertEqual(response.status_code, 200)
                self.assertNotContains(response, 'data-workspace-shell')
                self.assertNotContains(response, 'id="ws-sidebar"')
                self.assertNotContains(response, 'data-ws-toggle')
                self.assertContains(response, 'ws-topbar ws-app-bar')
                self.assertContains(response, 'class="ws-app-brand"')
                self.assertContains(response, 'class="ws-app-link"')
                self.assertContains(response, 'class="pp-list-head"')
        # Other workspace pages keep their sidebar and its link to the profile.
        registration = self.client.get(reverse('patients_registration'))
        self.assertContains(registration, 'id="ws-sidebar"')
        self.assertNotContains(registration, 'ws-app-bar')
        self.assertContains(registration, f'href="{reverse("patients_info")}"')

    @override_settings(X_FRAME_OPTIONS='DENY')
    def test_content_requests_omit_the_outer_sidebar_and_allow_only_same_origin_frames(self):
        for endpoint in ('dashboard', 'admissions', 'patients_registration', 'patients_info'):
            response = self.client.get(reverse(endpoint), {'_workspace': 'content'})
            self.assertEqual(response.status_code, 200)
            self.assertNotContains(response, 'id="ws-sidebar"')
            self.assertNotContains(response, 'data-ws-search')
            self.assertContains(response, 'data-workspace-navigation')
            self.assertEqual(response.headers['X-Frame-Options'], 'SAMEORIGIN')
            self.assertTrue(response.headers['Content-Security-Policy'].startswith("frame-ancestors 'self'; "))
            self.assertIn("object-src 'none'", response.headers['Content-Security-Policy'])
        response = self.client.get(reverse('admissions'), HTTP_SEC_FETCH_DEST='iframe')
        self.assertNotContains(response, 'id="ws-sidebar"')
        self.assertEqual(response.headers['X-Frame-Options'], 'SAMEORIGIN')
        self.assertEqual(self.client.get(reverse('admissions')).headers['X-Frame-Options'], 'DENY')

    def test_anonymous_content_request_still_requires_sign_in(self):
        from django.test import Client
        response = Client().get(reverse('admissions'), {'_workspace': 'content'})
        self.assertEqual(response.status_code, 302)
        self.assertNotIn('Content-Security-Policy', response.headers)
