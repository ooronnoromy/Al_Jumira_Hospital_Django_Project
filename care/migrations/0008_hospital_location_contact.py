from django.db import migrations

ADDRESS = 'Milk Vita Road, Dewla, Near ASA Office, New Bus Terminal, Tangail'
MAP_URL = 'https://www.google.com/maps/place/Al+Jumira+Hospital/@24.2729213,89.928758,17z/data=!4m6!3m5!1s0x39fdf90033795b31:0xe82952a5c6def525!8m2!3d24.2716459!4d89.928901!16s%2Fg%2F11xsfmvnz_'
PLACEHOLDER_ADDRESS = 'Dhaka, Bangladesh'


def add_location(apps, schema_editor):
    Setting = apps.get_model('care', 'ClinicSetting')
    settings = Setting.objects.using(schema_editor.connection.alias)
    # Replace only the original placeholder; keep any address an admin already entered.
    settings.filter(key='address', value=PLACEHOLDER_ADDRESS).update(value=ADDRESS)
    settings.get_or_create(key='address', defaults={'value': ADDRESS})
    settings.get_or_create(key='map_url', defaults={'value': MAP_URL})
    # Empty means "use the contact number" for WhatsApp.
    settings.get_or_create(key='whatsapp', defaults={'value': ''})


def remove_location(apps, schema_editor):
    Setting = apps.get_model('care', 'ClinicSetting')
    Setting.objects.using(schema_editor.connection.alias).filter(key__in=('map_url', 'whatsapp')).delete()


class Migration(migrations.Migration):
    dependencies = [('care', '0007_appointmentdetail_gender')]
    operations = [migrations.RunPython(add_location, remove_location)]
