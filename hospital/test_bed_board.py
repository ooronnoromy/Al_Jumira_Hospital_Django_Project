from django.test import TestCase, override_settings
from django.urls import reverse

from .bed_board import bed_states, occupancy_summary
from .legacy_views import BED_NUMBER_OPTIONS
from .models import Admin, Admission, Bed, BedEvent, Patient, User, UserPermission, Ward


@override_settings(ROOT_URLCONF='pulse_hms.hospital_test_urls')
class BedBoardTests(TestCase):
    def setUp(self):
        self.admin = Admin.objects.create(username='ward-admin', password='unused')
        self.sign_in(self.admin.pk, 'admin')
        self.patient = Patient.objects.create(name='Bed Patient', age=30, phone='01700000000', created_at='2026-11-01 10:00:00')

    def sign_in(self, user_id, role):
        session = self.client.session
        session['user_id'], session['role'] = user_id, role
        session.save()

    def admit(self, bed, status='Admitted', discharged_at=None):
        return Admission.objects.create(patient=self.patient, admission_date='2026-11-20', ward='Room', bed_number='',
                                        room_number=bed, reason='Fever', status=status, discharged_at=discharged_at,
                                        created_at='2026-11-20 10:00:00')

    def act(self, bed, action, **extra):
        return self.client.post(reverse('bed_board_action'), {'bed': bed, 'action': action, **extra})

    def status(self, label):
        return bed_states()[label]['status']

    def test_existing_fixed_beds_become_the_board_and_occupancy_comes_from_admissions(self):
        self.assertEqual(list(bed_states()), list(BED_NUMBER_OPTIONS))
        self.assertEqual(set(Ward.objects.values_list('name', flat=True)), {'Floor 1', 'Floor 2'})
        self.admit('102')
        self.assertEqual(self.status('102'), 'occupied')
        summary = occupancy_summary()
        self.assertEqual((summary['counts']['occupied'], summary['counts']['free']), (1, len(BED_NUMBER_OPTIONS) - 1))
        page = self.client.get(reverse('bed_board'))
        self.assertContains(page, 'Bed Board')
        self.assertContains(page, 'Bed Patient')
        self.assertContains(page, 'bb-tile bb-occupied')

    def test_discharge_needs_cleaning_then_ready(self):
        bed_states()  # Creates the default beds on first use.
        bed = Bed.objects.get(label='103')
        Bed.objects.filter(pk=bed.pk).update(ready_since='2026-01-01 08:00:00')
        self.admit('103', status='Discharged', discharged_at='2026-01-01 07:59:59')
        self.assertEqual(self.status('103'), 'free')  # Discharged before the bed was last made ready.
        self.admit('103', status='Discharged', discharged_at='2026-01-02 10:00:00')
        self.assertEqual(self.status('103'), 'cleaning')
        self.assertContains(self.client.get(reverse('admissions')), '103 (Cleaning)')
        self.act('103', 'ready')
        bed.refresh_from_db()
        self.assertEqual(self.status('103'), 'free')
        self.assertEqual(BedEvent.objects.filter(bed=bed, action='ready').count(), 1)

    def test_admission_form_lists_board_beds_and_blocks_unavailable_ones(self):
        bed_states()
        self.act('104', 'maintenance', note='Broken rail')
        self.assertEqual(self.status('104'), 'maintenance')
        page = self.client.get(reverse('admissions'), {'bed': '106'})
        self.assertRegex(page.content.decode(), r'value="104"[^>]*\s+disabled')
        self.assertRegex(page.content.decode(), r'value="106"[^>]*\s+selected')
        data = {'patient_id': self.patient.pk, 'admission_fee': '500', 'guardian_name': 'G', 'guardian_relation': 'Father', 'reason': 'Fever'}
        response = self.client.post(reverse('admissions'), {**data, 'room_number': '104'})
        self.assertIn('maintenance', response['Location'])
        self.assertFalse(Admission.objects.exists())
        self.act('106', 'reserve', reserved_for='Planned surgery')
        self.assertEqual(self.status('106'), 'reserved')
        response = self.client.post(reverse('admissions'), {**data, 'room_number': '106'})
        self.assertEqual(Admission.objects.get().room_number, '106')
        bed = Bed.objects.get(label='106')
        self.assertEqual((bed.status, bed.reserved_for), ('ready', ''))
        self.assertEqual(self.status('106'), 'occupied')
        response = self.client.post(reverse('admissions'), {**data, 'room_number': '106'})
        self.assertIn('already+assigned', response['Location'])
        self.assertEqual(Admission.objects.count(), 1)

    def test_move_patient_to_another_bed(self):
        admission = self.admit('201-A')
        self.admit('201-B')
        response = self.act('201-A', 'move', target='201-B')
        self.assertIn('not+free', response['Location'])
        response = self.act('201-A', 'move', target='202-B')
        self.assertIn('moved+from+bed+201-A+to+bed+202-B', response['Location'])
        admission.refresh_from_db()
        self.assertEqual(admission.room_number, '202-B')
        self.assertEqual(self.status('202-B'), 'occupied')
        self.assertEqual(self.status('201-A'), 'cleaning')
        response = self.act('202-B', 'move', target='202-B')
        self.assertIn('different', response['Location'])
        response = self.act('202-B', 'ready')
        self.assertIn('has+a+patient', response['Location'])

    def test_setup_is_admin_only_and_protects_used_beds(self):
        page = self.client.get(reverse('bed_setup'))
        self.assertContains(page, 'Wards &amp; Beds')
        self.client.post(reverse('bed_setup'), {'action': 'add_ward', 'name': 'ICU', 'kind': 'icu', 'daily_charge': '3000', 'sort_order': '5'})
        icu = Ward.objects.get(name='ICU')
        self.client.post(reverse('bed_setup'), {'action': 'add_beds', 'ward_id': icu.pk, 'labels': 'ICU-1, ICU-2, 102, <bad>'})
        self.assertFalse(Bed.objects.filter(ward=icu).exists())  # One invalid name rejects the whole list.
        self.client.post(reverse('bed_setup'), {'action': 'add_beds', 'ward_id': icu.pk, 'labels': 'ICU-1, ICU-2, 102'})
        self.assertEqual(sorted(Bed.objects.filter(ward=icu).values_list('label', flat=True)), ['ICU-1', 'ICU-2'])
        self.admit('ICU-1')
        bed = Bed.objects.get(label='ICU-1')
        response = self.client.post(reverse('bed_setup'), {'action': 'toggle_bed', 'bed_id': bed.pk})
        self.assertIn('has+a+patient', response['Location'])
        response = self.client.post(reverse('bed_setup'), {'action': 'edit_bed', 'bed_id': bed.pk, 'label': 'ICU-9', 'ward_id': icu.pk, 'sort_order': 1})
        self.assertIn('name+stays', response['Location'])
        self.assertTrue(Bed.objects.filter(label='ICU-1').exists())
        response = self.client.post(reverse('bed_setup'), {'action': 'toggle_ward', 'ward_id': icu.pk})
        self.assertIn('admitted+patients', response['Location'])
        staff = User.objects.create(username='nurse', password='unused')
        UserPermission.objects.create(user=staff, page_key='bed_board')
        self.sign_in(staff.pk, 'user')
        self.assertEqual(self.client.get(reverse('bed_board')).status_code, 200)
        self.assertEqual(self.client.get(reverse('bed_setup')).status_code, 403)

    def test_staff_permissions(self):
        staff = User.objects.create(username='desk', password='unused')
        UserPermission.objects.create(user=staff, page_key='dashboard')
        self.sign_in(staff.pk, 'user')
        self.assertNotEqual(self.client.get(reverse('bed_board')).status_code, 200)
        self.assertEqual(self.client.post(reverse('bed_board_action'), {'bed': '102', 'action': 'cleaning'}).status_code, 302)
        self.assertNotEqual(Bed.objects.filter(label='102', status='cleaning').count(), 1)
        UserPermission.objects.create(user=staff, page_key='admissions')
        self.assertEqual(self.client.get(reverse('bed_board')).status_code, 200)
