"""Copy existing HMS data into a fresh PostgreSQL target without changing source."""
from copy import deepcopy
from pathlib import Path
from django.apps import apps
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.core.management.color import no_style
from django.db import connection, connections, transaction
from dotenv import dotenv_values
import dj_database_url


class Command(BaseCommand):
    help = 'Read an existing HMS PostgreSQL database and copy its records into an empty combined-project HMS.'

    def add_arguments(self, parser):
        parser.add_argument('--source-env', type=Path, required=True)

    def handle(self, source_env, **options):
        if connection.vendor != 'postgresql':
            raise CommandError('The target must be PostgreSQL.')
        if not source_env.is_file():
            raise CommandError('Source environment file not found.')
        # The UHID counter is seeded by migrations, so it is not imported or
        # treated as clinical data when checking whether the target is empty.
        models = [model for model in apps.get_app_config('hospital').get_models()
                  if model._meta.model_name != 'patientuhidcounter']
        if any(model.objects.exists() for model in models):
            raise CommandError('HMS tables already contain records. Use a fresh target. Nothing was replaced.')
        values = dotenv_values(source_env)
        config = deepcopy(connection.settings_dict)
        if values.get('DATABASE_URL'):
            config.update(dj_database_url.parse(values['DATABASE_URL']))
        else:
            config.update(ENGINE='django.db.backends.postgresql', NAME=values.get('POSTGRES_DB', 'hospital_db'),
                          USER=values.get('POSTGRES_USER', 'hospital_user'), PASSWORD=values.get('POSTGRES_PASSWORD', ''),
                          HOST=values.get('POSTGRES_HOST', '127.0.0.1'), PORT=values.get('POSTGRES_PORT', '5432'))
        config.update(ATOMIC_REQUESTS=False, CONN_MAX_AGE=0)
        if config['ENGINE'] != 'django.db.backends.postgresql':
            raise CommandError('The source must be PostgreSQL.')
        if all(str(config.get(key)) == str(connection.settings_dict.get(key)) for key in ('NAME', 'HOST', 'PORT')):
            raise CommandError('Source and target must be different databases.')
        connections.databases['hms_import_source'] = config
        source = connections['hms_import_source']
        total = 0
        try:
            with transaction.atomic(using='hms_import_source'), transaction.atomic():
                with source.cursor() as cursor:
                    cursor.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY')
                    tables = set(source.introspection.table_names(cursor))
                for model in models:
                    if model._meta.db_table not in tables:
                        continue
                    with source.cursor() as cursor:
                        available = {column.name for column in source.introspection.get_table_description(cursor, model._meta.db_table)}
                    fields = [field.attname for field in model._meta.concrete_fields if field.column in available]
                    batch = []
                    for values in model.objects.using('hms_import_source').values(*fields).iterator(chunk_size=500):
                        batch.append(model(**values))
                        if len(batch) == 500:
                            model.objects.bulk_create(batch, batch_size=500)
                            total += len(batch)
                            batch = []
                    model.objects.bulk_create(batch, batch_size=500)
                    total += len(batch)
                from hospital.models import Patient, PatientUhidCounter
                from django.db.models import Max
                last = Patient.objects.aggregate(n=Max('uhid_number'))['n'] or 0
                for patient in Patient.objects.filter(source_patient_id__isnull=True, uhid_number__isnull=True).order_by('id'):
                    last += 1
                    Patient.objects.filter(pk=patient.pk).update(uhid_number=last)
                PatientUhidCounter.objects.update_or_create(pk=1, defaults={'last_number': last})
                with connection.cursor() as cursor:
                    for statement in connection.ops.sequence_reset_sql(no_style(), models):
                        cursor.execute(statement)
        finally:
            source.close()
        self.stdout.write(self.style.SUCCESS(f'Copied {total} HMS records into the isolated target. The source was read only.'))
