import json

from django.test import Client, TestCase, override_settings
from django.urls import reverse

from hospital.models import (Admin, Doctor, DoctorPrescription, Patient, PrescriptionShortcut, User,
                             UserPermission)

AJAX = {'HTTP_X_REQUESTED_WITH': 'XMLHttpRequest'}


@override_settings(ROOT_URLCONF='pulse_hms.hospital_test_urls')
class PrescriptionShortcutTests(TestCase):
    """Doctor templates, quick phrases and learned suggestions on the prescription page."""

    def setUp(self):
        self.admin = Admin.objects.create(username='rx-admin', password='unused')
        self.doctor_a = User.objects.create(username='dr-a', password='unused', staff_role='doctor')
        self.doctor_b = User.objects.create(username='dr-b', password='unused', staff_role='doctor')
        for user in (self.doctor_a, self.doctor_b):
            UserPermission.objects.create(user=user, page_key='doctor_prescription')
        self.a = self.login(self.doctor_a, 'user')
        self.b = self.login(self.doctor_b, 'user')

    def login(self, account, role):
        client = Client()
        session = client.session
        session['user_id'], session['role'] = account.pk, role
        session.save()
        return client

    def post(self, client, name, body, **kwargs):
        return client.post(reverse(name, kwargs=kwargs or None), json.dumps(body),
                           content_type='application/json', **AJAX)

    def template(self, client, name='Viral fever', shared=False, **data):
        data = data or {'fields': {'diagnosis': 'Viral fever', 'investigations': 'CBC'},
                        'medicines': [{'name': 'Ace 500 mg', 'dose': '1+1+1', 'duration': '5 days', 'instruction': 'After meal'}]}
        return self.post(client, 'save_prescription_shortcut',
                         {'kind': 'template', 'name': name, 'is_shared': shared, 'data': data})

    def listing(self, client):
        response = client.get(reverse('prescription_shortcuts'), **AJAX)
        self.assertEqual(response.status_code, 200)
        return response.json()

    def test_page_loads_the_shortcut_tools(self):
        response = self.login(self.admin, 'admin').get(reverse('doctor_prescription'))
        self.assertContains(response, 'id="rxShortcuts"')
        self.assertContains(response, 'prescription-shortcuts.js')
        self.assertContains(response, 'css/prescription-shortcuts.css')
        self.assertContains(response, '/doctor-prescription/shortcuts/0/delete')

    def test_template_is_saved_cleaned_and_private_until_shared(self):
        created = self.template(self.a)
        self.assertEqual(created.status_code, 200)
        item = created.json()['item']
        self.assertEqual(item['fields'], {'diagnosis': 'Viral fever', 'investigations': 'CBC'})
        self.assertEqual(item['medicines'][0]['dose'], '1+1+1')
        self.assertTrue(item['mine'])
        self.assertEqual([t['name'] for t in self.listing(self.a)['templates']], ['Viral fever'])
        self.assertEqual(self.listing(self.b)['templates'], [])

        shared = self.post(self.a, 'save_prescription_shortcut', {
            'id': item['id'], 'kind': 'template', 'name': 'Viral fever', 'is_shared': True,
            'data': {'fields': item['fields'], 'medicines': item['medicines']}})
        self.assertTrue(shared.json()['item']['is_shared'])
        seen_by_b = self.listing(self.b)['templates']
        self.assertEqual(len(seen_by_b), 1)
        self.assertFalse(seen_by_b[0]['mine'])
        self.assertFalse(seen_by_b[0]['can_edit'])

    def test_only_the_owner_or_an_admin_can_change_or_delete(self):
        item = self.template(self.a, shared=True).json()['item']
        edit = self.post(self.b, 'save_prescription_shortcut', {'id': item['id'], 'kind': 'template', 'name': 'Hijack',
                                                                'data': {'fields': {'diagnosis': 'x'}}})
        self.assertEqual(edit.status_code, 403)
        self.assertEqual(self.post(self.b, 'delete_prescription_shortcut', {}, shortcut_id=item['id']).status_code, 403)
        admin = self.login(self.admin, 'admin')
        self.assertEqual(self.post(admin, 'delete_prescription_shortcut', {}, shortcut_id=item['id']).status_code, 200)
        self.assertFalse(PrescriptionShortcut.objects.exists())

    def test_empty_template_and_bad_phrase_are_refused(self):
        empty = self.template(self.a, fields={'diagnosis': '   '}, medicines=[{'name': ''}])
        self.assertEqual(empty.status_code, 400)
        bad = self.post(self.a, 'save_prescription_shortcut', {'kind': 'phrase', 'name': 'Fever', 'field': 'password'})
        self.assertEqual(bad.status_code, 400)
        self.assertFalse(PrescriptionShortcut.objects.exists())

    def test_quick_phrases_are_per_doctor_and_not_duplicated(self):
        first = self.post(self.a, 'save_prescription_shortcut', {'kind': 'phrase', 'name': 'Throat congested', 'field': 'findings'})
        again = self.post(self.a, 'save_prescription_shortcut', {'kind': 'phrase', 'name': 'throat congested', 'field': 'findings'})
        self.assertEqual(first.json()['item']['id'], again.json()['item']['id'])
        self.assertEqual([p['name'] for p in self.listing(self.a)['phrases']], ['Throat congested'])
        self.assertEqual(self.listing(self.b)['phrases'], [])

    def test_using_a_template_counts_and_orders_by_use(self):
        rare = self.template(self.a, name='Rare').json()['item']
        common = self.template(self.a, name='Common').json()['item']
        for _ in range(2):
            self.assertTrue(self.post(self.a, 'use_prescription_shortcut', {}, shortcut_id=common['id']).json()['success'])
        names = [t['name'] for t in self.listing(self.a)['templates']]
        self.assertEqual(names, ['Common', 'Rare'])
        # Another doctor cannot count uses of a private template they cannot see.
        self.assertFalse(self.post(self.b, 'use_prescription_shortcut', {}, shortcut_id=rare['id']).json()['success'])

    def test_suggestions_learn_usual_dose_tests_and_phrases(self):
        doctor = Doctor.objects.create(name='Dr. Learn', experience=1)
        patient = Patient.objects.create(name='P', age=30, gender='Male', created_at='2026-11-01 10:00:00')
        for number, dose in enumerate(['1+0+1', '1+0+1', '1+1+1']):
            DoctorPrescription.objects.create(
                prescription_no=f'RX-{number}', prescription_date='2026-11-01', patient=patient, doctor=doctor,
                created_at='2026-11-01 10:00:00',
                clinical_json=json.dumps({'complaints': 'Fever\nCough', 'investigations': 'CBC\nUrine R/E', 'advice': 'Rest'}),
                medicines_json=json.dumps([{'name': 'Napa 500 mg', 'dose': dose, 'duration': '5 days', 'instruction': 'After meal'}]),
            )
        suggestions = self.listing(self.a)['suggestions']
        self.assertEqual(suggestions['medicine_defaults']['napa 500 mg'],
                         {'dose': '1+0+1', 'duration': '5 days', 'instruction': 'After meal'})
        self.assertEqual(suggestions['medicines'], ['Napa 500 mg'])
        self.assertEqual(set(suggestions['tests']), {'CBC', 'Urine R/E'})
        self.assertIn('Fever', suggestions['phrases']['complaints'])

    def test_employees_without_prescription_access_are_blocked(self):
        clerk = User.objects.create(username='clerk', password='unused')
        UserPermission.objects.create(user=clerk, page_key='dashboard')
        client = self.login(clerk, 'user')
        self.assertEqual(client.get(reverse('prescription_shortcuts'), **AJAX).status_code, 403)
        self.assertEqual(self.template(client).status_code, 403)
        self.assertFalse(PrescriptionShortcut.objects.exists())

    def test_saving_requires_post(self):
        self.assertEqual(self.a.get(reverse('save_prescription_shortcut')).status_code, 405)
