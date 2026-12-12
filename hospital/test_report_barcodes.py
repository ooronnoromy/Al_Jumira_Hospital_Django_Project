import base64
import re
import xml.etree.ElementTree as ET

from barcode import Code128
from django.test import SimpleTestCase

from hospital.report_barcodes import (
    MAXIMUM_WIDTH_MM, MINIMUM_MODULE_MM, QUIET_ZONE_MODULES, laboratory_barcode,
)

SVG = '{http://www.w3.org/2000/svg}'


def drawn_modules(barcode):
    """Read the bars back out of the SVG as a string of 1 (bar) and 0 (space)."""
    root = ET.fromstring(base64.b64decode(barcode['src'].split(',', 1)[1]))
    total = int(root.attrib['viewBox'].split()[2])
    modules = ['0'] * total
    for start, width in re.findall(r'M(\d+) 0h(\d+)v1h-\d+z', root.find(f'{SVG}path').attrib['d']):
        modules[int(start):int(start) + int(width)] = '1' * int(width)
    return root, ''.join(modules)


class LaboratoryBarcodeTests(SimpleTestCase):
    def test_bars_encode_the_lab_number_between_clear_margins(self):
        barcode = laboratory_barcode('TB-261114-001')
        self.assertTrue(barcode['src'].startswith('data:image/svg+xml;base64,'))
        root, modules = drawn_modules(barcode)
        quiet = '0' * QUIET_ZONE_MODULES
        self.assertEqual(modules, quiet + Code128('TB-261114-001').build()[0] + quiet)
        self.assertEqual(len(modules), barcode['modules'])
        self.assertEqual(root.attrib['preserveAspectRatio'], 'none')
        self.assertEqual(list(root.iter(f'{SVG}text')), [])

    def test_lab_numbers_produce_distinct_barcodes(self):
        self.assertNotEqual(laboratory_barcode('TB-261114-001')['src'],
                            laboratory_barcode('TB-261114-002')['src'])

    def test_sticker_barcode_fits_without_shrinking_below_scannable_modules(self):
        barcode = laboratory_barcode('TB-261114-001', maximum_width_mm=50)
        self.assertLessEqual(barcode['width_mm'], 50)
        self.assertGreaterEqual(barcode['module_mm'], MINIMUM_MODULE_MM)
        _, modules = drawn_modules(barcode)
        quiet = '0' * QUIET_ZONE_MODULES
        self.assertEqual(modules, quiet + Code128('TB-261114-001').build()[0] + quiet)

    def test_usual_lab_number_prints_at_the_preferred_bar_width(self):
        barcode = laboratory_barcode('TB-261114-001')
        self.assertEqual(barcode['module_mm'], 0.3)
        self.assertAlmostEqual(barcode['width_mm'], 0.3 * barcode['modules'], places=2)

    def test_long_lab_number_narrows_to_fit_and_stays_scannable(self):
        barcode = laboratory_barcode('TB-261114-000123-LONGER')
        self.assertLessEqual(barcode['width_mm'], MAXIMUM_WIDTH_MM)
        self.assertGreaterEqual(barcode['module_mm'], MINIMUM_MODULE_MM)
        self.assertLess(barcode['module_mm'], 0.3)

    def test_missing_unsupported_or_oversized_numbers_keep_the_report_available(self):
        self.assertIsNone(laboratory_barcode(None))
        self.assertIsNone(laboratory_barcode(''))
        self.assertIsNone(laboratory_barcode('   '))
        self.assertIsNone(laboratory_barcode('বাংলা'))
        self.assertIsNone(laboratory_barcode('TB-' + 'X' * 60))
