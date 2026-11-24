import re
from html import unescape

from django.test import TestCase, override_settings
from django.urls import reverse

from .models import Admin, DueSettlement, Patient, TestBill


@override_settings(ROOT_URLCONF='pulse_hms.hospital_test_urls')
class PathologyDueReceiptTests(TestCase):
    def setUp(self):
        admin = Admin.objects.create(username='due-receipt-admin', password='unused')
        session = self.client.session
        session['user_id'], session['role'] = admin.pk, 'admin'
        session.save()
        patient = Patient.objects.create(name='Receipt Patient', age=23, gender='Female',
            phone='01712345678', address='Dhaka', created_at='2026-11-07 09:00:00')
        self.bill = TestBill.objects.create(patient=patient, invoice_no='DUE-RECEIPT',
            subtotal=5100, discount_amount=100, total_amount=5000,
            received_amount=500, due_amount=4500, payment_method='Cash',
            created_at='2026-11-07 10:00:00')

    def collect(self, amount, discount=0, method='Cash'):
        return self.client.post(reverse('collect_test_due', args=[self.bill.pk]), {
            'collection_amount': str(amount), 'due_discount': str(discount),
            'payment_method': method,
        })

    def summary(self, response):
        html = response.content.decode()
        section = html.split('class="amount-summary settlement-summary">', 1)[1].split('</div>', 1)[0]
        return [re.sub(r'\s+', ' ', unescape(re.sub('<[^>]+>', '', row))).strip()
                for row in re.findall(r'<p(?:\s[^>]*)?>(.*?)</p>', section, re.S)]

    def test_confirm_and_print_matches_reference_totals(self):
        saved = self.collect(4500)
        self.assertEqual(saved.status_code, 302)
        event = DueSettlement.objects.get(source='pathology', source_id=self.bill.pk)
        self.assertIn(f'settlement_id={event.pk}', saved.url)
        receipt = self.client.get(saved.url)
        self.assertEqual(self.summary(receipt), [
            'Total Amount: 5,100.00', 'Discount: 100.00', 'Net Bill Amount: 5,000.00',
            'Previous Paid: 500.00', 'Previous Due: 4,500.00', 'Due Collected: 4,500.00',
            'Total Paid: 5,000.00', 'Remaining Due: 0.00',
        ])
        self.assertContains(receipt, 'Pathology test bill (due collection)')
        self.assertContains(receipt, '<strong>PAID</strong>')
        self.assertContains(receipt, '<span>Thank You</span>')
        self.assertNotContains(receipt, '<strong>Due Discount</strong>')

    def test_partial_collection_receipt_survives_later_payments_and_discounts(self):
        first = self.collect(1000, 100, 'Bkash')
        original = self.client.get(first.url)
        self.assertContains(original, '<strong>DUE</strong>')
        self.assertContains(original, '<strong>Collected via Bkash</strong><span>:</span> 1000.00</p>')
        expected = [
            'Total Amount: 5,100.00', 'Discount: 200.00', 'Net Bill Amount: 4,900.00',
            'Previous Paid: 500.00', 'Previous Due: 4,500.00', 'Due Discount: 100.00',
            'Due Collected: 1,000.00',
            'Total Paid: 1,500.00', 'Remaining Due: 3,400.00',
        ]
        self.assertEqual(self.summary(original), expected)
        second = self.collect(3300, 100)
        self.assertEqual(second.status_code, 302)
        reprint = self.client.get(first.url)
        self.assertEqual(self.summary(reprint), expected)
        self.assertContains(reprint, '<strong>DUE</strong>')
        self.assertContains(reprint, '<strong>Collected via Bkash</strong><span>:</span> 1000.00</p>')
        self.assertEqual(self.summary(self.client.get(second.url))[-5:], [
            'Previous Due: 3,400.00', 'Due Discount: 100.00', 'Due Collected: 3,300.00',
            'Total Paid: 4,800.00', 'Remaining Due: 0.00',
        ])

    def test_discount_only_settlement_prints_due_discount(self):
        saved = self.collect(0, 4500)
        receipt = self.client.get(saved.url)
        self.assertEqual(receipt.status_code, 200)
        self.assertEqual(self.summary(receipt)[-4:], [
            'Due Discount: 4,500.00', 'Due Collected: 0.00',
            'Total Paid: 500.00', 'Remaining Due: 0.00',
        ])
        self.assertContains(receipt, '<strong>PAID</strong>')

    def test_standard_bill_keeps_standard_summary_and_narration(self):
        self.collect(1000)
        receipt = self.client.get(reverse('test_bill_print', args=[self.bill.pk]))
        self.assertContains(receipt, 'Pathology test bill.')
        self.assertContains(receipt, '<strong>Paid Amount</strong>')
        self.assertNotContains(receipt, 'Previous Paid')
        self.assertNotContains(receipt, '(due collection)')

    def test_legacy_due_link_uses_latest_and_wrong_bill_event_is_rejected(self):
        saved = self.collect(1000)
        legacy = self.client.get(reverse('test_bill_print', args=[self.bill.pk]), {'return_to': 'due'})
        self.assertEqual(self.summary(legacy), self.summary(self.client.get(saved.url)))
        other = DueSettlement.objects.create(source='discharge', source_id=self.bill.pk,
            previous_due=1, collection_amount=1, discount_amount=0, remaining_due=0,
            payment_method='Cash', collected_by='admin', created_at='2026-11-07 11:00:00')
        invalid = self.client.get(reverse('test_bill_print', args=[self.bill.pk]),
            {'return_to': 'due', 'settlement_id': other.pk})
        self.assertEqual(invalid.status_code, 302)
        self.assertIn('receipt+not+found', invalid.url)
