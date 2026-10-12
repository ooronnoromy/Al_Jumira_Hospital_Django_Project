from django.db import migrations, models


def separate_existing_limits(apps, schema_editor):
    DayLimit = apps.get_model('care', 'DayLimit')
    alias = schema_editor.connection.alias
    # Preserve the old maximum as the starting value for each shift.
    for limit in DayLimit.objects.using(alias).filter(shift='evening').iterator():
        DayLimit.objects.using(alias).get_or_create(
            doctor_id=limit.doctor_id, date=limit.date, shift='morning',
            defaults={'max_patients': limit.max_patients},
        )


def combine_limits(apps, schema_editor):
    DayLimit = apps.get_model('care', 'DayLimit')
    DayLimit.objects.using(schema_editor.connection.alias).filter(shift='morning').delete()


class Migration(migrations.Migration):
    dependencies = [('care', '0002_clinic_defaults')]
    operations = [
        migrations.RemoveConstraint(model_name='daylimit', name='care_doctor_date_limit'),
        migrations.AddField(model_name='daylimit', name='shift', field=models.CharField(
            max_length=7, default='evening', db_default='evening',
            choices=[('morning', 'Morning'), ('evening', 'Evening')])),
        migrations.AddConstraint(model_name='daylimit', constraint=models.UniqueConstraint(
            fields=('doctor', 'date', 'shift'), name='care_doctor_date_shift_limit')),
        migrations.AddConstraint(model_name='daylimit', constraint=models.CheckConstraint(
            condition=models.Q(shift__in=['morning', 'evening']), name='care_daily_limit_shift')),
        migrations.RunPython(separate_existing_limits, combine_limits),
    ]
