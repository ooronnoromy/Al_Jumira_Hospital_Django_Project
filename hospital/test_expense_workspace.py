from django.test import TestCase, override_settings
from django.urls import reverse
from .models import Admin, User, UserPermission, DailyExpense, ExpenseCategory


@override_settings(ROOT_URLCONF='pulse_hms.hospital_test_urls')
class ExpenseWorkspaceTests(TestCase):
    def setUp(self):
        admin = Admin.objects.create(username='expense-admin', password='unused')
        session = self.client.session
        session['user_id'], session['role'] = admin.pk, 'admin'
        session.save()
        self.url = reverse('daily_expenses')
        self.filters = {'from_date': '2026-10-01', 'to_date': '2026-10-29'}
        self.entry = DailyExpense.objects.create(expense_date='2026-10-27', category='Medicine Purchase',
            amount=2500, description='Medicine restock', vendor='Supplier', payment_method='Cash', created_at='2026-10-27 10:15:00')

    def test_reference_layout_range_filters_pagination_and_csv(self):
        for index in range(9):
            DailyExpense.objects.create(expense_date='2026-10-25', category='Transport', amount=100,
                payment_method='Bank', created_at=f'2026-10-25 10:{index:02}:00')
        response = self.client.get(self.url, self.filters)
        self.assertContains(response, 'Add New Expense')
        self.assertContains(response, 'Expense List')
        self.assertContains(response, 'expenseCategoryDialog')
        self.assertContains(response, 'Showing 1 to 8 of 10 entries')
        response = self.client.get(self.url, {**self.filters, 'page': 2})
        self.assertContains(response, 'Showing 9 to 10 of 10 entries')
        response = self.client.get(self.url, {**self.filters, 'category': 'Medicine Purchase', 'export': 'csv'})
        self.assertEqual(response['Content-Type'], 'text/csv; charset=utf-8')
        self.assertContains(response, 'Medicine restock')
        self.assertNotContains(response, 'Transport')
        response = self.client.get(self.url, {'date': '2026-10-25', 'export': 'csv'})
        self.assertNotContains(response, 'Medicine restock')

    def test_create_and_edit_preserve_reference_and_note(self):
        values = {'expense_date': '2026-10-29', 'category': 'Transport', 'amount': '125.50',
                  'payment_method': 'Card', 'description': 'Travel', 'reference': 'INV-123', 'note': 'Approved'}
        self.assertEqual(self.client.post(self.url, values).status_code, 302)
        expense = DailyExpense.objects.get(description='Travel')
        self.assertEqual(expense.note, 'Reference: INV-123\nApproved')
        response = self.client.get(self.url, {**self.filters, 'edit': expense.pk})
        self.assertContains(response, 'Edit Expense')
        self.assertContains(response, 'value="INV-123"')
        self.client.post(self.url, {**values, 'expense_id': expense.pk, 'amount': '175.50'})
        expense.refresh_from_db()
        self.assertEqual(expense.amount, 175.5)
        for invalid in ('0', '-1', 'nan', 'inf', 'not-a-number'):
            response = self.client.post(self.url, {**values, 'amount': invalid})
            self.assertContains(response, 'Enter a valid date')
        self.assertEqual(DailyExpense.objects.filter(description='Travel').count(), 1)

    def test_category_duplicate_validation_and_ajax_add(self):
        for value in ('medicine purchase', 'Medicine Purchase', '  MEDICINE PURCHASE  '):
            response = self.client.post(self.url, {'form_action': 'add_category', 'new_category': value}, HTTP_X_REQUESTED_WITH='XMLHttpRequest')
            self.assertEqual(response.status_code, 400)
            self.assertIn('already exists', response.json()['error'])
        response = self.client.post(self.url, {'form_action': 'add_category', 'new_category': 'Equipment'}, HTTP_X_REQUESTED_WITH='XMLHttpRequest')
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json()['category'], 'Equipment')
        self.assertTrue(ExpenseCategory.objects.filter(name='Equipment').exists())
        response = self.client.post(self.url, {'form_action': 'add_category', 'new_category': 'equipment'})
        self.assertContains(response, 'This category already exists')
        self.assertContains(response, 'data-open')

    def test_print_details_include_all_matching_rows_and_total(self):
        for index in range(10):
            DailyExpense.objects.create(expense_date='2026-10-25', category='Transport',
                amount=100, description=f'Printed travel {index}', vendor='Print vendor',
                payment_method='Bank', note='Reference: PRINT-123\nTravel details',
                created_by='Cashier', created_at='2026-10-25 10:15:00')
        query = {**self.filters, 'category': 'Transport', 'keyword': 'Printed travel'}
        response = self.client.get(reverse('daily_expenses_print'), query)
        self.assertEqual(response.status_code, 200)
        for text in ('ALL EXPENSE DETAILS', 'Printed travel 0', 'Printed travel 9',
                     'PRINT-123', 'Travel details', 'Print vendor', 'Cashier', 'Bank',
                     '2026-10-25 10:15:00', 'Tk 1000.00'):
            self.assertContains(response, text)
        self.assertNotContains(response, 'Medicine restock')
        self.assertEqual(self.client.get(reverse('daily_expenses_print'),
            {'from_date': '2026-10-29', 'to_date': '2026-10-01'}).status_code, 400)

    def test_staff_cannot_edit_or_delete_and_admin_can_delete(self):
        staff = User.objects.create(username='expense-staff', password='unused')
        UserPermission.objects.create(user=staff, page_key='daily_expenses')
        session = self.client.session
        admin_id = session['user_id']
        session['user_id'], session['role'] = staff.pk, 'user'
        session.save()
        self.assertEqual(self.client.post(self.url, {'form_action': 'delete', 'expense_id': self.entry.pk}).status_code, 403)
        self.assertEqual(self.client.post(self.url, {'expense_id': self.entry.pk}).status_code, 403)
        self.assertTrue(DailyExpense.objects.filter(pk=self.entry.pk).exists())
        session = self.client.session
        session['user_id'], session['role'] = admin_id, 'admin'
        session.save()
        self.assertEqual(self.client.post(self.url, {'form_action': 'delete', 'expense_id': self.entry.pk}).status_code, 302)
        self.assertFalse(DailyExpense.objects.filter(pk=self.entry.pk).exists())
