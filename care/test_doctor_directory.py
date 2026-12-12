from html.parser import HTMLParser
from urllib.parse import parse_qs, urlsplit

from django.test import TestCase

from .doctor_directory import search_doctors
from .models import Account, Doctor
from .tests import seed_defaults


class LinkParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.links = []

    def handle_starttag(self, tag, attrs):
        if tag == 'a':
            self.links.append(dict(attrs).get('href', ''))


class DoctorDirectoryTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        seed_defaults()
        cls.ayesha = cls.doctor('Dr Ayesha', 'Obstetrics', 1200, 'MBBS, FCPS')
        cls.bilal = cls.doctor('Dr Bilal', 'Paediatrics', 800, 'MBBS, DCH')
        cls.chandra = cls.doctor('Dr Chandra', 'Obstetrics', 1500, 'MBBS, MS')
        cls.doctor('Hidden doctor', 'Private specialty', 100, active=0)
        cls.doctor('Inactive account', 'Inactive specialty', 100, user_active=0)

    @classmethod
    def doctor(cls, name, specialty, fee, qualification='MBBS', active=1, user_active=1):
        user = Account.objects.create(name=name, email=f'directory-{Account.objects.count()}@example.test',
                                      password_hash='unused', role='doctor', active=user_active)
        return Doctor.objects.create(user=user, specialty=specialty, fee=fee, qualification=qualification, active=active)

    def ids(self, **params):
        return [row['id'] for row in search_doctors(params)['doctors']]

    def test_search_name_specialty_and_qualification(self):
        self.assertEqual(self.ids(q='ayesha'), [self.ayesha.pk])
        self.assertEqual(self.ids(q='obstetrics'), [self.ayesha.pk, self.chandra.pk])
        self.assertEqual(self.ids(q='dch'), [self.bilal.pk])

    def test_combined_specialty_and_inclusive_fee_filter(self):
        self.assertEqual(self.ids(specialty='Obstetrics', max_fee='1200'), [self.ayesha.pk])
        self.assertEqual(self.ids(max_fee='0'), [])

    def test_fee_sort_and_unknown_sort(self):
        self.assertEqual(self.ids(sort='fee_low'), [self.bilal.pk, self.ayesha.pk, self.chandra.pk])
        self.assertEqual(self.ids(sort='fee_high'), [self.chandra.pk, self.ayesha.pk, self.bilal.pk])
        self.assertEqual(self.ids(sort='fee; DROP TABLE doctors'), self.ids())

    def test_invalid_fee_inputs_are_ignored_without_errors(self):
        for value in ('-1', 'NaN', '1.5', '999999999999', '١٢٣', '<script>'):
            with self.subTest(value=value):
                self.assertEqual(self.ids(max_fee=value), self.ids())

    def test_hidden_doctors_and_specialties_are_excluded(self):
        result = search_doctors({})
        self.assertEqual(result['directory_page'].paginator.count, 3)
        self.assertEqual(result['specialties'], [{'specialty': 'Obstetrics', 'total': 2}, {'specialty': 'Paediatrics', 'total': 1}])

    def test_wildcard_input_is_searched_as_literal_text(self):
        self.assertEqual(self.ids(q='%'), [])
        self.assertEqual(self.ids(q='_'), [])

    def test_directory_renders_filters_and_safe_booking_links(self):
        response = self.client.get('/find-doctor', {'specialty': 'Obstetrics', 'max_fee': '1200'})
        self.assertContains(response, 'Dr Ayesha')
        self.assertNotContains(response, 'Dr Bilal')
        self.assertContains(response, f'href="/doctor/{self.ayesha.pk}"')
        self.assertContains(response, 'doctor-directory.js')
        self.assertContains(response, 'data-compare-panel hidden')
        self.assertContains(response, 'name="max_fee"')

    def test_query_and_public_profile_fields_are_escaped(self):
        response = self.client.get('/find-doctor', {'q': '\"><script>alert(1)</script>'})
        self.assertNotContains(response, '<script>alert(1)</script>')
        self.assertContains(response, 'No doctors match these filters.')
        self.doctor('<img src=x onerror=alert(1)>', 'Test', 0)
        response = self.client.get('/find-doctor')
        self.assertNotContains(response, '<img src=x onerror=alert(1)>')
        self.assertContains(response, '&lt;img')

    def test_pagination_preserves_filters_and_handles_invalid_pages(self):
        for index in range(13):
            self.doctor(f'Dr Extra {index:02}', 'Obstetrics', 1000)
        response = self.client.get('/find-doctor', {'specialty': 'Obstetrics', 'max_fee': '1200', 'sort': 'fee_low'})
        parser = LinkParser()
        parser.feed(response.content.decode())
        next_url = next(link for link in parser.links if 'page=2' in link)
        params = parse_qs(urlsplit(next_url).query)
        self.assertEqual(params['specialty'], ['Obstetrics'])
        self.assertEqual(params['max_fee'], ['1200'])
        self.assertEqual(params['sort'], ['fee_low'])
        self.assertEqual(self.client.get(next_url).status_code, 200)
        self.assertEqual(search_doctors({'page': 'bad'})['directory_page'].number, 1)
        self.assertEqual(search_doctors({'page': '9999'})['directory_page'].number, 2)

    def test_homepage_exposes_get_search_to_directory(self):
        response = self.client.get('/')
        self.assertContains(response, 'id="home-doctor-query"')
        self.assertContains(response, 'action="/find-doctor"')
