import json

from django.test import TestCase, override_settings
from django.urls import reverse

from hospital.models import (Admin, Doctor, DoctorPrescription, DoctorPrescriptionDraft,
                             Patient, Service, TestBill)


@override_settings(ROOT_URLCONF='pulse_hms.hospital_test_urls')
class PrescriptionBillingTests(TestCase):
    def setUp(self):
        admin = Admin.objects.create(username='prescribed-test-billing', password='unused')
        session = self.client.session
        session['user_id'], session['role'] = admin.pk, 'admin'
        session.save()
        self.doctor = Doctor.objects.create(name='Investigation Doctor', experience=5)
        self.patient = Patient.objects.create(name='Investigation Patient', age=30,
            doctor_name=self.doctor.name, created_at='2026-11-13 09:00:00')
        self.visit = Patient.objects.create(name=self.patient.name, age=30, source_patient_id=self.patient.pk,
            daily_patient_id=1, created_at='2026-11-14 09:00:00')
        self.cbc = Service.objects.create(name='CBC', type='Test', price=600)
        self.urine = Service.objects.create(name='Urine R/E', type='test', price=250)

    def draft(self, names, patient=None, timestamp='2026-11-14 10:00:00'):
        return DoctorPrescriptionDraft.objects.create(patient=patient or self.patient, doctor=self.doctor,
            draft_json=json.dumps({'fields': {'investigations': names}}), updated_at=timestamp)

    def saved(self, names, timestamp='2026-11-14 11:00:00'):
        return DoctorPrescription.objects.create(patient=self.patient, doctor=self.doctor,
            prescription_no='RX-BILLING', prescription_date=timestamp[:10], created_at=timestamp,
            clinical_json=json.dumps({'investigations': names}))

    def lookup(self, patient=None):
        response = self.client.get(reverse('patient_prescribed_tests', args=[(patient or self.visit).pk]))
        self.assertEqual(response.status_code, 200)
        return response.json()

    def test_draft_tests_follow_the_same_uhid_across_reception_visits(self):
        self.draft('  cbc  \nUrine   R/E\nCBC\nExternal investigation')
        data = self.lookup()
        self.assertEqual([item['id'] for item in data['tests']], [self.cbc.pk, self.urine.pk])
        self.assertEqual(data['unmatched'], ['External investigation'])
        self.assertEqual(data['source']['patient_id'], self.patient.pk)
        self.assertEqual(data['source']['kind'], 'draft')
        self.assertEqual(data['billing_reference'], 'Dr. Jannatul Fardous')

    def test_save_and_print_still_supplies_tests_after_the_draft_is_deleted(self):
        self.draft('CBC\nUrine R/E')
        saved = self.client.post(reverse('save_doctor_prescription'), json.dumps({
            'patient_id': self.patient.pk, 'doctor_id': self.doctor.pk,
            'fields': {'investigations': 'CBC\nUrine R/E'}, 'medicines': [],
        }), content_type='application/json')
        self.assertEqual(saved.status_code, 200)
        self.assertFalse(DoctorPrescriptionDraft.objects.exists())
        data = self.lookup()
        self.assertEqual({item['id'] for item in data['tests']}, {self.cbc.pk, self.urine.pk})
        self.assertEqual(data['source']['kind'], 'saved')
        self.assertEqual(data['billing_reference'], 'Dr. Jannatul Fardous')

    def test_latest_consultation_wins_without_combining_historical_orders(self):
        draft = self.draft('CBC', timestamp='2026-11-13 10:00:00')
        self.saved('Urine R/E')
        self.assertEqual([item['id'] for item in self.lookup()['tests']], [self.urine.pk])
        draft.draft_json = json.dumps({'fields': {'investigations': ''}})
        draft.updated_at = '2026-11-14 12:00:00'
        draft.save()
        self.assertEqual(self.lookup()['tests'], [])
        self.assertEqual(self.lookup()['billing_reference'], '')
        self.assertEqual(self.lookup()['source']['kind'], 'draft')

    def test_orders_on_a_visit_can_be_found_when_selecting_the_master(self):
        self.draft('CBC', patient=self.visit)
        self.assertEqual(self.lookup(self.patient)['tests'][0]['id'], self.cbc.pk)

    def test_other_patients_and_inactive_or_ambiguous_services_are_not_selected(self):
        other = Patient.objects.create(name='Another patient', age=40)
        self.draft('CBC', patient=other)
        self.assertEqual(self.lookup()['tests'], [])
        self.assertEqual(self.lookup()['billing_reference'], '')
        Service.objects.create(name='Inactive test', type='test', price=900, is_active=0)
        Service.objects.create(name='Duplicate', type='test', price=100)
        Service.objects.create(name='Duplicate', type='test', price=200)
        self.draft('Inactive test\nDuplicate')
        data = self.lookup()
        self.assertEqual(data['tests'], [])
        self.assertEqual(data['unmatched'], ['Inactive test', 'Duplicate'])

    def test_auto_selected_tests_are_in_the_catalog_and_bill_at_catalog_prices(self):
        self.draft('CBC\nUrine R/E')
        selected = self.lookup()['tests']
        page = self.client.get(reverse('test_billing'), {'patient_id': self.visit.pk})
        self.assertContains(page, f'value="{self.cbc.pk}"')
        self.assertContains(page, 'id="prescribedTestsStatus"')
        response = self.client.post(reverse('test_billing'), {
            'patient_id': self.visit.pk, 'test_ids': [row['id'] for row in selected],
            'discount_source': 'flat', 'flat_discount_amount': '0',
            'received_amount': '0', 'payment_method': 'Cash',
            'referred_by': 'Dr. Jannatul Fardous',
        })
        self.assertEqual(response.status_code, 302)
        bill = TestBill.objects.get(patient=self.visit)
        self.assertEqual(bill.subtotal, 850)
        self.assertEqual(bill.referred_by, 'Dr. Jannatul Fardous')
        self.assertContains(self.client.get(response.url), 'Dr. Jannatul Fardous')

    def test_missing_patient_and_unauthenticated_requests_are_rejected(self):
        self.assertEqual(self.client.get(reverse('patient_prescribed_tests', args=[999999])).status_code, 404)
        self.client.logout()
        self.assertIn(self.client.get(reverse('patient_prescribed_tests', args=[self.patient.pk])).status_code, (302, 401))

    def test_doctor_discount_survives_draft_save_reopen_print_and_billing(self):
        payload = {'patient_id': self.patient.pk, 'doctor_id': self.doctor.pk,
                   'fields': {'investigations': 'CBC\nUrine R/E', 'testDiscountPercent': '20.5'},
                   'medicines': []}
        response = self.client.post(reverse('save_doctor_prescription_draft'),
                                    json.dumps(payload), content_type='application/json')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.lookup()['test_discount_percent'], 20.5)
        self.assertEqual(self.lookup()['prescribing_doctor'], self.doctor.name)
        saved = self.client.post(reverse('save_doctor_prescription'), json.dumps(payload),
                                 content_type='application/json')
        self.assertEqual(saved.status_code, 200)
        data = self.lookup()
        self.assertEqual(data['test_discount_percent'], 20.5)
        self.assertFalse(DoctorPrescriptionDraft.objects.exists())
        self.assertContains(self.client.get(saved.json()['view_url']), '20.5% on prescribed tests')
        history = self.client.get(reverse('prescription_patient_history', args=[self.visit.pk])).json()
        self.assertEqual(history['prescriptions'][0]['fields']['testDiscountPercent'], '20.50')
        billed = self.client.post(reverse('test_billing'), {
            'patient_id': self.visit.pk, 'test_ids': [item['id'] for item in data['tests']],
            'discount_source': 'percentage', 'percentage_discount_amount': data['test_discount_percent'],
            'received_amount': '0', 'payment_method': 'Cash', 'referred_by': self.doctor.name,
        })
        self.assertEqual(billed.status_code, 302)
        bill = TestBill.objects.get(patient=self.visit)
        self.assertAlmostEqual(bill.discount_amount, 174.25)
        self.assertAlmostEqual(bill.total_amount, 675.75)

    def test_invalid_discounts_are_rejected_before_draft_or_final_save(self):
        for amount in ('-1', '101', 'NaN', 'Infinity', '1.001', 'invalid'):
            for endpoint in ('save_doctor_prescription_draft', 'save_doctor_prescription'):
                with self.subTest(amount=amount, endpoint=endpoint):
                    response = self.client.post(reverse(endpoint), json.dumps({
                        'patient_id': self.patient.pk, 'doctor_id': self.doctor.pk,
                        'fields': {'investigations': 'CBC', 'testDiscountPercent': amount},
                    }), content_type='application/json')
                    self.assertEqual(response.status_code, 400)
        self.assertFalse(DoctorPrescription.objects.exists())
        self.assertFalse(DoctorPrescriptionDraft.objects.exists())

    def test_latest_consultation_clears_discount_and_other_patient_has_none(self):
        saved = self.saved('CBC')
        saved.clinical_json = json.dumps({'investigations': 'CBC', 'test_discount_percent': '100'})
        saved.save()
        self.assertEqual(self.lookup()['test_discount_percent'], 100)
        self.draft('CBC', timestamp='2026-11-14 12:00:00')
        self.assertEqual(self.lookup()['test_discount_percent'], 0)
        other = Patient.objects.create(name='No discount patient', age=25)
        self.assertEqual(self.lookup(other)['test_discount_percent'], 0)
