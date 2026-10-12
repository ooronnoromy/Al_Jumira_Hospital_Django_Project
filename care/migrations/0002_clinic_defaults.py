from django.db import migrations


def defaults(apps, schema_editor):
    from care.patient_types import PATIENT_TYPE_DEFAULTS
    Setting = apps.get_model('care', 'ClinicSetting')
    values = {'clinic_name': 'AL-JUMIRA HOSPITAL CARE / SERIAL', 'address': 'Dhaka, Bangladesh',
              'phone': '+880 1700 000000',
              'receipt_note': 'Please arrive 15 minutes before your appointment. Bring this receipt and previous prescriptions.',
              **PATIENT_TYPE_DEFAULTS}
    for key, value in values.items():
        Setting.objects.using(schema_editor.connection.alias).get_or_create(key=key, defaults={'value': value})
    apps.get_model('care', 'WriteLock').objects.using(schema_editor.connection.alias).get_or_create(pk=1)


class Migration(migrations.Migration):
    dependencies = [('care', '0001_initial')]
    operations = [migrations.RunPython(defaults, migrations.RunPython.noop)]
