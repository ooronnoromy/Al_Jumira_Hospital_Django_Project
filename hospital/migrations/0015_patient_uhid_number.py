from django.db import migrations, models


def number_existing_patients(apps, schema_editor):
    Patient = apps.get_model('hospital', 'Patient')
    Counter = apps.get_model('hospital', 'PatientUhidCounter')
    alias = schema_editor.connection.alias
    # Explicitly requested: number existing people in their original registration
    # order. All foreign keys and source_patient_id visit links remain unchanged.
    last = 0
    for last, patient in enumerate(Patient.objects.using(alias).filter(source_patient_id__isnull=True).order_by('id').iterator(), 1):
        patient.uhid_number = last
        patient.save(using=alias, update_fields=['uhid_number'])
    Counter.objects.using(alias).update_or_create(pk=1, defaults={'last_number': last})


class Migration(migrations.Migration):
    dependencies = [('hospital', '0014_prescription_medicine_catalog')]
    operations = [
        migrations.AddField(model_name='patient', name='uhid_number',
            field=models.PositiveIntegerField(unique=True, null=True, blank=True, editable=False)),
        migrations.CreateModel(name='PatientUhidCounter', fields=[
            ('id', models.PositiveSmallIntegerField(primary_key=True, default=1, serialize=False)),
            ('last_number', models.PositiveIntegerField(default=0)),
        ], options={'db_table': 'patient_uhid_counter'}),
        migrations.RunPython(number_existing_patients, migrations.RunPython.noop),
    ]
