from html.parser import HTMLParser
import json

from django.test import TestCase, override_settings
from django.urls import reverse

from hospital.models import Admin, Service, MedicineTransaction, MedicineSale, MedicineSaleItem


@override_settings(ROOT_URLCONF='pulse_hms.hospital_test_urls')
class ReportInputIntegrityTests(TestCase):
    def setUp(self):
        admin = Admin.objects.create(username='report-audit', password='unused')
        session = self.client.session
        session['user_id'], session['role'] = admin.pk, 'admin'
        session.save()

    def test_report_date_boundaries_do_not_overflow(self):
        for endpoint in ('all_transation', 'daily_expenses', 'collection_history'):
            for value in ('0001-01-01', '9999-12-31'):
                with self.subTest(endpoint=endpoint, value=value):
                    response = self.client.get(reverse(endpoint), {'from_date': value, 'to_date': value})
                    self.assertEqual(response.status_code, 200)

    def test_hr_csv_starts_with_utf8_bom_and_header(self):
        response = self.client.get(reverse('hr_reports'), {'export': 'csv'})
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.content.startswith(b'\xef\xbb\xbfDate,Department,Doctor,'))

    def test_service_catalog_rejects_nonfinite_prices(self):
        for price in ('nan', 'inf', '-inf'):
            with self.subTest(price=price):
                response = self.client.post(reverse('add_service'), {'name': 'Invalid Service',
                    'type': 'doctor', 'price': price})
                self.assertEqual(response.status_code, 200)
        self.assertFalse(Service.objects.exists())

    def test_service_name_is_encoded_as_javascript_data_in_confirmation(self):
        name = "O'Brien');alert(1);//"
        Service.objects.create(name=name, type='doctor', price=100)
        response = self.client.get(reverse('services'))

        class Forms(HTMLParser):
            confirmations = []

            def handle_starttag(self, tag, attrs):
                values = dict(attrs)
                if tag == 'form' and values.get('class') == 'delete-service-form':
                    self.confirmations.append(values['onsubmit'])

        parser = Forms()
        parser.feed(response.content.decode())
        handler, = parser.confirmations
        argument = handler.removeprefix('return confirm(').removesuffix(');')
        self.assertEqual(json.loads(argument), f'Delete {name}? This action cannot be undone.')

    def test_stock_rejects_nonfinite_price_and_out_of_range_quantity(self):
        for quantity, price in ((1, 'nan'), (1, 'inf'), (2147483648, '20')):
            with self.subTest(quantity=quantity, price=price):
                response = self.client.post(reverse('medicine_stock_dashboard'), {
                    'medicine_name': 'Invalid Stock', 'batch_no': 'A', 'unit_type': 'strip',
                    'transaction_type': 'in', 'quantity': quantity, 'price': price})
                self.assertEqual(response.status_code, 200)
        self.assertFalse(MedicineTransaction.objects.exists())

    @override_settings(ROOT_URLCONF='pulse_hms.urls')
    def test_monthly_pharmacy_delete_forms_use_combined_hospital_routes(self):
        sale = MedicineSale.objects.create(invoice_no='AUDIT-MONTH', customer_name='Patient',
            subtotal=40, grand_total=40, received_amount=40, sale_date='2026-11-02',
            created_at='2026-11-02 10:00:00')
        MedicineSaleItem.objects.create(sale=sale, medicine_name='Medicine', batch_no='A',
            unit_type='strip', quantity=2, unit_price=20, line_total=40)
        response = self.client.get('/hospital/medicine_monthly_report', {'month': '2026-11'})
        for endpoint in ('delete_medicine_monthly_product_sales', 'delete_medicine_monthly_day_sales'):
            target = reverse(endpoint)
            self.assertTrue(target.startswith('/hospital/'))
            self.assertContains(response, f'action="{target}"')
