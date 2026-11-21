import json
import re
from tempfile import TemporaryDirectory
from pathlib import Path
from unittest.mock import patch

from django.test import TestCase, override_settings
from django.urls import reverse

from hospital.models import Admin, Doctor, Patient, PatientQueueState, PatientVisitReturn


@override_settings(ROOT_URLCONF='pulse_hms.hospital_test_urls')
class PatientsSerialTests(TestCase):
    def setUp(self):
        admin = Admin.objects.create(username='serial-display-test', password='unused')
        session = self.client.session
        session['user_id'], session['role'] = admin.pk, 'admin'
        session.save()
        self.media_dir = TemporaryDirectory()
        self.addCleanup(self.media_dir.cleanup)
        media_patch = patch('hospital.legacy_views.ADVERTISEMENT_DIR', self.media_dir.name)
        media_patch.start()
        self.addCleanup(media_patch.stop)
        date_patch = patch('hospital.legacy_views.current_calendar_date_text', return_value='2026-11-03')
        date_patch.start()
        self.addCleanup(date_patch.stop)
        self.doctor = Doctor.objects.create(name='Dr. Jannatul Fardous', experience=10,
            department='Maternity', specialization='GYNI', designation='MBBS', room_number='203-A')
        self.patients = [Patient.objects.create(name=f'Patient {serial}', age=30, gender='Female',
            phone='01700000000', daily_patient_id=serial, doctor_name=self.doctor.name,
            created_at='2026-11-03 10:00:00') for serial in (1, 3, 5, 8, 10)]
        PatientQueueState.objects.create(doctor=self.doctor, queue_date='2026-11-03',
            current_patient=self.patients[0], current_ticket_no=1, updated_at='2026-11-03 10:05:00')

    def test_first_response_contains_rendered_queue_without_javascript_or_reload(self):
        for suffix in ('', '?_workspace=content'):
            response = self.client.get(reverse('patients_serial') + suffix)
            self.assertEqual(response.status_code, 200)
            self.assertContains(response, 'id="currentTicket" aria-live="polite" aria-atomic="true">001</strong>')
            self.assertContains(response, 'id="nextTicket">003</strong>')
            self.assertContains(response, 'Dr. Jannatul Fardous')
            self.assertContains(response, 'Please proceed to Room <b>203-A</b>')
            self.assertContains(response, 'UPCOMING SERIALS')
            self.assertContains(response, 'Comprehensive')
            self.assertContains(response, 'care/images/hero-mother-newborn.png')
            self.assertNotContains(response, 'workspace-theme.css')

    def test_upcoming_tickets_use_real_serials_and_exclude_returned_visits(self):
        PatientVisitReturn.objects.create(return_no='SERIAL-RETURN', patient=self.patients[1],
            patient_name='Returned visit', return_date='2026-11-03', created_at='2026-11-03 10:06:00')
        response = self.client.get(reverse('patients_serial_status'), {'doctor_id': self.doctor.pk})
        self.assertEqual(response.status_code, 200)
        queue = response.json()['queues'][0]
        self.assertEqual(queue['upcoming_tickets'], [5, 8, 10])
        self.assertEqual(queue['next_ticket'], 5)
        self.assertEqual(queue['waiting_count'], 3)
        self.assertEqual(queue['total_today'], 4)

    def test_selected_doctor_and_empty_queue(self):
        other = Doctor.objects.create(name='Dr Other', experience=2, room_number='101')
        response = self.client.get(reverse('patients_serial'), {'doctor_id': other.pk})
        data = json.loads(re.search(r'<script id="initialQueueData"[^>]*>(.*?)</script>', response.content.decode(), re.S).group(1))
        self.assertEqual([q['doctor_id'] for q in data['queues']], [other.pk])
        self.assertContains(response, 'Queue has not started')
        self.assertEqual(data['queues'][0]['upcoming_tickets'], [])

    def test_no_active_doctors_still_renders(self):
        Doctor.objects.update(is_active=0)
        response = self.client.get(reverse('patients_serial'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'No doctor queue is configured')
        self.assertContains(response, 'No doctors available')

    def test_uploaded_images_and_videos_appear_in_advertisement_panel(self):
        for name in ('image.png', 'video.mp4'):
            Path(self.media_dir.name, name).touch()
        response = self.client.get(reverse('patients_serial'))
        self.assertContains(response, 'advertisements/image.png')
        self.assertContains(response, 'advertisements/video.mp4')
        self.assertRegex(response.content.decode(), r'<video[^>]*\smuted\s+playsinline')
        self.assertNotContains(response, 'maternity-photo')

    def test_display_requires_authentication(self):
        self.client.session.flush()
        self.assertEqual(self.client.get(reverse('patients_serial')).status_code, 302)
        self.assertEqual(self.client.get(reverse('patients_serial_status')).status_code, 401)
