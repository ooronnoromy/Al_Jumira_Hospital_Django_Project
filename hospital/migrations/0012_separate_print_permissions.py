"""Split printing out of page access without taking printing away from anyone.

Before this migration some prints were allowed by page access alone (for example anyone with
"Reports" could print reports). Print now has its own permission, so every employee who could
print before receives the matching print permission. Administrators can switch it off afterwards.
"""
from django.db import migrations

# new print permission -> page permissions that used to allow that printing
PRINT_GRANTS = {
    'patient_reports_print': ('patient_reports',),
    'patients_info_print': ('patients_info',),
    'duty_management_dashboard_print': ('duty_management_dashboard',),
    'inpatient_dashboard_print': ('inpatient_dashboard', 'admissions'),
    'discharge_bill_print': ('discharge_bill', 'due_collection'),
    'medicine_sales_list_print': ('medicine_sales_list',),
    'medicine_monthly_report_print': ('medicine_monthly_report',),
    # Test bills were printable from Due Collection and the Test Billing report.
    'test_bill_print': ('due_collection', 'test_billing'),
}


def grant_print_permissions(apps, schema_editor):
    UserPermission = apps.get_model('hospital', 'UserPermission')
    for print_key, page_keys in PRINT_GRANTS.items():
        user_ids = set(UserPermission.objects.filter(page_key__in=page_keys).values_list('user_id', flat=True))
        existing = set(UserPermission.objects.filter(page_key=print_key).values_list('user_id', flat=True))
        UserPermission.objects.bulk_create(
            [UserPermission(user_id=user_id, page_key=print_key) for user_id in sorted(user_ids - existing)]
        )


class Migration(migrations.Migration):

    dependencies = [('hospital', '0011_pathology_result_print_tracking')]

    operations = [migrations.RunPython(grant_print_permissions, migrations.RunPython.noop)]
