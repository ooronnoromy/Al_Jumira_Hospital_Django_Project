"""Development static files carrying a source revision are cached between page switches."""
from django.test import SimpleTestCase, override_settings

from pulse_hms.static_cache import LONG_CACHE


@override_settings(DEBUG=True)
class DevelopmentStaticCacheTests(SimpleTestCase):
    def test_revisioned_and_vendor_files_are_cached(self):
        for url in ('/static/workspace.js?v=1&rev=123', '/static/vendor/fontawesome/webfonts/fa-solid-900.woff2'):
            with self.subTest(url=url):
                response = self.client.get(url)
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response['Cache-Control'], LONG_CACHE)

    def test_unrevisioned_files_still_revalidate(self):
        response = self.client.get('/static/workspace.js?v=1')
        self.assertEqual(response.status_code, 200)
        self.assertNotEqual(response['Cache-Control'], LONG_CACHE)
