from unittest.mock import patch

from django.db import IntegrityError
from django.test import TestCase, override_settings
from django.urls import reverse

from hospital.compat import db, get_current_request
from hospital.models import Admin, Patient, Service, TestBill, TestBillItem, TestOrder


@override_settings(ROOT_URLCONF='pulse_hms.hospital_test_urls')
class RequestIntegrityTests(TestCase):
    def setUp(self):
        admin = Admin.objects.create(username='integrity-admin', password='unused')
        session = self.client.session
        session['user_id'], session['role'] = admin.pk, 'admin'
        session.save()
        self.patient = Patient.objects.create(name='Patient', age=30, gender='Female',
            phone='01700000000', created_at='2026-11-02 10:00:00')
        self.service = Service.objects.create(name='CBC', type='test', price=100)

    def bill(self, **values):
        return self.client.post(reverse('test_billing'),
            {'patient_id': self.patient.pk, 'test_ids': [self.service.pk], 'referred_by': 'Self', **values})

    def test_get_and_head_cannot_delete_patient_or_service(self):
        for endpoint, pk in (('delete_patient', self.patient.pk), ('delete_service', self.service.pk)):
            for method in ('get', 'head'):
                with self.subTest(endpoint=endpoint, method=method):
                    response = getattr(self.client, method)(reverse(endpoint, args=[pk]))
                    self.assertEqual(response.status_code, 405)
                    self.assertEqual(response['Allow'], 'POST')
        self.assertTrue(Patient.objects.filter(pk=self.patient.pk).exists())
        self.service.refresh_from_db()
        self.assertTrue(self.service.is_active)

    def test_completed_requests_are_not_retained_in_worker_thread(self):
        self.assertEqual(self.client.get(reverse('dashboard')).status_code, 200)
        with self.assertRaises(RuntimeError):
            get_current_request()

    def test_test_bill_write_failure_rolls_back_header_items_and_orders(self):
        original = db.execute

        def fail_order(sql, params=()):
            if 'INSERT INTO test_orders' in sql:
                raise IntegrityError('simulated order failure')
            return original(sql, params)

        with patch.object(db, 'execute', side_effect=fail_order):
            self.assertEqual(self.bill().status_code, 302)
        self.assertFalse(TestBill.objects.exists())
        self.assertFalse(TestBillItem.objects.exists())
        self.assertFalse(TestOrder.objects.exists())

    def test_pathology_bill_rejects_nonfinite_amounts(self):
        for field in ('received_amount', 'flat_discount_amount', 'percentage_discount_amount', 'custom_test_price[]'):
            for value in ('nan', 'inf', '-inf'):
                with self.subTest(field=field, value=value):
                    self.assertEqual(self.bill(**{field: value}).status_code, 302)
        self.assertFalse(TestBill.objects.exists())

    def test_pathology_invoice_sequence_survives_gaps(self):
        self.bill()
        first = TestBill.objects.get()
        self.bill()
        TestOrder.objects.all().delete()
        TestBillItem.objects.filter(test_bill=first).delete()
        first.delete()
        self.bill()
        self.assertEqual(TestBill.objects.count(), 2)
        self.assertTrue(TestBill.objects.latest('pk').invoice_no.endswith('-003'))
