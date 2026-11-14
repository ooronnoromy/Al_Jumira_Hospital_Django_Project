import base64
import xml.etree.ElementTree as ET

from django.test import SimpleTestCase

from hospital.report_barcodes import laboratory_barcode_data


class LaboratoryBarcodeTests(SimpleTestCase):
    def test_lab_numbers_produce_distinct_vector_barcodes_with_clear_margins(self):
        first = laboratory_barcode_data('TB-261114-001')
        second = laboratory_barcode_data('TB-261114-002')
        self.assertNotEqual(first, second)
        self.assertTrue(first.startswith('data:image/svg+xml;base64,'))
        root = ET.fromstring(base64.b64decode(first.split(',', 1)[1]))
        bars = [rect for rect in root.iter('{http://www.w3.org/2000/svg}rect')
                if 'black' in rect.attrib.get('style', '')]
        self.assertGreater(len(bars), 20)
        self.assertEqual(bars[0].attrib['x'], '2.500mm')
        self.assertTrue(all(rect.attrib['height'] == '10.000mm' for rect in bars))
        self.assertEqual(list(root.iter('{http://www.w3.org/2000/svg}text')), [])

    def test_missing_or_unsupported_legacy_numbers_keep_the_report_available(self):
        self.assertEqual(laboratory_barcode_data(None), '')
        self.assertEqual(laboratory_barcode_data(''), '')
        self.assertEqual(laboratory_barcode_data('বাংলা'), '')
