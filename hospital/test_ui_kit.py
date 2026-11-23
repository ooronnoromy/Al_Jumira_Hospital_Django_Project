"""Design tokens and the administrator UI kit page."""
from django.test import TestCase

from hospital.models import Admin, User
from hospital.ui_kit import design_tokens


class DesignTokenTests(TestCase):
    def test_tokens_keep_the_existing_brand_colours(self):
        tokens = design_tokens()
        colours = dict(tokens['colors'])
        self.assertEqual(colours['--hms-red-500'], '#e30935')
        self.assertEqual(colours['--hms-navy-900'], '#07135a')
        self.assertIn('--hms-color-primary', dict(tokens['semantic']))
        self.assertTrue(tokens['spacing'])


class UiKitPageTests(TestCase):
    def sign_in(self, role, account):
        session = self.client.session
        session['user_id'], session['role'] = account.pk, role
        session.save()

    def test_administrator_sees_tokens_and_components(self):
        self.sign_in('admin', Admin.objects.create(username='boss', email='boss@example.com', password='unused'))
        response = self.client.get('/hospital/administration/ui-kit', HTTP_SEC_FETCH_DEST='iframe')
        self.assertEqual(response.status_code, 200)
        for text in ('--hms-red-500', 'hms-btn--primary', 'data-hms-sort', 'components.js', 'tokens.css'):
            self.assertContains(response, text)

    def test_staff_cannot_open_the_ui_kit(self):
        self.sign_in('user', User.objects.create(username='desk', email='desk@example.com', password='unused'))
        self.assertNotEqual(self.client.get('/hospital/administration/ui-kit').status_code, 200)
