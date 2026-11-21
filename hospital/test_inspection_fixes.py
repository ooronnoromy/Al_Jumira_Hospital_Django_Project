"""Regression tests for defects found in the 2026-11-21 project inspection."""
from unittest.mock import patch

from django.test import TestCase, override_settings

from hospital.legacy_views import amount_to_words, next_daily_return_no
from hospital.models import Patient, TestBill, TestBillReturn


class AmountToWordsTests(TestCase):
    def test_negative_amounts_do_not_crash_or_pick_wrong_words(self):
        # ones[-1] previously returned 'Nineteen'; ones[-50] raised IndexError.
        self.assertEqual(amount_to_words(-1), 'MINUS ONE')
        self.assertEqual(amount_to_words(-50), 'MINUS FIFTY')

    def test_large_and_invalid_amounts(self):
        self.assertEqual(amount_to_words(12_000_000_000), 'ONE THOUSAND TWO HUNDRED CRORE')
        self.assertEqual(amount_to_words(12345678),
                         'ONE CRORE TWENTY THREE LAKH FORTY FIVE THOUSAND SIX HUNDRED SEVENTY EIGHT')
        for value in ('inf', 'nan', None, 'abc'):
            self.assertEqual(amount_to_words(value), 'ZERO')


@override_settings(ROOT_URLCONF='pulse_hms.hospital_test_urls')
@patch('hospital.legacy_views.current_invoice_date_code', return_value='261121')
class ReturnNumberTests(TestCase):
    def test_next_number_follows_highest_existing_suffix(self, _code):
        patient = Patient.objects.create(name='Return Patient', age=30, gender='Female',
                                         phone='01000000000', created_at='2026-11-21 09:00:00')
        for number in ('TR-261121-001', 'TR-261121-005', 'TR-261120-009'):
            bill = TestBill.objects.create(patient=patient, invoice_no='INV-' + number)
            TestBillReturn.objects.create(test_bill=bill, return_no=number, invoice_no=bill.invoice_no,
                                          patient_id=patient.pk, patient_name=patient.name,
                                          return_date='2026-11-21', created_at='2026-11-21 10:00:00')
        # Numbering follows today's highest suffix (not a row count), so gaps or other days never cause reuse.
        self.assertEqual(next_daily_return_no('test_bill_returns', 'TR'), 'TR-261121-006')
        self.assertEqual(next_daily_return_no('patient_visit_returns', 'VR'), 'VR-261121-001')
