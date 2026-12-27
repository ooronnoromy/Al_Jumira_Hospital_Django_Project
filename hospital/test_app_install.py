from django.contrib.staticfiles import finders
from django.test import TestCase, override_settings
from django.urls import reverse
from PIL import Image


@override_settings(ROOT_URLCONF='pulse_hms.urls')
class AppInstallTests(TestCase):
    # Requests run inside ATOMIC_REQUESTS transactions, so a database is required.
    def test_public_manifest_opens_the_hospital_workspace(self):
        response = self.client.get(reverse('app_manifest'))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response['Content-Type'], 'application/manifest+json')
        manifest = response.json()
        self.assertEqual(manifest['start_url'], reverse('dashboard'))
        self.assertEqual(manifest['scope'], '/')  # includes /login, so no browser bar appears there
        self.assertEqual(manifest['id'], '/hospital/')
        self.assertEqual(manifest['display'], 'standalone')
        self.assertFalse(manifest['prefer_related_applications'])
        for size, icon in zip((192, 512), manifest['icons']):
            self.assertEqual(icon['sizes'], f'{size}x{size}')
            self.assertIn(f'hospital-logo-{size}.png', icon['src'])
            self.assertEqual(icon['purpose'], 'any')
            with Image.open(finders.find(f'pwa/hospital-logo-{size}.png')) as image:
                self.assertEqual(image.size, (size, size))
                self.assertEqual(image.mode, 'RGBA')
                self.assertEqual(image.getpixel((0, 0))[3], 0)

    def test_worker_is_public_and_never_stores_hospital_responses(self):
        response = self.client.get(reverse('app_worker'))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response['Content-Type'], 'text/javascript')
        self.assertEqual(response['Cache-Control'], 'no-cache')
        self.assertEqual(response['X-Content-Type-Options'], 'nosniff')
        body = b''.join(response.streaming_content).decode()
        self.assertIn('fetch(event.request)', body)
        self.assertIn('Connection needed', body)
        # Page loads must reach the server as real navigations (Sec-Fetch-Dest: document),
        # or a reload gets the bare page instead of the workspace frame shell.
        self.assertIn('navigationPreload.enable()', body)
        self.assertIn('event.preloadResponse', body)
        self.assertNotIn('caches.', body)
        self.assertNotIn('indexedDB', body)

    def test_public_website_has_its_own_app(self):
        response = self.client.get(reverse('public_manifest'))
        self.assertEqual(response['Content-Type'], 'application/manifest+json')
        manifest = response.json()
        self.assertEqual((manifest['id'], manifest['start_url'], manifest['scope']), ('/', '/', '/'))
        self.assertEqual(manifest['display'], 'standalone')
        self.assertEqual({icon['purpose'] for icon in manifest['icons']}, {'any', 'maskable'})
        for size in (180, 192, 512):
            with Image.open(finders.find(f'care/images/app-icon-{size}.png')) as image:
                self.assertEqual((image.size, image.mode), ((size, size), 'RGB'))  # iPhone paints transparency black
        page = self.client.get('/login').content.decode()
        self.assertIn(f'<link rel="manifest" href="{reverse("public_manifest")}">', page)
        self.assertIn(f'name="theme-color" content="{manifest["theme_color"]}"', page)
        self.assertNotIn(reverse('app_manifest'), page)

    def test_install_metadata_does_not_accept_posts(self):
        for endpoint in ('app_manifest', 'app_worker', 'public_manifest'):
            self.assertEqual(self.client.post(reverse(endpoint)).status_code, 405)
